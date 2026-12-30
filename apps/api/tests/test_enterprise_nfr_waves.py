from __future__ import annotations

import json
import logging

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.cache import cache_get_json, cache_invalidate_namespace, cache_set_json, make_cache_key
from app.core.db import SessionLocal
from app.core.job_queue import pop_run_job, push_dlq, queue_stats
from app.core.otel import is_otel_active, trace_span
from app.core.telemetry import JsonFormatter, agent_id_var, request_id_var, run_code_var, trace_id_var
from app.main import app
from app.models import AuditLog, PlatformConfig
from app.modules.trace.indexing import chunk_document_text
from app.worker import process_one_job

client = TestClient(app)


def _auth(roles: list[str] | None = None, email: str = "nfr@example-corp.local") -> dict[str, str]:
    body: dict = {"email": email, "display_name": "NFR Tester"}
    if roles is not None:
        body["roles"] = roles
    res = client.post("/api/v1/auth/dev-token", json=body)
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_metrics_endpoint_log_correlation_and_otel_noop() -> None:
    # Hit health and verify Prometheus metrics + correlation headers
    h = client.get("/health", headers={"X-Request-ID": "req-nfr-1", "X-Trace-ID": "trace-nfr-1"})
    assert h.status_code == 200
    assert h.headers["X-Request-ID"] == "req-nfr-1"
    assert h.headers["X-Trace-ID"] == "trace-nfr-1"

    m = client.get("/metrics")
    assert m.status_code == 200
    text = m.text
    assert "apila_http_requests_total" in text
    assert "apila_http_request_duration_seconds" in text
    assert "apila_db_pool_size" in text

    # Contextvars injected into JSON log lines
    t_req = request_id_var.set("req-test")
    t_tr = trace_id_var.set("trace-test")
    t_run = run_code_var.set("run-test")
    t_ag = agent_id_var.set("researcher_agent")
    try:
        rec = logging.LogRecord("apila.test", logging.INFO, __file__, 1, "hello token=secret123", (), None)
        payload = json.loads(JsonFormatter().format(rec))
        assert payload["request_id"] == "req-test"
        assert payload["trace_id"] == "trace-test"
        assert payload["run_code"] == "run-test"
        assert payload["agent_id"] == "researcher_agent"
    finally:
        request_id_var.reset(t_req)
        trace_id_var.reset(t_tr)
        run_code_var.reset(t_run)
        agent_id_var.reset(t_ag)

    # Optional OTel tracer safely yields None when unconfigured
    assert is_otel_active() is False
    with trace_span("test.span", {"k": "v"}) as sp:
        assert sp is None


def test_cache_overlap_chunking_and_dashboard_cache() -> None:
    key = make_cache_key("test_ns", "a", 1)
    cache_invalidate_namespace("test_ns")
    assert cache_get_json("test_ns", key) is None
    cache_set_json("test_ns", key, {"ok": True}, ttl_seconds=30)
    assert cache_get_json("test_ns", key) == {"ok": True}
    assert cache_invalidate_namespace("test_ns") >= 1
    assert cache_get_json("test_ns", key) is None

    # Overlapping chunks preserve boundary terms
    long_text = " ".join(f"word{i}" for i in range(120))
    chunks = chunk_document_text(long_text, max_chars=120, overlap_chars=30)
    assert len(chunks) >= 4
    # Last word of chunk 0 should appear inside chunk 1 (overlap)
    last_w = chunks[0]["content"].split()[-1]
    assert last_w in chunks[1]["content"].split()

    # Dashboard overview hits cache cleanly
    hdrs = _auth()
    r1 = client.get("/api/v1/dashboard/overview", headers=hdrs)
    r2 = client.get("/api/v1/dashboard/overview", headers=hdrs)
    assert r1.status_code == 200 and r2.status_code == 200
    assert r1.json() == r2.json()


