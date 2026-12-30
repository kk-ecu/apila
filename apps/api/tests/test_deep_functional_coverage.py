"""Deep unit, integration, contract-drift, and negative-path functional coverage across APILA."""

from __future__ import annotations

import asyncio
from pathlib import Path
import tempfile
import uuid

from fastapi.testclient import TestClient
from pydantic import BaseModel
import pytest

from app.agent_sdk.base import AgentSpec, BaseAgent
from app.agent_sdk.contracts import (
    ArtifactRef,
    BudgetSpec,
    PermissionScope,
    ResponseEnvelope,
    TaskEnvelope,
    TraceContext,
)
from app.agent_sdk.ports import (
    AgentContext,
    BudgetExceededError,
    ToolBroker,
    ToolNotRegisteredError,
    ToolPolicyViolation,
    ToolSpec,
)
from app.agent_sdk.registry import AgentRegistry, build_default_registry
from app.agent_sdk.schemas import DiscoveryInput, SourceInventory
from app.core.config import get_settings
from app.core.db import SessionLocal
from app.core.security import AuthUser
from app.main import app
from app.models import AgentDefinition, Product, ResearchRun
from app.modules.agents.adapters import LocalArtifactPortAdapter
from app.modules.agents.router import sync_agents_from_yaml
from app.modules.agents.workforce import execute_role
from app.modules.orchestration.workflow_loader import (
    StageSpec,
    StepSpec,
    WorkflowSpec,
    load_workflow,
    validate_workflow,
)

client = TestClient(app)


def _token(roles: list[str] | None = None, email: str = "deep@example-corp.local") -> dict[str, str]:
    body: dict = {"email": email, "display_name": "Deep Coverage"}
    if roles is not None:
        body["roles"] = roles
    res = client.post("/api/v1/auth/dev-token", json=body)
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _ctx(
    agent_id: str = "discovery_agent",
    allowed: list[str] | None = None,
    budget: BudgetSpec | None = None,
) -> AgentContext:
    scope = PermissionScope(product_id="p-1", product_code="DEEP")
    b = budget or BudgetSpec(timeout_seconds=1, max_tokens=500, max_cost_usd=0.05, max_tool_calls=5)
    tr = TraceContext(correlation_id="deep-corr")
    broker = ToolBroker(
        agent_id=agent_id,
        allowed_tools=allowed if allowed is not None else ["connectors.list_sources"],
        budget=b,
        permission_scope=scope,
        trace=tr,
    )
    return AgentContext(broker=broker, permission_scope=scope, budget=b, trace=tr)


# ---------------------------------------------------------------------------
# 1. Pure SDK Edge Paths (ports, base, contracts, registry)
# ---------------------------------------------------------------------------


