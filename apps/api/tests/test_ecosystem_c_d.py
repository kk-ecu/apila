from __future__ import annotations

import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings
from app.main import app
from app.modules.agents.llm_gateway import ConfigurableLLMPort
from app.modules.orchestration.workflow_loader import (
    StageSpec,
    StepSpec,
    WorkflowSpec,
    list_workflows,
    validate_workflow,
)
from scripts.package_agent_sdk import build_bundle

client = TestClient(app)


def _token(email: str = "eco@example-corp.local") -> dict[str, str]:
    res = client.post("/api/v1/auth/dev-token", json={"email": email, "display_name": "Ecosystem Tester"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_standalone_sdk_bundle_imports_and_runs_without_apila_host() -> None:
    """Extract built tarball into isolated temp dir and run agent with zero apps/api on sys.path."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        tar_path = build_bundle(tmp_path / "apila-agent-sdk-1.0.0.tar.gz")
        assert tar_path.exists()
        with tarfile.open(tar_path, "r:gz") as tf:
            tf.extractall(tmp_path, filter="data")

        src_dir = tmp_path / "apila-agent-sdk-1.0.0" / "src"
        assert (src_dir / "apila_agent_sdk" / "__init__.py").exists()

        snippet = (
            f"import asyncio, sys; sys.path = [{str(src_dir)!r}] + [p for p in sys.path if ('site-packages' in p or 'apps/api' not in p)];"
            "from apila_agent_sdk import AgentContext, BudgetSpec, PermissionScope, TaskEnvelope, ToolBroker, ToolSpec, TraceContext, build_default_registry;"
            "from apila_agent_sdk.schemas import ConflictInput;"
            "reg = build_default_registry();"
            "assert len(reg.list_agents()) == 19;"
            "ag = reg.get('conflict_detector_agent', '1.0.0');"
            "sc = PermissionScope(product_id='p1', product_code='EXT');"
            "bg = BudgetSpec(timeout_seconds=10, max_tool_calls=5);"
            "tr = TraceContext(correlation_id='iso-1');"
            "br = ToolBroker(agent_id=ag.spec.agent_id, allowed_tools=list(ag.spec.allowed_tools), budget=bg, permission_scope=sc, trace=tr);"
            "br.register(ToolSpec('trace.get_lineage', lambda **_: {'conflict_edges_found': 2}));"
            "br.register(ToolSpec('trace.hybrid_search', lambda **_: []));"
            "ctx = AgentContext(broker=br, permission_scope=sc, budget=bg, trace=tr);"
            "resp = asyncio.run(ag.invoke(TaskEnvelope(agent_id=ag.spec.agent_id, agent_version=ag.spec.version, permission_scope=sc, payload=ConflictInput(product_code='EXT')), ctx));"
            "assert resp.status == 'succeeded' and resp.output.conflict_edges_found == 2;"
            "print('STANDALONE_OK')"
        )
        proc = subprocess.run([sys.executable, "-c", snippet], capture_output=True, text=True, check=False)
        assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
        assert "STANDALONE_OK" in proc.stdout


async def test_configurable_llm_gateway_deterministic_and_fail_fast_missing_key() -> None:
    det = ConfigurableLLMPort(Settings(llm_provider="deterministic"))
    res = await det.complete("sys", "user prompt", model_profile="reasoning_high")
    assert res["provider"] == "deterministic"
    assert res["is_simulated"] is True
    assert res["input_tokens"] > 0

    live_missing = ConfigurableLLMPort(Settings(llm_provider="openai_compatible", llm_base_url="", llm_api_key=""))
    with pytest.raises(RuntimeError, match="LLM_BASE_URL"):
        await live_missing.complete("sys", "user prompt")


def test_mcp_jsonrpc_and_a2a_well_known_discovery() -> None:
    # 1. A2A discovery endpoint
    wk = client.get("/.well-known/agent.json")
    assert wk.status_code == 200
    wk_body = wk.json()
    assert wk_body["name"] == "APILA"
    assert wk_body["protocol"] == "a2a-discovery/1.0"
    assert len(wk_body["agents"]) == 19
    assert wk_body["capabilities"]["mcp_endpoint"] == "/api/v1/mcp"

    headers = _token()

    # 2. MCP catalog
    cat = client.get("/api/v1/mcp/tools", headers=headers)
    assert cat.status_code == 200
    tool_names = {t["name"] for t in cat.json()["tools"]}
    assert {
        "trace.hybrid_search",
        "trace.list_sources",
        "trace.get_conflict_edges",
        "trace.get_failed_versions",
        "agents.list_cards",
    }.issubset(tool_names)

    # 3. MCP initialize + ping + tools/list
    init = client.post("/api/v1/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "initialize"}).json()
    assert init["result"]["protocolVersion"] == "2024-11-05"

    ping = client.post("/api/v1/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 2, "method": "ping"}).json()
    assert ping["result"] == {}

    tl = client.post("/api/v1/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 3, "method": "tools/list"}).json()
    assert len(tl["result"]["tools"]) == 5

    # 4. MCP tools/call: list_sources, hybrid_search (untrusted framing!), agents.list_cards
    src = client.post(
        "/api/v1/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "trace.list_sources", "arguments": {"product_code": "PAY-CORE"}},
        },
    ).json()
    assert src["result"]["isError"] is False
    assert src["result"]["structuredContent"]["count"] >= 1

    hs = client.post(
        "/api/v1/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tools/call",
            "params": {"name": "trace.hybrid_search", "arguments": {"product_code": "PAY-CORE", "query": "Kafka", "limit": 2}},
        },
    ).json()
    assert hs["result"]["isError"] is False
    hits = hs["result"]["structuredContent"]["hits"]
    if hits:
        assert hits[0]["content"].startswith("<untrusted_source_data")

    cards = client.post(
        "/api/v1/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 6,
            "method": "tools/call",
            "params": {"name": "agents.list_cards", "arguments": {"reuse_tier": "tier_1_core"}},
        },
    ).json()
    assert cards["result"]["structuredContent"]["count"] == 4

    # 5. JSON-RPC error codes
    bad_method = client.post("/api/v1/mcp", headers=headers, json={"jsonrpc": "2.0", "id": 7, "method": "nope"}).json()
    assert bad_method["error"]["code"] == -32601

    bad_tool = client.post(
        "/api/v1/mcp",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "missing.tool"}},
    ).json()
    assert bad_tool["error"]["code"] == -32602


def test_declarative_workflows_validation_execution_and_idempotency_cache() -> None:
    headers = _token()

    # 1. Both declarative workflows load cleanly
    wfs = list_workflows()
    ids = {w.workflow_id for w in wfs}
    assert {"full_dossier", "drift_check"}.issubset(ids)

    api_wfs = client.get("/api/v1/workflows", headers=headers)
    assert api_wfs.status_code == 200
    assert {w["workflow_id"] for w in api_wfs.json()} >= {"full_dossier", "drift_check"}

    wf_detail = client.get("/api/v1/workflows/drift_check", headers=headers)
    assert wf_detail.status_code == 200
    assert wf_detail.json()["default_cache_enabled"] is True

    # 2. Invalid pinned version or bad depends_on fails validation
    bad_wf = WorkflowSpec(
        workflow_id="broken",
        name="Broken",
        stages=[
            StageSpec(
                name="s1",
                progress_pct=100,
                depends_on=["missing_stage"],
                steps=[StepSpec(agent_id="conflict_detector_agent", version="9.9.9")],
            )
        ],
    )
    errs = validate_workflow(bad_wf)
    assert len(errs) == 2

    # 3. Execute lightweight drift_check workflow (4 agents, 100%)
    r1 = client.post(
        "/api/v1/runs",
        headers=headers,
        json={"product_code": "PAY-CORE", "operating_mode": "autonomous_research"},
    ).json()["run_code"]
    d1 = client.post(f"/api/v1/runs/{r1}/execute?workflow_id=drift_check&use_idempotency_cache=false", headers=headers)
    assert d1.status_code == 200, d1.text
    b1 = d1.json()
    assert b1["workflow_id"] == "drift_check"
    assert b1["progress_pct"] == 100
    assert b1["status"] == "completed"
    a1 = client.get(f"/api/v1/runs/{r1}/agents", headers=headers).json()
    assert {a["agent_id"] for a in a1} == {
        "discovery_agent",
        "version_intelligence_agent",
        "conflict_detector_agent",
        "gap_finder_agent",
    }

    # 4. Run drift_check with idempotency cache ON: first populates cache, second hits cache (0 cost!)
    r2 = client.post(
        "/api/v1/runs",
        headers=headers,
        json={"product_code": "PAY-CORE", "operating_mode": "autonomous_research"},
    ).json()["run_code"]
    client.post(f"/api/v1/runs/{r2}/execute?workflow_id=drift_check&use_idempotency_cache=true", headers=headers)

    r3 = client.post(
        "/api/v1/runs",
        headers=headers,
        json={"product_code": "PAY-CORE", "operating_mode": "autonomous_research"},
    ).json()["run_code"]
    d3 = client.post(f"/api/v1/runs/{r3}/execute?workflow_id=drift_check&use_idempotency_cache=true", headers=headers)
    assert d3.status_code == 200
    b3 = d3.json()
    assert b3["cache_hits"] == 4
    assert b3["cost_usd_actual"] == 0.0
