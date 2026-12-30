from datetime import datetime, timezone
from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import AuthUser, get_current_user, require_roles
from app.models import (
    Conflict,
    Gap,
    Product,
    QualityEvaluation,
    QualityGateResult,
    ResearchRun,
    ResolutionProposal,
)
from app.modules.audit.router import record_audit
from app.modules.plumbline.engine import (
    detect_and_persist_conflicts,
    detect_and_persist_gaps,
    evaluate_run_quality,
)

router = APIRouter(tags=["plumbline"])


class ConflictDecision(BaseModel):
    status: str  # acknowledged | resolved | escalated
    resolution_note: str = ""


class GapStatusUpdate(BaseModel):
    status: str  # open | proposed | accepted | closed | wont_fix


def _resolve_run(db: Session, run_code: str) -> ResearchRun:
    r = db.scalar(select(ResearchRun).where(ResearchRun.run_code == run_code))
    if not r:
        raise HTTPException(status_code=404, detail=f"Run '{run_code}' not found.")
    return r


def _serialize_eval(db: Session, ev: QualityEvaluation) -> dict[str, Any]:
    gates = db.scalars(
        select(QualityGateResult).where(QualityGateResult.evaluation_id == ev.id)
    ).all()
    return {
        "id": str(ev.id),
        "run_id": str(ev.run_id),
        "profile_name": ev.profile_name,
        "weights_snapshot": ev.weights_snapshot,
        "dimension_scores": ev.dimension_scores,
        "weighted_score": float(ev.weighted_score),
        "gates_passed": ev.gates_passed,
        "critical_defects": ev.critical_defects,
        "limitations_note": ev.limitations_note,
        "evaluated_at": ev.evaluated_at.isoformat() if ev.evaluated_at else None,
        "gates": [
            {
                "gate_key": g.gate_key,
                "label": g.label,
                "is_critical": g.is_critical,
                "passed": g.passed,
                "detail": g.detail,
                "affected_refs": g.affected_refs,
            }
            for g in gates
        ],
    }


@router.get("/conflicts")
def list_conflicts(
    run_code: str | None = Query(default=None),
    product_code: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> list[dict[str, Any]]:
    stmt = select(Conflict).order_by(Conflict.conflict_code)
    if run_code:
        r = _resolve_run(db, run_code)
        stmt = stmt.where(Conflict.run_id == r.id)
    elif product_code:
        prod = db.scalar(select(Product).where(Product.code == product_code.upper()))
        if not prod:
            return []
        run_ids = db.scalars(select(ResearchRun.id).where(ResearchRun.product_id == prod.id)).all()
        if not run_ids:
            return []
        stmt = stmt.where(Conflict.run_id.in_(run_ids))
    return [
        {
            "id": str(c.id),
            "conflict_code": c.conflict_code,
            "component": c.component_name,
            "severity": c.severity,
            "summary": c.summary,
            "claim_a": c.claim_a,
            "source_a": c.source_a,
            "claim_b": c.claim_b,
            "source_b": c.source_b,
            "status": c.resolution_status,
            "resolution_note": c.resolution_note,
            "resolved_by": c.resolved_by,
        }
        for c in db.scalars(stmt.limit(limit)).all()
    ]


@router.post("/conflicts/{conflict_id}/decision")
def decide_conflict(
    conflict_id: str,
    payload: ConflictDecision,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("ARCHITECT_REVIEWER")),
) -> dict[str, Any]:
    if payload.status not in ("acknowledged", "resolved", "escalated"):
        raise HTTPException(status_code=400, detail="Invalid conflict status.")
    c = db.get(Conflict, uuid.UUID(conflict_id))
    if not c:
        raise HTTPException(status_code=404, detail="Conflict not found.")
    c.resolution_status = payload.status
    c.resolution_note = payload.resolution_note
    c.resolved_by = user.email
    c.resolved_at = datetime.now(timezone.utc)
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action=f"conflict.{payload.status}",
        resource_type="conflict",
        resource_id=c.conflict_code,
        run_id=c.run_id,
        metadata={"note": payload.resolution_note},
    )
    db.commit()
    return {"id": str(c.id), "conflict_code": c.conflict_code, "status": c.resolution_status}


