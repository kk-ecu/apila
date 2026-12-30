from datetime import datetime, timezone
from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.events import event_bus
from app.core.security import AuthUser, get_current_user, require_roles
from app.models import Product, ResearchRun, WorkflowCheckpoint
from app.modules.audit.router import record_audit

router = APIRouter(prefix="/runs", tags=["runs"])


class RunCreate(BaseModel):
    product_code: str
    operating_mode: str = "governed_autonomous_publishing"
    trigger_type: str = "manual"
    scope_config: dict[str, Any] = Field(default_factory=dict)
    token_budget: int = 250000
    cost_usd_budget: float = 6.0


class ResumeRequest(BaseModel):
    cost_usd_budget: float | None = None


def _resolve_run(db: Session, run_ref: str) -> ResearchRun:
    try:
        uid = uuid.UUID(run_ref)
        r = db.get(ResearchRun, uid)
    except ValueError:
        r = db.scalar(select(ResearchRun).where(ResearchRun.run_code == run_ref))
    if not r:
        raise HTTPException(status_code=404, detail="Research run not found.")
    return r


def _out(db: Session, r: ResearchRun) -> dict[str, Any]:
    product = db.get(Product, r.product_id)
    return {
        "id": str(r.id),
        "run_code": r.run_code,
        "product_id": str(r.product_id),
        "product_code": product.code if product else "",
        "product_name": product.name if product else "",
        "trigger_type": r.trigger_type,
        "operating_mode": r.operating_mode,
        "status": r.status,
        "current_stage": r.current_stage,
        "progress_pct": r.progress_pct,
        "rework_count": r.rework_count,
        "max_rework_loops": r.max_rework_loops,
        "tokens_used": r.tokens_used,
        "token_budget": r.token_budget,
        "cost_usd_actual": float(r.cost_usd_actual or 0),
        "cost_usd_budget": float(r.cost_usd_budget) if r.cost_usd_budget is not None else None,
        "pause_requested": r.pause_requested,
        "cancel_requested": r.cancel_requested,
        "is_mock_data": r.is_mock_data,
        "started_at": r.started_at.isoformat() if r.started_at else None,
        "paused_at": r.paused_at.isoformat() if r.paused_at else None,
        "finished_at": r.finished_at.isoformat() if r.finished_at else None,
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


@router.get("")
def list_runs(
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> list[dict[str, Any]]:
    rows = db.scalars(select(ResearchRun).order_by(desc(ResearchRun.created_at)).limit(100)).all()
    return [_out(db, r) for r in rows]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_run(
    payload: RunCreate,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("RESEARCHER")),
) -> dict[str, Any]:
    product = db.scalar(select(Product).where(Product.code == payload.product_code.upper()))
    if not product:
        raise HTTPException(status_code=404, detail=f"Product '{payload.product_code}' not found.")
    run_code = f"run-2026-{uuid.uuid4().hex[:6].upper()}"
    run = ResearchRun(
        run_code=run_code,
        product_id=product.id,
        triggered_by=user.email,
        trigger_type=payload.trigger_type,
        operating_mode=payload.operating_mode,
        scope_config=payload.scope_config,
        status="running",
        current_stage="init_run",
        progress_pct=5,
        token_budget=payload.token_budget,
        cost_usd_budget=payload.cost_usd_budget,
        is_mock_data=product.is_mock,
        started_at=datetime.now(timezone.utc),
    )
    db.add(run)
    db.flush()
    db.add(
        WorkflowCheckpoint(
            run_id=run.id,
            stage_name="init_run",
            checkpoint_seq=1,
            state_snapshot={"stage": "init_run", "product_code": product.code},
        )
    )
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="run.started",
        resource_type="research_run",
        resource_id=run.run_code,
        run_id=run.id,
        metadata={"mode": run.operating_mode, "product": product.code},
    )
    db.commit()
    db.refresh(run)
    await event_bus.publish(run.run_code, "run.status", {"status": "running", "stage": "init_run"})
    return _out(db, run)