async def test_sdk_error_classifications_budgets_and_drift_detection() -> None:
    ctx = _ctx()

    # ToolNotRegisteredError
    with pytest.raises(ToolNotRegisteredError):
        ctx.broker.call("connectors.list_sources")
    with pytest.raises(ToolNotRegisteredError):
        await ctx.broker.acall("connectors.list_sources")

    # Token & cost budget exceeded
    with pytest.raises(BudgetExceededError, match="max_tokens"):
        ctx.charge_usage(600, 0, 0.001)
    with pytest.raises(BudgetExceededError, match="max_cost_usd"):
        ctx.charge_usage(10, 10, 10.0)

    # Sync tool failure increments tool_failures
    ctx.broker.register(ToolSpec("connectors.list_sources", lambda **_: (_ for _ in ()).throw(ValueError("boom"))))
    with pytest.raises(ValueError, match="boom"):
        ctx.broker.call("connectors.list_sources")
    assert ctx.broker.tool_failures >= 1

    # Async tool timeout & BaseAgent classification
    class _Slow(BaseAgent[DiscoveryInput, SourceInventory]):
        spec = AgentSpec(
            agent_id="slow_agent",
            role_number=90,
            name="Slow",
            version="1.0.0",
            execution_kind="deterministic",
            model_profile=None,
            timeout_seconds=1,
            max_retries=0,
            allowed_tools=("connectors.list_sources",),
            permission_scope=(),
            input_schema_ref="DiscoveryInput",
            output_schema_ref="SourceInventory",
            input_model=DiscoveryInput,
            output_model=SourceInventory,
            description="Slow",
        )

        async def execute(self, input_data: DiscoveryInput, c: AgentContext):
            await asyncio.sleep(2.0)
            return SourceInventory(discovered_count=0), [], []

    class _BadOut(_Slow):
        spec = AgentSpec(
            agent_id="bad_out_agent",
            role_number=91,
            name="BadOut",
            version="1.0.0",
            execution_kind="deterministic",
            model_profile=None,
            timeout_seconds=2,
            max_retries=0,
            allowed_tools=(),
            permission_scope=(),
            input_schema_ref="DiscoveryInput",
            output_schema_ref="SourceInventory",
            input_model=DiscoveryInput,
            output_model=SourceInventory,
            description="BadOut",
        )

        async def execute(self, input_data: DiscoveryInput, c: AgentContext):
            return {"not_a_valid_field": 1}, [], []  # type: ignore[return-value]

    class _PolicyFail(_Slow):
        spec = AgentSpec(
            agent_id="policy_agent",
            role_number=92,
            name="PolicyFail",
            version="1.0.0",
            execution_kind="deterministic",
            model_profile=None,
            timeout_seconds=2,
            max_retries=0,
            allowed_tools=(),
            permission_scope=(),
            input_schema_ref="DiscoveryInput",
            output_schema_ref="SourceInventory",
            input_model=DiscoveryInput,
            output_model=SourceInventory,
            description="PolicyFail",
        )

        async def execute(self, input_data: DiscoveryInput, c: AgentContext):
            raise ToolPolicyViolation("blocked")

    class _BudgetFail(_Slow):
        spec = AgentSpec(
            agent_id="budget_agent",
            role_number=93,
            name="BudgetFail",
            version="1.0.0",
            execution_kind="deterministic",
            model_profile=None,
            timeout_seconds=2,
            max_retries=0,
            allowed_tools=(),
            permission_scope=(),
            input_schema_ref="DiscoveryInput",
            output_schema_ref="SourceInventory",
            input_model=DiscoveryInput,
            output_model=SourceInventory,
            description="BudgetFail",
        )

        async def execute(self, input_data: DiscoveryInput, c: AgentContext):
            raise BudgetExceededError("over budget")

    # AGENT_ID_MISMATCH
    slow = _Slow()
    mismatch = await slow.invoke(
        TaskEnvelope(agent_id="other_agent", permission_scope=ctx.permission_scope, payload=DiscoveryInput()),
        _ctx("slow_agent"),
    )
    assert mismatch.error is not None and mismatch.error.code == "AGENT_ID_MISMATCH"

    # AGENT_TIMEOUT (retryable=True)
    to_resp = await slow.invoke(
        TaskEnvelope(
            agent_id="slow_agent",
            permission_scope=ctx.permission_scope,
            budget=BudgetSpec(timeout_seconds=1),
            payload=DiscoveryInput(),
        ),
        _ctx("slow_agent"),
    )
    assert to_resp.status == "failed" and to_resp.error is not None
    assert to_resp.error.code == "AGENT_TIMEOUT" and to_resp.error.retryable is True

    # OUTPUT_VALIDATION_ERROR
    bo_resp = await _BadOut().invoke(
        TaskEnvelope(agent_id="bad_out_agent", permission_scope=ctx.permission_scope, payload=DiscoveryInput()),
        _ctx("bad_out_agent", allowed=[]),
    )
    assert bo_resp.error is not None and bo_resp.error.code == "OUTPUT_VALIDATION_ERROR"

    # TOOL_POLICY_VIOLATION -> needs_escalation
    pf_resp = await _PolicyFail().invoke(
        TaskEnvelope(agent_id="policy_agent", permission_scope=ctx.permission_scope, payload=DiscoveryInput()),
        _ctx("policy_agent", allowed=[]),
    )
    assert pf_resp.status == "needs_escalation" and pf_resp.error is not None

    # BUDGET_EXCEEDED
    bf_resp = await _BudgetFail().invoke(
        TaskEnvelope(agent_id="budget_agent", permission_scope=ctx.permission_scope, payload=DiscoveryInput()),
        _ctx("budget_agent", allowed=[]),
    )
    assert bf_resp.error is not None and bf_resp.error.code == "BUDGET_EXCEEDED"

    # ResponseEnvelope.output_dict() variants
    r_none = ResponseEnvelope(execution_id="e1", agent_id="a", status="failed")
    assert r_none.output_dict() == {}
    r_dict = ResponseEnvelope(execution_id="e2", agent_id="a", status="succeeded", output={"k": 1})
    assert r_dict.output_dict() == {"k": 1}
    r_model = ResponseEnvelope(execution_id="e3", agent_id="a", status="succeeded", output=SourceInventory(discovered_count=2))
    assert r_model.output_dict()["discovered_count"] == 2
    assert r_model.agent_ref == "a@1.0.0"

    # AgentRegistry duplicate, unknown, and YAML drift detection
    reg = AgentRegistry()
    reg.register(slow)
    with pytest.raises(ValueError, match="Duplicate"):
        reg.register(slow)
    with pytest.raises(KeyError):
        reg.get("missing_agent")
    with pytest.raises(KeyError):
        reg.get("slow_agent", "9.9.9")

    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as tf:
        tf.write(
            "agents:\n"
            "  - id: slow_agent\n"
            "    input_schema_ref: WrongIn\n"
            "    output_schema_ref: WrongOut\n"
            "    allowed_tools: [wrong.tool]\n"
            "  - id: unregistered_agent\n"
            "    input_schema_ref: DiscoveryInput\n"
            "    output_schema_ref: SourceInventory\n"
            "    allowed_tools: []\n"
        )
        tmp_yaml = Path(tf.name)
    try:
        drift = reg.validate_against_yaml(tmp_yaml)
        assert any("input_schema_ref mismatch" in d for d in drift)
        assert any("output_schema_ref mismatch" in d for d in drift)
        assert any("allowed_tools drift" in d for d in drift)
        assert any("unregistered_agent" in d for d in drift)
    finally:
        tmp_yaml.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# 2. Backward-compatible execute_role + LocalArtifactPortAdapter + Workflow Errors
