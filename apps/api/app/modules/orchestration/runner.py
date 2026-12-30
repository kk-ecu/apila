from __future__ import annotations

from datetime import datetime, timezone
import time
from typing import Any
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent_sdk.contracts import (
    BudgetSpec,
    PermissionScope,
    TaskEnvelope,
    TraceContext,
)
from app.agent_sdk.registry import get_default_registry
from app.core.events import event_bus
from app.core.security import AuthUser
from app.models import (
    AgentDefinition,
    AgentExecution,
    Product,
    ResearchRun,
    WorkflowCheckpoint,
)
from app.modules.agents.input_builder import build_stage_task_input
from app.modules.agents.workforce import invoke_agent
from app.modules.audit.router import record_audit
from app.modules.orchestration.workflow_loader import load_workflow

# Backward-compatible export derived strictly from declarative config/workflows/full_dossier.yaml
STAGE_PLAN: list[tuple[str, list[str], int]] = load_workflow("full_dossier").to_stage_plan()


def _lookup_cached_execution(db: Session, idempotency_key: str) -> AgentExecution | None:
    """Return a previously succeeded execution with identical idempotency_key, if any."""
    stmt = (
        select(AgentExecution)
        .where(
            AgentExecution.status == "succeeded",
            AgentExecution.input_payload["idempotency_key"].astext == idempotency_key,
        )
        .order_by(AgentExecution.finished_at.desc())
        .limit(1)
    )
    return db.scalar(stmt)


