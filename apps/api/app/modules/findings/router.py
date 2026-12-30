from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import AuthUser, get_current_user
from app.models import EvidenceRecord, Finding, Product, ResearchRun

router = APIRouter(prefix="/findings", tags=["findings"])


def _serialize(db: Session, f: Finding) -> dict[str, Any]:
    evs = db.scalars(select(EvidenceRecord).where(EvidenceRecord.finding_id == f.id)).all()
    product = db.get(Product, f.product_id)
    return {
        "id": str(f.id),
        "finding_code": f.finding_code,
        "run_id": str(f.run_id),
        "product_code": product.code if product else "",
        "component": f.component_name,
        "category": f.category,
        "claim": f.claim,
        "is_material": f.is_material,
        "evidence_status": f.evidence_status,
        "validity": f.validity,
        "confidence": float(f.confidence) if f.confidence is not None else None,
        "confidence_method": f.confidence_method,
        "review_status": f.review_status,
        "reviewer_notes": f.reviewer_notes,
        "created_by_agent": f.created_by_agent,
        "verified_by_agent": f.verified_by_agent,
        "evidence": [
            {
                "id": str(e.id),
                "document_version_id": str(e.document_version_id),
                "source_section": e.source_section,
                "excerpt": e.excerpt,
                "stance": e.stance,
                "source_url": e.source_url,
            }
            for e in evs
        ],
    }


@router.get("")
def list_findings(
    run_code: str | None = Query(default=None),
    product_code: str | None = Query(default=None),
    evidence_status: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=500),
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> list[dict[str, Any]]:
    stmt = select(Finding).order_by(Finding.finding_code)
    if run_code:
        run = db.scalar(select(ResearchRun).where(ResearchRun.run_code == run_code))
        if not run:
            return []
        stmt = stmt.where(Finding.run_id == run.id)
    elif product_code:
        prod = db.scalar(select(Product).where(Product.code == product_code.upper()))
        if not prod:
            return []
        stmt = stmt.where(Finding.product_id == prod.id)
    if evidence_status:
        stmt = stmt.where(Finding.evidence_status == evidence_status)
    return [_serialize(db, f) for f in db.scalars(stmt.limit(limit)).all()]


@router.get("/{finding_id}")
def get_finding(
    finding_id: str,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    f = db.get(Finding, uuid.UUID(finding_id))
    if not f:
        raise HTTPException(status_code=404, detail="Finding not found.")
    return _serialize(db, f)