@router.get("/{run_ref}")
def get_run(
    run_ref: str,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    return _out(db, _resolve_run(db, run_ref))


@router.post("/{run_ref}/pause")
async def pause_run(
    run_ref: str,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("RESEARCHER")),
) -> dict[str, Any]:
    r = _resolve_run(db, run_ref)
    if r.status not in ("running", "pending"):
        raise HTTPException(status_code=409, detail=f"Cannot pause run in status '{r.status}'.")
    r.pause_requested = True
    r.status = "paused"
    r.paused_at = datetime.now(timezone.utc)
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="run.paused",
        resource_type="research_run",
        resource_id=r.run_code,
        run_id=r.id,
    )
    db.commit()
    db.refresh(r)
    await event_bus.publish(r.run_code, "run.status", {"status": "paused", "stage": r.current_stage})
    return _out(db, r)


@router.post("/{run_ref}/resume")
async def resume_run(
    run_ref: str,
    payload: ResumeRequest | None = None,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("RESEARCHER")),
) -> dict[str, Any]:
    r = _resolve_run(db, run_ref)
    if r.status not in ("paused", "failed"):
        raise HTTPException(status_code=409, detail=f"Cannot resume run in status '{r.status}'.")
    if payload and payload.cost_usd_budget is not None:
        r.cost_usd_budget = payload.cost_usd_budget
    r.pause_requested = False
    r.status = "running"
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="run.resumed",
        resource_type="research_run",
        resource_id=r.run_code,
        run_id=r.id,
    )
    db.commit()
    db.refresh(r)
    await event_bus.publish(r.run_code, "run.status", {"status": "running", "stage": r.current_stage})
    return _out(db, r)


@router.post("/{run_ref}/cancel")
async def cancel_run(
    run_ref: str,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("RESEARCHER")),
) -> dict[str, Any]:
    r = _resolve_run(db, run_ref)
    if r.status in ("completed", "cancelled"):
        raise HTTPException(status_code=409, detail=f"Run is already '{r.status}'.")
    r.cancel_requested = True
    r.status = "cancelled"
    r.finished_at = datetime.now(timezone.utc)
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="run.cancelled",
        resource_type="research_run",
        resource_id=r.run_code,
        run_id=r.id,
    )
    db.commit()
    db.refresh(r)
    await event_bus.publish(r.run_code, "run.status", {"status": "cancelled", "stage": r.current_stage})
    return _out(db, r)