# ---------------------------------------------------------------------------


async def test_execute_role_artifact_port_and_workflow_errors(tmp_path: Path) -> None:
    from app.modules.connectors.adapters.storage import LocalArtifactStore

    # LocalArtifactPortAdapter
    port = LocalArtifactPortAdapter(store=LocalArtifactStore(base_dir=str(tmp_path)))
    ref = port.put_text("tests/deep-artifact.txt", "hello artifact")
    assert ref.uri == "apila://storage/tests/deep-artifact.txt"
    assert ref.sha256.startswith("sha256:")
    assert ref.size_bytes == 14

    # Workflow duplicate stage & missing file errors
    with pytest.raises(FileNotFoundError):
        load_workflow("does_not_exist_xyz")
    dup = WorkflowSpec(
        workflow_id="dup",
        name="Dup",
        stages=[
            StageSpec(name="s1", progress_pct=50, steps=[StepSpec(agent_id="discovery_agent")]),
            StageSpec(name="s1", progress_pct=100, steps=[StepSpec(agent_id="discovery_agent")]),
        ],
    )
    assert any("duplicate stage" in e for e in validate_workflow(dup))

    # execute_role backward-compat wrapper against live DB
    db = SessionLocal()
    try:
        assert sync_agents_from_yaml(db) == 19
        prod = db.query(Product).filter(Product.code == "PAY-CORE").one()
        agent = db.get(AgentDefinition, "discovery_agent")
        run = db.query(ResearchRun).filter(ResearchRun.product_id == prod.id).first()
        assert agent is not None and run is not None
        user = AuthUser(
            user_id="u-deep",
            email="deep@example-corp.local",
            display_name="Deep",
            roles=["PLATFORM_ADMIN"],
            acl_groups=["dept:payments", "engineering"],
        )
        out, warns, metrics = await execute_role(
            db, agent=agent, run=run, product=prod, user=user, stage_name="discover_sources", context={}
        )
        assert out["discovered_count"] >= 1
        assert isinstance(warns, list)
        assert "latency_ms" in metrics
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 3. Functional REST API Coverage (CRUD, 404/409/422, Quality, MCP, Publishing, Studio)
# ---------------------------------------------------------------------------


