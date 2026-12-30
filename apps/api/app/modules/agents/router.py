from pathlib import Path
from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session
import yaml

from app.agent_sdk.contracts import (
    ENVELOPE_VERSION,
    BudgetSpec,
    DataSafety,
    PermissionScope,
    TaskEnvelope,
    TraceContext,
)
from app.agent_sdk.registry import get_default_registry
from app.core.config import get_settings
from app.core.db import get_db
from app.core.security import AuthUser, get_current_user, require_roles
from app.models import AgentDefinition, Product
from app.modules.agents.workforce import invoke_agent
from app.modules.audit.router import record_audit

router = APIRouter(prefix="/agents", tags=["agents"])


class AgentPatch(BaseModel):
    is_enabled: bool | None = None
    timeout_seconds: int | None = None
    max_retries: int | None = None
    model_profile: str | None = None


class AgentInvokeRequest(BaseModel):
    """Standard HTTP invocation request wrapping any agent's typed JSON payload."""

    model_config = ConfigDict(extra="forbid")

    envelope_version: str = ENVELOPE_VERSION
    version: str | None = None
    product_code: str = Field(..., min_length=1)
    stage_name: str = "standalone"
    execution_id: str | None = None
    correlation_id: str | None = None
    data_classification: str = "internal"
    model_override: dict[str, Any] | None = None
    investigation_mode: str = "single_pass"
    budget: BudgetSpec = Field(default_factory=BudgetSpec)
    data_safety: DataSafety = Field(default_factory=DataSafety)
    payload: dict[str, Any] = Field(default_factory=dict)


def sync_agents_from_yaml(db: Session, path: Path | None = None) -> int:
    cfg_path = path or (get_settings().config_dir / "agents.yaml")
    data = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    count = 0
    for item in data.get("agents", []):
        existing = db.get(AgentDefinition, item["id"])
        if existing is None:
            db.add(AgentDefinition(**item))
        else:
            existing.name = item["name"]
            existing.description = item["description"]
            existing.execution_kind = item["execution_kind"]
            existing.allowed_tools = item["allowed_tools"]
            existing.permission_scope = item["permission_scope"]
            existing.input_schema_ref = item["input_schema_ref"]
            existing.output_schema_ref = item["output_schema_ref"]
        count += 1
    db.commit()
    return count


def _out(a: AgentDefinition) -> dict[str, Any]:
    registry = get_default_registry()
    meta: dict[str, Any] = {}
    try:
        spec = registry.get(a.id).spec
        meta = {
            "agent_ref": spec.agent_ref,
            "sdk_version": spec.version,
            "reuse_tier": spec.reuse_tier,
            "input_schema_id": spec.input_schema_id,
            "input_schema_version": spec.input_schema_version,
            "output_schema_id": spec.output_schema_id,
            "output_schema_version": spec.output_schema_version,
        }
    except KeyError:
        meta = {"agent_ref": f"{a.id}@{a.version}", "reuse_tier": "unregistered"}

    return {
        "id": a.id,
        "role_number": a.role_number,
        "name": a.name,
        "execution_kind": a.execution_kind,
        "version": a.version,
        "description": a.description,
        "input_schema_ref": a.input_schema_ref,
        "output_schema_ref": a.output_schema_ref,
        "allowed_tools": a.allowed_tools,
        "permission_scope": a.permission_scope,
        "timeout_seconds": a.timeout_seconds,
        "max_retries": a.max_retries,
        "model_profile": a.model_profile,
        "is_enabled": a.is_enabled,
        **meta,
    }


