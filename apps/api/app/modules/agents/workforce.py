from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.agent_sdk.contracts import (
    BudgetSpec,
    PermissionScope,
    ResponseEnvelope,
    TaskEnvelope,
    TraceContext,
)
from app.agent_sdk.registry import get_default_registry
from app.core.security import AuthUser
from app.models import AgentDefinition, Product, ResearchRun
from app.modules.agents.adapters import build_agent_context
from app.modules.agents.input_builder import build_stage_task_input
from app.modules.agents.persistence import HostPersistenceAdapter


async def invoke_agent(
    db: Session,
    *,
    task: TaskEnvelope[Any],
    user: AuthUser,
    run: ResearchRun | None = None,
    product: Product | None = None,
    allowed_tools_override: list[str] | None = None,
    persist_deltas: bool = True,
    data_classification: str = "internal",
    model_override: Any = None,
    investigation_mode: str = "single_pass",
) -> ResponseEnvelope[Any]:
    """Execute one versioned agent through the pure SDK + centralized ToolBroker."""
    registry = get_default_registry()
    handler = registry.get(task.agent_id, task.agent_version)
    allowed_tools = (
        list(allowed_tools_override)
        if allowed_tools_override is not None
        else list(handler.spec.allowed_tools)
    )
    ctx = build_agent_context(
        db,
        agent_id=handler.spec.agent_id,
        allowed_tools=allowed_tools,
        permission_scope=task.permission_scope,
        budget=task.budget,
        trace=task.trace,
        user=user,
        run=run,
        data_classification=data_classification,
        model_override=model_override,
        investigation_mode=investigation_mode,
    )
    response = await handler.invoke(task, ctx)
    if persist_deltas and run is not None and product is not None and response.status == "succeeded":
        HostPersistenceAdapter.apply_response(db, run=run, product=product, response=response)
    return response


async def execute_role(
    db: Session,
    *,
    agent: AgentDefinition,
    run: ResearchRun,
    product: Product,
    user: AuthUser,
    stage_name: str,
    context: dict[str, Any],
    trace: TraceContext | None = None,
) -> tuple[dict[str, Any], list[str], dict[str, Any]]:
    """Backward-compatible wrapper returning (output_dict, warnings, metrics_dict)."""
    registry = get_default_registry()
    handler = registry.get(agent.id)
    typed_input = build_stage_task_input(db, agent_id=agent.id, run=run, product=product, overrides=context)
    scope = PermissionScope(
        product_id=str(product.id),
        product_code=product.code,
        caller_acl_groups=list(user.acl_groups),
        caller_subject=user.email,
        can_write_external=(agent.id == "publisher_agent"),
    )
    budget = BudgetSpec(timeout_seconds=agent.timeout_seconds)
    tr = trace or TraceContext(correlation_id=run.run_code)
    task = TaskEnvelope(
        schema_id=handler.spec.input_schema_id,
        schema_version=handler.spec.input_schema_version,
        run_id=str(run.id),
        agent_id=handler.spec.agent_id,
        agent_version=handler.spec.version,
        stage_name=stage_name,
        idempotency_key=TaskEnvelope.make_idempotency_key(
            str(run.id),
            stage_name,
            handler.spec.agent_id,
            typed_input,
            agent_version=handler.spec.version,
            scope_id=scope.product_id,
        ),
        permission_scope=scope,
        budget=budget,
        trace=tr,
        payload=typed_input,
    )
    response = await invoke_agent(
        db,
        task=task,
        user=user,
        run=run,
        product=product,
        allowed_tools_override=list(agent.allowed_tools or handler.spec.allowed_tools),
        persist_deltas=True,
    )
    if response.status != "succeeded":
        err = response.error
        raise RuntimeError(f"{err.code}: {err.message}" if err else f"Agent {agent.id} failed")
    return response.output_dict(), list(response.warnings), response.metrics.model_dump(mode="json")
