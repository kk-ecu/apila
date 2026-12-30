"""Targeted functional coverage tests for worker, quality, plumbline, publishing, studio, and products routers."""
from __future__ import annotations

import asyncio
import uuid

from fastapi.testclient import TestClient
import pytest

from app import worker
from app.core.cache import get_sync_redis
from app.core.job_queue import DLQ_KEY, enqueue_run_job
from app.main import app

client = TestClient(app)


def _admin_headers() -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/dev-token",
        json={
            "email": "cov-admin@example-corp.local",
            "display_name": "Coverage Admin",
            "roles": ["PLATFORM_ADMIN", "CONNECTOR_ADMIN", "RESEARCHER", "ARCHITECT_REVIEWER"],
            "acl_groups": ["dept-payments-read", "arch-board", "treasury-sec-only"],
        },
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_quality_profiles_crud_and_validation() -> None:
    hdrs = _admin_headers()
    prof_name = f"cov-prof-{uuid.uuid4().hex[:6]}"
    dims = {
        "evidence_traceability": {"weight": 40, "min_score": 75, "label": "Traceability"},
        "technical_correctness": {"weight": 60, "min_score": 75, "label": "Correctness"},
    }
    bad = client.put(
        f"/api/v1/quality/profiles/{prof_name}",
        headers=hdrs,
        json={"description": "Bad sum", "dimensions": {"a": {"weight": 50}}},
    )
    assert bad.status_code == 400

    created = client.put(
        f"/api/v1/quality/profiles/{prof_name}",
        headers=hdrs,
        json={"description": "Created profile", "dimensions": dims, "mandatory_gates": []},
    )
    assert created.status_code == 200
    assert created.json()["total_weight"] == 100

    updated = client.put(
        f"/api/v1/quality/profiles/{prof_name}",
        headers=hdrs,
        json={"description": "Updated profile", "dimensions": dims, "mandatory_gates": [{"key": "g1"}]},
    )
    assert updated.status_code == 200

    listed = client.get("/api/v1/quality/profiles", headers=hdrs)
    assert listed.status_code == 200
    assert any(p["name"] == prof_name for p in listed.json())


def test_plumbline_error_paths_and_decisions() -> None:
    hdrs = _admin_headers()
    assert client.get("/api/v1/conflicts?product_code=NO-SUCH-PROD", headers=hdrs).json() == []
    assert client.get("/api/v1/gaps?product_code=NO-SUCH-PROD", headers=hdrs).json() == []
    assert client.get("/api/v1/conflicts?run_code=run-does-not-exist", headers=hdrs).status_code == 404
    assert client.post(
        f"/api/v1/conflicts/{uuid.uuid4()}/decision",
        headers=hdrs,
        json={"status": "bad_status"},
    ).status_code == 400
    assert client.post(
        f"/api/v1/conflicts/{uuid.uuid4()}/decision",
        headers=hdrs,
        json={"status": "acknowledged"},
    ).status_code == 404
    assert client.post(
        f"/api/v1/gaps/{uuid.uuid4()}/status",
        headers=hdrs,
        json={"status": "invalid_status"},
    ).status_code == 400
    assert client.post(
        f"/api/v1/gaps/{uuid.uuid4()}/status",
        headers=hdrs,
        json={"status": "accepted"},
    ).status_code == 404