def test_functional_api_paths_errors_and_lifecycles() -> None:
    admin = _token()

    # Agents PATCH, 404 card/invoke/disabled agent
    patch = client.patch("/api/v1/agents/discovery_agent", headers=admin, json={"timeout_seconds": 120})
    assert patch.status_code == 200
    assert client.patch("/api/v1/agents/no_such_agent", headers=admin, json={"is_enabled": False}).status_code == 404
    assert client.get("/api/v1/agents/no_such_agent/card", headers=admin).status_code == 404
    assert (
        client.post("/api/v1/agents/no_such_agent/invoke", headers=admin, json={"product_code": "PAY-CORE"}).status_code
        == 404
    )
    assert (
        client.post("/api/v1/agents/discovery_agent/invoke", headers=admin, json={"product_code": "NO-SUCH-PROD"}).status_code
        == 404
    )

    # Temporarily disable an agent to verify 409 on standalone invoke
    client.patch("/api/v1/agents/auditor_agent", headers=admin, json={"is_enabled": False})
    try:
        dis = client.post("/api/v1/agents/auditor_agent/invoke", headers=admin, json={"product_code": "PAY-CORE"})
        assert dis.status_code == 409
    finally:
        client.patch("/api/v1/agents/auditor_agent", headers=admin, json={"is_enabled": True})

    # Workflows 404
    assert client.get("/api/v1/workflows/missing_wf", headers=admin).status_code == 404

    # Products 404 + PATCH + binding
    products = client.get("/api/v1/products", headers=admin).json()
    pay = next(p for p in products if p["code"] == "PAY-CORE")
    assert client.get(f"/api/v1/products/{uuid.uuid4()}", headers=admin).status_code == 404
    assert client.patch(f"/api/v1/products/{pay['id']}", headers=admin, json={"description": pay.get("description") or "Payments Core"}).status_code == 200

    # Connectors test + sync-jobs + 404
    conns = client.get("/api/v1/connectors", headers=admin).json()
    assert len(conns) >= 1
    assert client.post(f"/api/v1/connectors/{conns[0]['id']}/test", headers=admin).status_code == 200
    assert client.get("/api/v1/sync-jobs", headers=admin).status_code == 200
    assert client.post(f"/api/v1/connectors/{uuid.uuid4()}/test", headers=admin).status_code == 404

    # Quality profiles GET + PUT (valid + invalid sum)
    profiles = client.get("/api/v1/quality/profiles", headers=admin)
    assert profiles.status_code == 200
    bad_put = client.put(
        "/api/v1/quality/profiles/default",
        headers=admin,
        json={"weights": {"evidence_traceability": 50}},
    )
    assert bad_put.status_code in (400, 422)

    # Findings GET detail + 404
    findings = client.get("/api/v1/findings", headers=admin).json()
    assert len(findings) >= 1
    assert client.get(f"/api/v1/findings/{findings[0]['id']}", headers=admin).status_code == 200
    assert client.get(f"/api/v1/findings/{uuid.uuid4()}", headers=admin).status_code == 404

    # Studio dossiers list + section + 404
    dossiers = client.get("/api/v1/dossiers", headers=admin).json()
    if dossiers:
        d_id = dossiers[0]["id"]
        assert client.get(f"/api/v1/dossiers/{d_id}/sections/1", headers=admin).status_code == 200
        assert client.get(f"/api/v1/dossiers/{uuid.uuid4()}", headers=admin).status_code == 404

    # Publications list + diff + 404
    pubs = client.get("/api/v1/publications", headers=admin).json()
    if pubs:
        p_id = pubs[0]["id"]
        assert client.get(f"/api/v1/publications/{p_id}/diff", headers=admin).status_code == 200
    assert client.get(f"/api/v1/publications/{uuid.uuid4()}/diff", headers=admin).status_code == 404

    # MCP edge cases (invalid JSON-RPC, missing tool name, conflict edges, failed versions, unknown product)
    bad_rpc = client.post("/api/v1/mcp", headers=admin, json={"foo": "bar"}).json()
    assert bad_rpc["error"]["code"] == -32600
    no_name = client.post("/api/v1/mcp", headers=admin, json={"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {}}).json()
    assert no_name["error"]["code"] == -32602
    ce = client.post(
        "/api/v1/mcp",
        headers=admin,
        json={"jsonrpc": "2.0", "id": 10, "method": "tools/call", "params": {"name": "trace.get_conflict_edges", "arguments": {"product_code": "PAY-CORE"}}},
    ).json()
    assert ce["result"]["isError"] is False
    fv = client.post(
        "/api/v1/mcp",
        headers=admin,
        json={"jsonrpc": "2.0", "id": 11, "method": "tools/call", "params": {"name": "trace.get_failed_versions", "arguments": {"product_code": "PAY-CORE"}}},
    ).json()
    assert fv["result"]["isError"] is False
    miss_prod = client.post(
        "/api/v1/mcp",
        headers=admin,
        json={"jsonrpc": "2.0", "id": 12, "method": "tools/call", "params": {"name": "trace.list_sources", "arguments": {"product_code": "NOPE"}}},
    ).json()
    assert miss_prod["result"]["isError"] is True