@router.get("")
def list_agents(
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> list[dict[str, Any]]:
    rows = db.scalars(select(AgentDefinition).order_by(AgentDefinition.role_number)).all()
    return [_out(a) for a in rows]


@router.get("/schemas")
def get_agent_schemas(_: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    """Export versioned JSON Schema contracts for all 19 agents and standard envelopes."""
    registry = get_default_registry()
    return {
        "envelope_version": ENVELOPE_VERSION,
        "agents_count": len(registry.list_agents()),
        "agent_refs": registry.list_refs(),
        "schemas": registry.export_schemas(),
    }


@router.get("/{agent_id}/card")
def get_agent_card(
    agent_id: str,
    version: str | None = Query(default=None),
    _: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Return A2A-compatible Agent Card for cross-platform discovery."""
    registry = get_default_registry()
    try:
        handler = registry.get(agent_id, version)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return handler.agent_card()


@router.post("/{agent_id}/invoke")
async def invoke_agent_endpoint(
    agent_id: str,
    req: AgentInvokeRequest,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Standalone, contract-validated HTTP invocation for any registered APILA agent."""
    registry = get_default_registry()
    try:
        handler = registry.get(agent_id, req.version)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    agent_row = db.get(AgentDefinition, agent_id)
    if agent_row is not None and not agent_row.is_enabled:
        raise HTTPException(status_code=409, detail=f"Agent '{agent_id}' is currently disabled.")

    product = db.scalar(select(Product).where(Product.code == req.product_code))
    if product is None:
        raise HTTPException(status_code=404, detail=f"Product '{req.product_code}' not found.")

    spec = handler.spec
    scope = PermissionScope(
        product_id=str(product.id),
        product_code=product.code,
        caller_acl_groups=list(user.acl_groups),
        caller_subject=user.email,
        can_write_external=(spec.agent_id == "publisher_agent" and "PUBLICATION_APPROVER" in user.roles),
    )
    trace = TraceContext(correlation_id=req.correlation_id or f"invoke-{uuid.uuid4().hex[:10]}")
    task = TaskEnvelope(
        envelope_version=req.envelope_version,
        schema_id=spec.input_schema_id,
        schema_version=spec.input_schema_version,
        execution_id=req.execution_id or str(uuid.uuid4()),
        run_id="standalone",
        agent_id=spec.agent_id,
        agent_version=spec.version,
        stage_name=req.stage_name,
        idempotency_key=TaskEnvelope.make_idempotency_key(
            "standalone",
            req.stage_name,
            spec.agent_id,
            req.payload,
            agent_version=spec.version,
            scope_id=scope.product_id,
        ),
        permission_scope=scope,
        data_safety=req.data_safety,
        budget=req.budget,
        trace=trace,
        payload=req.payload,
    )
    from app.modules.models.schemas import ModelSelectionOverride

    parsed_override = ModelSelectionOverride.model_validate(req.model_override) if req.model_override else None
    response = await invoke_agent(
        db,
        task=task,
        user=user,
        run=None,
        product=product,
        allowed_tools_override=(
            list(agent_row.allowed_tools)
            if (agent_row is not None and agent_row.allowed_tools is not None)
            else list(spec.allowed_tools)
        ),
        persist_deltas=False,
        data_classification=req.data_classification,
        model_override=parsed_override,
        investigation_mode=req.investigation_mode,
    )
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="agent.invoked_standalone",
        resource_type="agent_definition",
        resource_id=spec.agent_ref,
        severity="info" if response.status == "succeeded" else "warning",
        metadata={
            "status": response.status,
            "product_code": product.code,
            "trace_id": trace.trace_id,
            "idempotency_key": task.idempotency_key,
            "error_code": response.error.code if response.error else None,
        },
    )
    db.commit()
    return response.model_dump(mode="json")


@router.patch("/{agent_id}")
def update_agent(
    agent_id: str,
    payload: AgentPatch,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("PLATFORM_ADMIN")),
) -> dict[str, Any]:
    agent = db.get(AgentDefinition, agent_id)
    if not agent:
        raise HTTPException(status_code=404, detail="Agent role not found.")
    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(agent, k, v)
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="agent.updated",
        resource_type="agent_definition",
        resource_id=agent_id,
        metadata=updates,
    )
    db.commit()
    db.refresh(agent)
    return _out(agent)