@router.get("/gaps")
def list_gaps(
    run_code: str | None = Query(default=None),
    product_code: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> list[dict[str, Any]]:
    stmt = select(Gap).order_by(Gap.gap_code)
    if run_code:
        r = _resolve_run(db, run_code)
        stmt = stmt.where(Gap.run_id == r.id)
    elif product_code:
        prod = db.scalar(select(Product).where(Product.code == product_code.upper()))
        if not prod:
            return []
        run_ids = db.scalars(select(ResearchRun.id).where(ResearchRun.product_id == prod.id)).all()
        if not run_ids:
            return []
        stmt = stmt.where(Gap.run_id.in_(run_ids))
    out = []
    for g in db.scalars(stmt.limit(limit)).all():
        props = db.scalars(select(ResolutionProposal).where(ResolutionProposal.gap_id == g.id)).all()
        out.append(
            {
                "id": str(g.id),
                "gap_code": g.gap_code,
                "component": g.component_name,
                "category": g.category,
                "severity": g.severity,
                "description": g.description,
                "missing_evidence": g.missing_evidence,
                "business_impact": g.business_impact,
                "technical_impact": g.technical_impact,
                "status": g.resolution_status,
                "proposals": [
                    {
                        "kind": p.proposal_kind,
                        "text": p.proposal_text,
                        "confidence": float(p.confidence) if p.confidence is not None else None,
                    }
                    for p in props
                ],
            }
        )
    return out


@router.post("/gaps/{gap_id}/status")
def update_gap_status(
    gap_id: str,
    payload: GapStatusUpdate,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("ARCHITECT_REVIEWER")),
) -> dict[str, Any]:
    if payload.status not in ("open", "proposed", "accepted", "closed", "wont_fix"):
        raise HTTPException(status_code=400, detail="Invalid gap status.")
    g = db.get(Gap, uuid.UUID(gap_id))
    if not g:
        raise HTTPException(status_code=404, detail="Gap not found.")
    g.resolution_status = payload.status
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="gap.status_updated",
        resource_type="gap",
        resource_id=g.gap_code,
        run_id=g.run_id,
        metadata={"status": payload.status},
    )
    db.commit()
    return {"id": str(g.id), "gap_code": g.gap_code, "status": g.resolution_status}


@router.post("/quality/evaluate")
def run_quality_evaluation(
    run_code: str = Query(...),
    profile_name: str = Query(default="default"),
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("RESEARCHER")),
) -> dict[str, Any]:
    run = _resolve_run(db, run_code)
    detect_and_persist_conflicts(db, run)
    detect_and_persist_gaps(db, run)
    ev, _ = evaluate_run_quality(db, run, profile_name=profile_name)
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="quality.evaluated",
        resource_type="quality_evaluation",
        resource_id=str(ev.id),
        run_id=run.id,
        severity="warning" if not ev.gates_passed else "info",
        metadata={"weighted_score": float(ev.weighted_score), "gates_passed": ev.gates_passed, "critical_defects": ev.critical_defects},
    )
    db.commit()
    return _serialize_eval(db, ev)


@router.get("/quality/evaluations")
def list_evaluations(
    run_code: str | None = Query(default=None),
    product_code: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> list[dict[str, Any]]:
    stmt = select(QualityEvaluation).order_by(desc(QualityEvaluation.evaluated_at)).limit(50)
    if run_code:
        r = _resolve_run(db, run_code)
        stmt = stmt.where(QualityEvaluation.run_id == r.id)
    elif product_code:
        prod = db.scalar(select(Product).where(Product.code == product_code.upper()))
        if not prod:
            return []
        run_ids = db.scalars(select(ResearchRun.id).where(ResearchRun.product_id == prod.id)).all()
        if not run_ids:
            return []
        stmt = stmt.where(QualityEvaluation.run_id.in_(run_ids))
    return [_serialize_eval(db, ev) for ev in db.scalars(stmt).all()]
