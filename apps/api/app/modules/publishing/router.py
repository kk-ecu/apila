from __future__ import annotations

from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import AuthUser, get_current_user, require_roles
from app.models import (
    Connector,
    Dossier,
    DossierSection,
    PublicationApproval,
    PublicationRequest,
    PublishedPage,
    QualityEvaluation,
)
from app.modules.audit.router import record_audit

router = APIRouter(prefix="/publications", tags=["publishing"])


class PublicationCreate(BaseModel):
    dossier_id: str
    target_space_key: str
    target_tier: str  # draft_space | authoritative_space
    target_page_title: str
    target_page_id: str | None = None


class ApprovalDecision(BaseModel):
    comment: str = ""


def _latest_gates_passed(db: Session, dossier: Dossier) -> tuple[bool, int]:
    ev = db.scalar(
        select(QualityEvaluation)
        .where(QualityEvaluation.run_id == dossier.run_id)
        .order_by(desc(QualityEvaluation.evaluated_at))
        .limit(1)
    )
    if ev is None:
        return False, 1
    return bool(ev.gates_passed), int(ev.critical_defects or 0)


async def _publish_live_or_deterministic(
    db: Session,
    req: PublicationRequest,
    dossier: Dossier,
    connector: Connector,
    actor: str,
) -> PublishedPage:
    """Publish to Confluence REST v2 when connector.is_mock=False; deterministic DB record for mocks."""
    import html as _html
    from app.modules.connectors.adapters.confluence import ConfluenceConnector
    from app.modules.connectors.sync_service import resolve_adapter

    existing_ver = int(
        db.scalar(
            select(func.coalesce(func.max(PublishedPage.confluence_version), 0)).where(
                PublishedPage.confluence_page_id == (req.target_page_id or f"CONF-{req.target_space_key}")
            )
        )
        or 0
    )

    if not connector.is_mock:
        sections = db.scalars(
            select(DossierSection)
            .where(DossierSection.dossier_id == dossier.id)
            .order_by(DossierSection.section_number.asc())
        ).all()
        html_parts = [f"<h1>{_html.escape(dossier.title)}</h1>"]
        for sec in sections:
            body_esc = _html.escape(sec.content_markdown or "").replace("\n", "<br/>")
            html_parts.append(f"<h2>{sec.section_number}. {_html.escape(sec.title)}</h2><p>{body_esc}</p>")
        storage_html = "\n".join(html_parts)
        adapter = resolve_adapter(connector)
        if not isinstance(adapter, ConfluenceConnector):
            raise HTTPException(status_code=400, detail="Target connector is not a live Confluence REST v2 adapter.")
        if req.target_page_id:
            result = await adapter.update_page(
                page_id=req.target_page_id,
                title=req.target_page_title,
                storage_html=storage_html,
                version_number=existing_ver + 1,
                message=f"APILA publish ({req.target_tier}) approved by {actor}",
            )
        else:
            result = await adapter.create_page(
                space_key=req.target_space_key,
                title=req.target_page_title,
                storage_html=storage_html,
            )
        page_id = result["page_id"]
        next_ver = int(result["version"])
        url = result["url"]
    else:
        page_id = req.target_page_id or f"CONF-{req.target_space_key}-{str(req.id)[:6].upper()}"
        next_ver = existing_ver + 1
        url = f"{(connector.base_url or 'https://example-corp.atlassian.net/wiki').rstrip('/')}/spaces/{req.target_space_key}/pages/{page_id}"

    pub = PublishedPage(
        request_id=req.id,
        dossier_id=dossier.id,
        confluence_page_id=page_id,
        confluence_version=next_ver,
        published_url=url,
    )
    db.add(pub)
    req.status = "published"
    if req.target_tier == "authoritative_space":
        dossier.status = "published"
    record_audit(
        db,
        actor_type="agent",
        actor_id="publisher_agent",
        action="publish.completed",
        resource_type="published_page",
        resource_id=page_id,
        run_id=dossier.run_id,
        metadata={
            "tier": req.target_tier,
            "space": req.target_space_key,
            "version": pub.confluence_version,
            "approved_by": actor,
            "is_mock": connector.is_mock,
            "live_api": not connector.is_mock,
        },
    )
    return pub