def test_products_bulk_bindings_update_delete_and_404s() -> None:
    hdrs = _admin_headers()
    code = f"COV-{uuid.uuid4().hex[:6].upper()}"
    created = client.post(
        "/api/v1/products",
        headers=hdrs,
        json={"code": code, "name": "Coverage Product", "business_domain": "QA", "owner_name": "Tester"},
    )
    assert created.status_code == 201
    prod_id = created.json()["id"]

    # Duplicate code -> 409
    dup = client.post(
        "/api/v1/products",
        headers=hdrs,
        json={"code": code, "name": "Dup", "business_domain": "QA", "owner_name": "Tester"},
    )
    assert dup.status_code == 409

    # Fetch existing connector
    conns = client.get("/api/v1/connectors", headers=hdrs).json()
    gh_or_any = next((c for c in conns if c["connector_type"] == "github"), conns[0])
    scope_type = "repo" if gh_or_any["connector_type"] == "github" else "space"
    scope_val = f"org/cov-{uuid.uuid4().hex[:6]}"

    added = client.post(
        f"/api/v1/products/{code}/bindings",
        headers=hdrs,
        json={
            "connector_id": gh_or_any["id"],
            "scope_type": scope_type,
            "scope_value": scope_val,
            "era_label": "2024+ Modern",
            "is_authoritative": True,
        },
    )
    assert added.status_code == 201, added.text
    binding_id = added.json()["id"]

    patched = client.patch(
        f"/api/v1/products/{code}/bindings/{binding_id}",
        headers=hdrs,
        json={"era_label": "2025+ Updated", "enabled": True},
    )
    assert patched.status_code == 200
    assert patched.json()["era_label"] == "2025+ Updated"

    # Bulk bindings + timeline + shared-documents
    bulk = client.post(
        f"/api/v1/products/{code}/bindings/bulk",
        headers=hdrs,
        json={
            "connector_id": gh_or_any["id"],
            "scope_type": scope_type,
            "scope_values": [f"org/cov-b1-{uuid.uuid4().hex[:4]}", f"org/cov-b2-{uuid.uuid4().hex[:4]}"],
            "era_label": "2026+ Bulk",
        },
    )
    assert bulk.status_code == 201, bulk.text

    listed = client.get(f"/api/v1/products/{code}/bindings", headers=hdrs)
    assert listed.status_code == 200
    assert any(b["id"] == binding_id for b in listed.json())

    assert client.get(f"/api/v1/products/{code}/timeline", headers=hdrs).status_code == 200
    assert client.get(f"/api/v1/products/{code}/shared-documents", headers=hdrs).status_code == 200

    # Delete binding + missing binding 404
    assert client.delete(f"/api/v1/products/{code}/bindings/{binding_id}", headers=hdrs).status_code == 200
    assert client.delete(f"/api/v1/products/{code}/bindings/{uuid.uuid4()}", headers=hdrs).status_code == 404
    assert client.get(f"/api/v1/products/{prod_id}", headers=hdrs).status_code == 200


def test_studio_and_publishing_error_paths() -> None:
    hdrs = _admin_headers()
    missing_id = str(uuid.uuid4())
    assert client.get(f"/api/v1/dossiers/{missing_id}", headers=hdrs).status_code == 404
    assert client.get(f"/api/v1/dossiers/{missing_id}/sections/1", headers=hdrs).status_code == 404
    assert client.post(f"/api/v1/dossiers/{missing_id}/sections/1/regenerate", headers=hdrs).status_code == 404
    assert client.get(f"/api/v1/dossiers/{missing_id}/diagrams", headers=hdrs).json() == []
    assert client.post(f"/api/v1/dossiers/{missing_id}/exports", headers=hdrs, params={"format": "markdown"}).status_code == 404
    assert client.get(f"/api/v1/exports/{missing_id}/download", headers=hdrs).status_code == 404

    assert client.get(f"/api/v1/publications/{missing_id}/diff", headers=hdrs).status_code == 404
    assert client.post(f"/api/v1/publications/{missing_id}/approve", headers=hdrs, json={"decision_note": "ok"}).status_code == 404
    assert client.post(f"/api/v1/publications/{missing_id}/reject", headers=hdrs, json={"decision_note": "nope"}).status_code == 404
    assert client.get("/api/v1/publications", headers=hdrs).status_code == 200
    assert client.post(
        "/api/v1/publications",
        headers=hdrs,
        json={"dossier_id": missing_id, "target_space_key": "PAYARCH", "target_page_title": "Missing", "target_tier": "draft_space"},
    ).status_code == 404


def test_worker_signal_missing_run_and_loop() -> None:
    worker._handle_stop(15, None)
    assert worker._stop_requested is True
    worker._stop_requested = False

    missing_code = f"run-missing-{uuid.uuid4().hex[:6]}"
    with pytest.raises(ValueError, match="not found"):
        asyncio.run(worker.process_one_job({"job_id": "job-cov-missing", "run_code": missing_code, "attempt": 5}))

    # Clean up synthetic DLQ entry pushed by missing-run test
    r_client = get_sync_redis()
    if r_client is not None:
        for item in r_client.lrange(DLQ_KEY, 0, 10):
            if "job-cov-missing" in item and missing_code in item:
                r_client.lrem(DLQ_KEY, 1, item)

    # Enqueue real run job? Just test empty loop termination with max_jobs=0
    processed = asyncio.run(worker.run_worker_loop(max_jobs=0))
    assert processed == 0
    _ = enqueue_run_job