@router.get("/{run_ref}/checkpoints")
def list_checkpoints(
    run_ref: str,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> list[dict[str, Any]]:
    r = _resolve_run(db, run_ref)
    rows = db.scalars(
        select(WorkflowCheckpoint)
        .where(WorkflowCheckpoint.run_id == r.id)
        .order_by(WorkflowCheckpoint.checkpoint_seq)
    ).all()
    return [
        {
            "id": str(cp.id),
            "stage_name": cp.stage_name,
            "checkpoint_seq": cp.checkpoint_seq,
            "state_snapshot": cp.state_snapshot,
            "created_at": cp.created_at.isoformat(),
        }
        for cp in rows
    ]


@router.get("/{run_ref}/events")
async def stream_run_events(
    run_ref: str,
    max_events: int | None = Query(default=None, ge=1, le=50),
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
):
    r = _resolve_run(db, run_ref)
    initial = [
        {
            "id": "0",
            "event": "run.status",
            "data": {
                "run_id": r.run_code,
                "status": r.status,
                "stage": r.current_stage,
                "progress_pct": r.progress_pct,
                "is_mock_data": r.is_mock_data,
            },
        }
    ]
    return StreamingResponse(
        event_bus.subscribe(r.run_code, initial_events=initial, max_events=max_events),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/{run_ref}/execute")
async def execute_run(
    run_ref: str,
    fail_agent_once: str | None = Query(default=None, description="Optional fault-injection hook for retry tests"),
    workflow_id: str = Query(default="full_dossier", description="Declarative YAML workflow ID under config/workflows/"),
    use_idempotency_cache: bool | None = Query(default=None, description="Override workflow default idempotency cache setting"),
    investigation_mode: str | None = Query(default=None, description="Override investigation tier: single_pass | iterative | deep"),
    deep_mode: bool = Query(default=False, description="Force Tier-2 DeepAgentsMCPEngine (gracefully falls back to NativeIterativeEngine)"),
    async_mode: bool = Query(default=False, description="Enqueue job onto Redis worker queue and return HTTP 202 Accepted"),
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("RESEARCHER")),
):
    from fastapi.responses import JSONResponse
    from app.core.job_queue import enqueue_run_job
    from app.modules.orchestration.runner import execute_research_run

    r = _resolve_run(db, run_ref)
    if async_mode:
        job = enqueue_run_job(
            run_code=r.run_code,
            user_payload={
                "user_id": user.user_id,
                "email": user.email,
                "display_name": user.display_name,
                "roles": list(user.roles),
                "acl_groups": list(user.acl_groups),
                "auth_source": user.auth_source,
            },
            workflow_id=workflow_id,
            use_idempotency_cache=use_idempotency_cache,
            investigation_mode=investigation_mode,
            deep_mode=deep_mode,
            fail_agent_once=fail_agent_once,
        )
        await event_bus.publish(r.run_code, "run.queued", {"job_id": job["job_id"], "workflow_id": workflow_id})
        return JSONResponse(
            status_code=status.HTTP_202_ACCEPTED,
            content={
                "status": "queued",
                "run_code": r.run_code,
                "job_id": job["job_id"],
                "queue_backend": job["queue_backend"],
                "queue_depth": job["queue_depth"],
                "status_url": f"/api/v1/runs/{r.run_code}",
                "events_url": f"/api/v1/runs/{r.run_code}/events",
            },
        )

    return await execute_research_run(
        db,
        run=r,
        user=user,
        fail_agent_once=fail_agent_once,
        workflow_id=workflow_id,
        use_idempotency_cache=use_idempotency_cache,
        investigation_mode=investigation_mode,
        deep_mode=deep_mode,
    )


@router.get("/{run_ref}/agents")
def list_run_agents(
    run_ref: str,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> list[dict[str, Any]]:
    from app.models import AgentExecution

    r = _resolve_run(db, run_ref)
    rows = db.scalars(
        select(AgentExecution)
        .where(AgentExecution.run_id == r.id)
        .order_by(AgentExecution.created_at)
    ).all()
    return [
        {
            "id": str(ex.id),
            "agent_id": ex.agent_id,
            "stage_name": ex.stage_name,
            "status": ex.status,
            "attempt_number": ex.attempt_number,
            "input_tokens": ex.input_tokens,
            "output_tokens": ex.output_tokens,
            "cost_usd": float(ex.cost_usd or 0),
            "latency_ms": ex.latency_ms,
            "error_code": ex.error_code,
            "error_message": ex.error_message,
            "output_payload": ex.output_payload,
        }
        for ex in rows
    ]


@router.get("/{run_ref}/workflow")
def get_run_workflow(
    run_ref: str,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    from app.modules.orchestration.runner import STAGE_PLAN

    r = _resolve_run(db, run_ref)
    done_stages = {
        cp.stage_name
        for cp in db.scalars(select(WorkflowCheckpoint).where(WorkflowCheckpoint.run_id == r.id)).all()
    }
    nodes = []
    for stage_name, agent_ids, pct in STAGE_PLAN:
        st = "succeeded" if stage_name in done_stages else ("running" if r.current_stage == stage_name and r.status == "running" else "pending")
        nodes.append(
            {
                "id": stage_name,
                "stage": stage_name,
                "agents": agent_ids,
                "progress_pct": pct,
                "status": st,
            }
        )
    return {"run_code": r.run_code, "status": r.status, "nodes": nodes}