@router.get("")
def list_publications(
    product_code: str | None = None,
    limit: int = 50,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> list[dict[str, Any]]:
    from app.models import Product
    rows = db.scalars(select(PublicationRequest).order_by(desc(PublicationRequest.requested_at)).limit(min(max(limit, 1), 200))).all()
    out = []
    target_code = product_code.upper() if product_code else None
    for r in rows:
        dossier = db.get(Dossier, r.dossier_id)
        prod = db.get(Product, dossier.product_id) if dossier else None
        if target_code and (not prod or prod.code != target_code):
            continue
        gates_ok, defects = _latest_gates_passed(db, dossier) if dossier else (False, 1)
        pub = db.scalar(select(PublishedPage).where(PublishedPage.request_id == r.id))
        out.append(
            {
                "id": str(r.id),
                "dossier_id": str(r.dossier_id),
                "dossier_title": dossier.title if dossier else "Product Dossier",
                "product_code": prod.code if prod else None,
                "target_space_key": r.target_space_key,
                "target_tier": r.target_tier,
                "target_page_title": r.target_page_title,
                "status": r.status,
                "requested_by": r.requested_by,
                "requested_at": r.requested_at.isoformat() if r.requested_at else None,
                "gates_passed": gates_ok,
                "critical_defects": defects,
                "published_url": pub.published_url if pub else None,
                "confluence_version": pub.confluence_version if pub else None,
            }
        )
    return out


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_publication_request(
    payload: PublicationCreate,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("RESEARCHER")),
) -> dict[str, Any]:
    if payload.target_tier not in ("draft_space", "authoritative_space"):
        raise HTTPException(status_code=400, detail="Invalid target_tier.")
    dossier = db.get(Dossier, uuid.UUID(payload.dossier_id))
    if not dossier:
        raise HTTPException(status_code=404, detail="Dossier not found.")
    connector = db.scalar(select(Connector).where(Connector.connector_type == "confluence"))
    if not connector:
        raise HTTPException(status_code=400, detail="No Confluence connector configured.")

    gates_ok, defects = _latest_gates_passed(db, dossier)
    req = PublicationRequest(
        dossier_id=dossier.id,
        target_connector_id=connector.id,
        target_space_key=payload.target_space_key,
        target_tier=payload.target_tier,
        target_page_title=payload.target_page_title,
        target_page_id=payload.target_page_id,
        requested_by=user.email,
        status="pending_approval",
    )
    db.add(req)
    db.flush()

    published_url = None
    conf_ver = None
    if payload.target_tier == "draft_space":
        # Draft spaces auto-publish with warning banner disclosed (live REST v2 if connector.is_mock=False)
        pub = await _publish_live_or_deterministic(db, req, dossier, connector, actor="auto_draft_policy")
        published_url = pub.published_url
        conf_ver = pub.confluence_version
    elif not gates_ok:
        req.status = "blocked_by_gate"
        record_audit(
            db,
            actor_type="system",
            actor_id="publisher_agent",
            action="publish.blocked_by_gate",
            resource_type="publication_request",
            resource_id=str(req.id),
            run_id=dossier.run_id,
            severity="critical",
            metadata={"space": req.target_space_key, "critical_defects": defects},
        )
    else:
        record_audit(
            db,
            actor_type="user",
            actor_id=user.email,
            action="publish.requested",
            resource_type="publication_request",
            resource_id=str(req.id),
            run_id=dossier.run_id,
            metadata={"space": req.target_space_key, "tier": req.target_tier},
        )

    db.commit()
    return {
        "id": str(req.id),
        "status": req.status,
        "target_tier": req.target_tier,
        "gates_passed": gates_ok,
        "critical_defects": defects,
        "published_url": published_url,
        "confluence_version": conf_ver,
    }


@router.get("/{request_id}/diff")
async def get_publication_diff(
    request_id: str,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    req = db.get(PublicationRequest, uuid.UUID(request_id))
    if not req:
        raise HTTPException(status_code=404, detail="Publication request not found.")
    sec1 = db.scalar(
        select(DossierSection).where(
            DossierSection.dossier_id == req.dossier_id,
            DossierSection.section_number == 1,
        )
    )
    existing_excerpt = "(Baseline Confluence page snapshot — mock connector)"
    connector = db.get(Connector, req.target_connector_id)
    if connector and not connector.is_mock and req.target_page_id:
        from app.modules.connectors.sync_service import resolve_adapter
        adapter = resolve_adapter(connector)
        item = await adapter.fetch_item(req.target_page_id)
        existing_excerpt = (item.content_text or "")[:400]
    elif connector and not connector.is_mock and not req.target_page_id:
        existing_excerpt = "(New Confluence page — no existing baseline yet)"
    return {
        "request_id": str(req.id),
        "target_space_key": req.target_space_key,
        "target_tier": req.target_tier,
        "existing_excerpt": existing_excerpt,
        "proposed_excerpt": sec1.content_markdown[:400] if sec1 else "",
    }


@router.post("/{request_id}/approve")
async def approve_publication(
    request_id: str,
    payload: ApprovalDecision | None = None,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("PUBLICATION_APPROVER")),
) -> dict[str, Any]:
    req = db.get(PublicationRequest, uuid.UUID(request_id))
    if not req:
        raise HTTPException(status_code=404, detail="Publication request not found.")
    dossier = db.get(Dossier, req.dossier_id)
    connector = db.get(Connector, req.target_connector_id)
    if not dossier or not connector:
        raise HTTPException(status_code=404, detail="Referenced dossier or connector missing.")

    gates_ok, defects = _latest_gates_passed(db, dossier)
    if req.target_tier == "authoritative_space" and not gates_ok:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot approve authoritative publish: {defects} critical quality gate(s) failed.",
        )

    db.add(
        PublicationApproval(
            request_id=req.id,
            approver_email=user.email,
            decision="approved",
            comment=(payload.comment if payload else ""),
        )
    )
    pub = await _publish_live_or_deterministic(db, req, dossier, connector, actor=user.email)
    db.commit()
    return {
        "id": str(req.id),
        "status": req.status,
        "approved_by": user.email,
        "published_url": pub.published_url,
        "confluence_version": pub.confluence_version,
    }


@router.post("/{request_id}/reject")
def reject_publication(
    request_id: str,
    payload: ApprovalDecision,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("PUBLICATION_APPROVER")),
) -> dict[str, Any]:
    req = db.get(PublicationRequest, uuid.UUID(request_id))
    if not req:
        raise HTTPException(status_code=404, detail="Publication request not found.")
    req.status = "rejected"
    db.add(
        PublicationApproval(
            request_id=req.id,
            approver_email=user.email,
            decision="rejected",
            comment=payload.comment,
        )
    )
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="publish.rejected",
        resource_type="publication_request",
        resource_id=str(req.id),
        metadata={"comment": payload.comment},
    )
    db.commit()
    return {"id": str(req.id), "status": req.status}