async def execute_research_run(
    db: Session,
    *,
    run: ResearchRun,
    user: AuthUser,
    fail_agent_once: str | None = None,
    workflow_id: str = "full_dossier",
    use_idempotency_cache: bool | None = None,
    investigation_mode: str | None = None,
    deep_mode: bool = False,
) -> dict[str, Any]:
    """Execute (or resume from checkpoint) a declarative YAML workflow with SemVer pinning, caching & tiered investigation."""
    from app.modules.agents.investigation_router import EscalationPolicy, select_investigation_mode
    from app.modules.settings_router import load_governance_policies

    product = db.get(Product, run.product_id)
    if product is None:
        raise ValueError("Run product not found.")

    gov = load_governance_policies(db)
    esc_policy = EscalationPolicy(
        escalate_on_conflicts=gov.escalate_on_conflicts,
        escalate_on_gaps=gov.escalate_on_gaps,
        escalate_below_coverage_pct=gov.escalate_below_coverage_pct,
    )
    workflow = load_workflow(workflow_id)
    requested_inv_mode = investigation_mode or workflow.investigation_mode
    eff_inv_mode, escalation_reason = select_investigation_mode(
        requested_inv_mode,  # type: ignore[arg-type]
        deep_mode=deep_mode,
        policy=esc_policy,
    )
    cache_enabled = workflow.default_cache_enabled if use_idempotency_cache is None else use_idempotency_cache
    registry = get_default_registry()
    run_trace = TraceContext(correlation_id=run.run_code)

    completed_stages = {
        cp.stage_name
        for cp in db.scalars(select(WorkflowCheckpoint).where(WorkflowCheckpoint.run_id == run.id)).all()
    }
    seq = int(
        db.scalar(
            select(func.coalesce(func.max(WorkflowCheckpoint.checkpoint_seq), 0)).where(
                WorkflowCheckpoint.run_id == run.id
            )
        )
        or 0
    )
    run.status = "running"
    if not run.started_at:
        run.started_at = datetime.now(timezone.utc)
    db.commit()

    failed_once_triggered = False
    all_warnings: list[str] = []
    cache_hits = 0

    for stage in workflow.stages:
        stage_name = stage.name
        pct = stage.progress_pct
        if stage_name in completed_stages:
            continue

        db.refresh(run)
        if run.cancel_requested:
            run.status = "cancelled"
            run.finished_at = datetime.now(timezone.utc)
            db.commit()
            await event_bus.publish(run.run_code, "run.status", {"status": "cancelled", "stage": stage_name})
            return {"status": "cancelled", "stage": stage_name, "warnings": all_warnings}

        if run.pause_requested:
            run.status = "paused"
            run.paused_at = datetime.now(timezone.utc)
            db.commit()
            await event_bus.publish(run.run_code, "run.status", {"status": "paused", "stage": stage_name})
            return {"status": "paused", "stage": stage_name, "warnings": all_warnings}

        # Cost budget guardrail BEFORE running next stage
        if run.cost_usd_budget is not None and float(run.cost_usd_actual or 0) >= float(run.cost_usd_budget):
            run.status = "paused"
            run.pause_requested = True
            run.error_summary = "budget_exhausted"
            run.paused_at = datetime.now(timezone.utc)
            record_audit(
                db,
                actor_type="system",
                actor_id="orchestrator",
                action="run.budget_paused",
                resource_type="research_run",
                resource_id=run.run_code,
                run_id=run.id,
                severity="warning",
                metadata={"cost_actual": float(run.cost_usd_actual or 0), "budget": float(run.cost_usd_budget)},
            )
            db.commit()
            await event_bus.publish(run.run_code, "warning.raised", {"reason": "budget_exhausted", "stage": stage_name})
            return {"status": "paused", "reason": "budget_exhausted", "stage": stage_name, "warnings": all_warnings}

        run.current_stage = stage_name
        db.commit()
        stage_span = TraceContext(
            trace_id=run_trace.trace_id,
            parent_span_id=run_trace.span_id,
            correlation_id=run.run_code,
        )
        await event_bus.publish(run.run_code, "stage.changed", {"stage": stage_name, "progress_pct": pct})

        for step in stage.steps:
            aid = step.agent_id
            agent = db.get(AgentDefinition, aid)
            if agent is None or not agent.is_enabled:
                continue

            handler = registry.get(step.agent_id, step.version)
            spec = handler.spec
            typed_input = build_stage_task_input(
                db,
                agent_id=agent.id,
                run=run,
                product=product,
                overrides=step.input_overrides or None,
                investigation_mode=eff_inv_mode,
            )
            scope = PermissionScope(
                product_id=str(product.id),
                product_code=product.code,
                caller_acl_groups=list(user.acl_groups),
                caller_subject=user.email,
                can_write_external=(agent.id == "publisher_agent"),
            )
            exec_id = str(uuid.uuid4())
            agent_trace = TraceContext(
                trace_id=run_trace.trace_id,
                parent_span_id=stage_span.span_id,
                correlation_id=run.run_code,
            )
            # Cache key excludes run_id when cache_enabled so identical inputs across runs reuse results!
            idem_run_scope = "global-cache" if (cache_enabled and step.cacheable) else str(run.id)
            idem_key = TaskEnvelope.make_idempotency_key(
                idem_run_scope,
                stage_name,
                spec.agent_id,
                typed_input,
                agent_version=spec.version,
                scope_id=scope.product_id,
            )
            env = TaskEnvelope(
                schema_id=spec.input_schema_id,
                schema_version=spec.input_schema_version,
                execution_id=exec_id,
                run_id=str(run.id),
                agent_id=spec.agent_id,
                agent_version=spec.version,
                stage_name=stage_name,
                idempotency_key=idem_key,
                permission_scope=scope,
                budget=BudgetSpec(timeout_seconds=agent.timeout_seconds),
                trace=agent_trace,
                payload=typed_input,
            )

            # Optional idempotency cache hit (skipped if simulating failure for retry tests)
            if cache_enabled and step.cacheable and not (fail_agent_once and aid == fail_agent_once):
                cached = _lookup_cached_execution(db, idem_key)
                if cached is not None:
                    cache_hits += 1
                    cached_exec = AgentExecution(
                        run_id=run.id,
                        agent_id=agent.id,
                        stage_name=stage_name,
                        status="succeeded",
                        attempt_number=1,
                        input_payload=env.model_dump(mode="json"),
                        output_payload={**(cached.output_payload or {}), "_cache_hit": True},
                        input_tokens=0,
                        output_tokens=0,
                        cost_usd=0.0,
                        latency_ms=1,
                        started_at=datetime.now(timezone.utc),
                        finished_at=datetime.now(timezone.utc),
                    )
                    db.add(cached_exec)
                    db.commit()
                    await event_bus.publish(
                        run.run_code,
                        "agent.updated",
                        {
                            "agent_id": aid,
                            "agent_ref": spec.agent_ref,
                            "status": "succeeded",
                            "stage": stage_name,
                            "cache_hit": True,
                            "cost_usd": 0.0,
                            "trace_id": agent_trace.trace_id,
                        },
                    )
                    continue

            attempt = 0
            succeeded = False
            while attempt <= agent.max_retries and not succeeded:
                attempt += 1
                t0 = time.perf_counter()
                attempt_env = env.model_copy(update={"attempt": attempt})
                exec_row = AgentExecution(
                    run_id=run.id,
                    agent_id=agent.id,
                    stage_name=stage_name,
                    status="running",
                    attempt_number=attempt,
                    input_payload=attempt_env.model_dump(mode="json"),
                    started_at=datetime.now(timezone.utc),
                )
                db.add(exec_row)
                db.flush()

                try:
                    # Optional test hook for single-branch retry verification
                    if fail_agent_once and aid == fail_agent_once and not failed_once_triggered:
                        failed_once_triggered = True
                        raise TimeoutError(f"Simulated transient timeout on {aid} (attempt {attempt})")

                    response = await invoke_agent(
                        db,
                        task=attempt_env,
                        user=user,
                        run=run,
                        product=product,
                        allowed_tools_override=list(agent.allowed_tools) if agent.allowed_tools is not None else list(spec.allowed_tools),
                        persist_deltas=True,
                        investigation_mode=eff_inv_mode,
                    )
                    if response.status != "succeeded":
                        err = response.error
                        err_code = err.code if err else "AGENT_FAILED"
                        err_msg = err.message if err else f"{aid} returned status={response.status}"
                        retryable = bool(err.retryable) if err else False
                        exec_row.status = "retrying" if (retryable and attempt <= agent.max_retries) else "failed"
                        exec_row.error_code = err_code
                        exec_row.error_message = err_msg
                        exec_row.latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
                        exec_row.finished_at = datetime.now(timezone.utc)
                        db.commit()
                        if not retryable or attempt > agent.max_retries:
                            run.status = "failed"
                            run.error_summary = f"{aid} failed ({err_code}): {err_msg}"
                            db.commit()
                            return {
                                "status": "failed",
                                "stage": stage_name,
                                "error": run.error_summary,
                                "error_code": err_code,
                            }
                        continue

                    all_warnings.extend(response.warnings)
                    elapsed_s = time.perf_counter() - t0
                    exec_row.status = "succeeded"
                    exec_row.output_payload = response.output_dict()
                    exec_row.input_tokens = response.metrics.input_tokens
                    exec_row.output_tokens = response.metrics.output_tokens
                    exec_row.cost_usd = response.metrics.cost_usd
                    exec_row.latency_ms = max(1, int(elapsed_s * 1000))
                    exec_row.finished_at = datetime.now(timezone.utc)

                    from app.core.metrics import metrics as _m
                    _m.inc("apila_agent_executions_total", help_text="Agent execution count by role and status", agent_id=aid, status="succeeded")
                    _m.observe("apila_agent_duration_seconds", elapsed_s, help_text="Agent execution latency in seconds", agent_id=aid)
                    if exec_row.input_tokens:
                        _m.inc("apila_llm_tokens_total", float(exec_row.input_tokens), help_text="LLM tokens consumed", direction="input")
                    if exec_row.output_tokens:
                        _m.inc("apila_llm_tokens_total", float(exec_row.output_tokens), help_text="LLM tokens consumed", direction="output")
                    if exec_row.cost_usd:
                        _m.inc("apila_llm_cost_usd_total", float(exec_row.cost_usd), help_text="Cumulative LLM spend in USD")

                    run.tokens_used = int(run.tokens_used or 0) + exec_row.input_tokens + exec_row.output_tokens
                    run.cost_usd_actual = float(run.cost_usd_actual or 0.0) + float(exec_row.cost_usd)
                    db.commit()
                    succeeded = True
                    await event_bus.publish(
                        run.run_code,
                        "agent.updated",
                        {
                            "agent_id": aid,
                            "agent_ref": spec.agent_ref,
                            "status": "succeeded",
                            "stage": stage_name,
                            "cost_usd": float(exec_row.cost_usd),
                            "trace_id": agent_trace.trace_id,
                        },
                    )
                except Exception as exc:
                    exec_row.status = "retrying" if attempt <= agent.max_retries else "failed"
                    exec_row.error_code = type(exc).__name__
                    exec_row.error_message = str(exc)
                    exec_row.latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
                    exec_row.finished_at = datetime.now(timezone.utc)
                    db.commit()
                    if attempt > agent.max_retries:
                        run.status = "failed"
                        run.error_summary = f"{aid} failed: {exc}"
                        db.commit()
                        return {"status": "failed", "stage": stage_name, "error": run.error_summary}

        # Atomic checkpoint persisted after stage succeeds
        seq += 1
        db.add(
            WorkflowCheckpoint(
                run_id=run.id,
                stage_name=stage_name,
                checkpoint_seq=seq,
                state_snapshot={
                    "workflow_id": workflow.workflow_id,
                    "workflow_version": workflow.version,
                    "stage": stage_name,
                    "progress_pct": pct,
                    "warnings_count": len(all_warnings),
                    "cache_hits": cache_hits,
                    "investigation_mode": eff_inv_mode,
                    "escalation_reason": escalation_reason,
                    "trace_id": run_trace.trace_id,
                },
            )
        )
        run.progress_pct = pct
        db.commit()

    run.status = "completed_with_warnings" if all_warnings else "completed"
    run.finished_at = datetime.now(timezone.utc)
    record_audit(
        db,
        actor_type="system",
        actor_id="orchestrator",
        action="run.completed",
        resource_type="research_run",
        resource_id=run.run_code,
        run_id=run.id,
        severity="warning" if all_warnings else "info",
        metadata={
            "workflow_id": workflow.workflow_id,
            "workflow_version": workflow.version,
            "status": run.status,
            "cost_usd": float(run.cost_usd_actual or 0),
            "cache_hits": cache_hits,
            "investigation_mode": eff_inv_mode,
            "escalation_reason": escalation_reason,
            "warnings": len(all_warnings),
            "trace_id": run_trace.trace_id,
        },
    )
    db.commit()
    await event_bus.publish(run.run_code, "run.status", {"status": run.status, "stage": "completed", "progress_pct": 100})
    return {
        "status": run.status,
        "workflow_id": workflow.workflow_id,
        "run_code": run.run_code,
        "progress_pct": run.progress_pct,
        "tokens_used": run.tokens_used,
        "cost_usd_actual": float(run.cost_usd_actual or 0),
        "cache_hits": cache_hits,
        "investigation_mode": eff_inv_mode,
        "escalation_reason": escalation_reason,
        "trace_id": run_trace.trace_id,
        "warnings": all_warnings,
    }