async def test_async_worker_queue_202_and_audit_hash_chain() -> None:
    admin = _auth()
    viewer = _auth(roles=["VIEWER"], email="viewer-nfr@example-corp.local")

    # 1. Governance settings persistence + RBAC
    g_get = client.get("/api/v1/settings/governance", headers=admin)
    assert g_get.status_code == 200
    assert client.put(
        "/api/v1/settings/governance",
        json={"retention_days": 365, "max_rework_loops": 2},
        headers=viewer,
    ).status_code == 403

    g_put = client.put(
        "/api/v1/settings/governance",
        json={
            "retention_days": 400,
            "max_rework_loops": 3,
            "fail_closed_acl": True,
            "isolate_untrusted_data": True,
            "escalate_on_conflicts": 3,
            "escalate_on_gaps": 2,
            "escalate_below_coverage_pct": 80.0,
            "parallel_stage_steps": False,
        },
        headers=admin,
    )
    assert g_put.status_code == 200 and g_put.json()["retention_days"] == 400

    # Verify persisted directly in platform_configs table
    with SessionLocal() as db:
        row = db.get(PlatformConfig, "governance_policies")
        assert row is not None and row.value["escalate_on_conflicts"] == 3

    # 2. Async run enqueue -> HTTP 202 Accepted -> worker drains job cleanly
    created = client.post(
        "/api/v1/runs",
        json={"product_code": "PAY-CORE", "operating_mode": "autonomous_research"},
        headers=admin,
    )
    assert created.status_code == 201
    run_code = created.json()["run_code"]

    enq = client.post(
        f"/api/v1/runs/{run_code}/execute?workflow_id=drift_check&async_mode=true",
        headers=admin,
    )
    assert enq.status_code == 202
    body = enq.json()
    assert body["status"] == "queued" and body["job_id"].startswith("job-")

    # Drain until we hit our job (skip any stale entries if present)
    job = None
    for _ in range(10):
        cand = pop_run_job(timeout_seconds=1)
        if cand is None:
            break
        if cand.get("run_code") == run_code:
            job = cand
            break
    assert job is not None
    res = await process_one_job(job)
    assert res["status"] in ("completed", "completed_with_warnings")
    assert queue_stats()["queue_depth"] >= 0

    # DLQ helper works cleanly (remove synthetic test entry afterwards so dev DLQ stays clean)
    from app.core.cache import get_sync_redis
    from app.core.job_queue import DLQ_KEY
    push_dlq({"job_id": "job-dlq-test", "run_code": run_code}, "simulated fatal error")
    r_client = get_sync_redis()
    if r_client is not None:
        raw_dlq = r_client.lrange(DLQ_KEY, 0, 5)
        for item in raw_dlq:
            if "job-dlq-test" in item and run_code in item:
                r_client.lrem(DLQ_KEY, 1, item)

    # 3. Cryptographic audit hash-chain verification passes
    verify = client.get("/api/v1/audit/verify", headers=admin)
    assert verify.status_code == 200
    assert verify.json()["valid"] is True
    assert verify.json()["checked"] >= 1

    # Confirm latest audit row actually carries prev_hash + record_hash
    with SessionLocal() as db:
        latest = db.scalar(
            select(AuditLog)
            .where(AuditLog.record_hash.is_not(None))
            .order_by(AuditLog.created_at.desc())
            .limit(1)
        )
        assert latest is not None and latest.record_hash.startswith("sha256:")


def test_per_run_source_filtering_confluence_only() -> None:
    """Selecting only Confluence in /workspace strictly restricts DiscoveryAgent to confluence_page rows."""
    from app.models import Product, ResearchRun
    from app.modules.agents.input_builder import build_stage_task_input, resolve_run_source_types

    admin = _auth()
    # 1. Create a Confluence-only run via API
    created = client.post(
        "/api/v1/runs",
        json={
            "product_code": "PAY-CORE",
            "operating_mode": "autonomous_research",
            "scope_config": {"sources": ["confluence"]},
        },
        headers=admin,
    )
    assert created.status_code == 201
    run_code = created.json()["run_code"]

    with SessionLocal() as db:
        run = db.scalar(select(ResearchRun).where(ResearchRun.run_code == run_code))
        product = db.get(Product, run.product_id)
        assert resolve_run_source_types(db, run, product) == ["confluence_page"]
        inp = build_stage_task_input(db, agent_id="discovery_agent", run=run, product=product)
        assert inp.source_types == ["confluence_page"]

        # When sources is omitted, falls back to PAY-CORE's active product_source_bindings
        run.scope_config = {}
        bound = resolve_run_source_types(db, run, product)
        assert "confluence_page" in bound
        assert "jira_issue" in bound
        assert "sharepoint_file" in bound

    # 2. Execute drift_check and confirm discovery_agent only returned Confluence pages
    exec_res = client.post(
        f"/api/v1/runs/{run_code}/execute?workflow_id=drift_check",
        headers=admin,
    )
    assert exec_res.status_code == 200
    agents_res = client.get(f"/api/v1/runs/{run_code}/agents", headers=admin)
    assert agents_res.status_code == 200
    disc = next(a for a in agents_res.json() if a["agent_id"] == "discovery_agent")
    ids = disc["output_payload"]["external_ids"]
    assert len(ids) >= 1
    assert all(not x.startswith(("PAY-", "SP-", "OAS-")) for x in ids)
