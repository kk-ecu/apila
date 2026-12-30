from __future__ import annotations

from datetime import datetime, timezone
import re
from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import AuthUser, get_current_user, require_roles
from app.models import (
    ChangeEvent,
    Entity,
    ImpactAssessment,
    Product,
    ResearchRun,
)
from app.modules.audit.router import record_audit

router = APIRouter(prefix="/monitoring", tags=["monitoring"])

_MATERIAL_KEYWORDS = re.compile(
    r"(?i)(api|endpoint|deprecat|kafka|dlq|idempotenc|retention|hsm|security|auth|schema|sla|nfr|timeout|breaking)"
)
_TRIVIAL_KEYWORDS = re.compile(r"(?i)(typo|spelling|formatting|whitespace|grammar)")


class ChangeEventCreate(BaseModel):
    product_code: str
    event_type: str = "page_updated"
    summary: str
    payload: dict[str, Any] = Field(default_factory=dict)


@router.post("/events", status_code=status.HTTP_201_CREATED)
def ingest_change_event(
    payload: ChangeEventCreate,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("RESEARCHER")),
) -> dict[str, Any]:
    product = db.scalar(select(Product).where(Product.code == payload.product_code.upper()))
    if not product:
        raise HTTPException(status_code=404, detail=f"Product '{payload.product_code}' not found.")

    ev = ChangeEvent(
        product_id=product.id,
        event_type=payload.event_type,
        summary=payload.summary,
        payload=payload.payload,
    )
    db.add(ev)
    db.flush()

    text = f"{payload.summary} {payload.payload}"
    is_material = bool(_MATERIAL_KEYWORDS.search(text)) and not (
        _TRIVIAL_KEYWORDS.search(payload.summary) and not _MATERIAL_KEYWORDS.search(payload.summary)
    )

    affected: list[str] = []
    triggered_run: ResearchRun | None = None
    if is_material:
        ents = db.scalars(select(Entity).where(Entity.product_id == product.id)).all()
        low = text.lower()
        affected = [e.name for e in ents if e.name.lower().split()[0] in low or e.canonical_key.replace("-", " ") in low][:5]
        if not affected and ents:
            affected = [ents[0].name]
        run_code = f"run-delta-{uuid.uuid4().hex[:6].upper()}"
        triggered_run = ResearchRun(
            run_code=run_code,
            product_id=product.id,
            triggered_by="monitoring.delta_trigger",
            trigger_type="change_event",
            operating_mode="governed_autonomous_publishing",
            scope_config={"source_event_id": str(ev.id), "affected_components": affected},
            status="pending",
            current_stage="version_intelligence",
            is_mock_data=product.is_mock,
            started_at=datetime.now(timezone.utc),
        )
        db.add(triggered_run)
        db.flush()

    assessment = ImpactAssessment(
        change_event_id=ev.id,
        material_impact=is_material,
        affected_components=affected,
        summary=(
            f"Material architectural drift detected — queued targeted delta run {triggered_run.run_code}."
            if triggered_run
            else "Non-material edit detected — recorded no-action result."
        ),
        triggered_run_id=triggered_run.id if triggered_run else None,
    )
    db.add(assessment)
    record_audit(
        db,
        actor_type="system",
        actor_id="monitoring.delta_trigger",
        action="monitoring.impact_assessed",
        resource_type="change_event",
        resource_id=str(ev.id),
        run_id=triggered_run.id if triggered_run else None,
        severity="warning" if is_material else "info",
        metadata={"material_impact": is_material, "affected": affected},
    )
    db.commit()
    return {
        "event_id": str(ev.id),
        "material_impact": is_material,
        "affected_components": affected,
        "summary": assessment.summary,
        "triggered_run_code": triggered_run.run_code if triggered_run else None,
    }


@router.get("/changes")
def list_changes(
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> list[dict[str, Any]]:
    rows = db.scalars(select(ChangeEvent).order_by(desc(ChangeEvent.detected_at)).limit(50)).all()
    out = []
    for ev in rows:
        imp = db.scalar(select(ImpactAssessment).where(ImpactAssessment.change_event_id == ev.id))
        run = db.get(ResearchRun, imp.triggered_run_id) if (imp and imp.triggered_run_id) else None
        out.append(
            {
                "id": str(ev.id),
                "event_type": ev.event_type,
                "summary": ev.summary,
                "detected_at": ev.detected_at.isoformat(),
                "material_impact": imp.material_impact if imp else False,
                "affected_components": imp.affected_components if imp else [],
                "assessment_summary": imp.summary if imp else "",
                "triggered_run_code": run.run_code if run else None,
            }
        )
    return out
