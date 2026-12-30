from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import AuthUser, get_current_user
from app.models import Document, DocumentProductLink, DocumentVersion, Product
from app.modules.audit.router import record_audit

router = APIRouter(prefix="/documents", tags=["documents"])


def _can_read(doc: Document, user: AuthUser) -> bool:
    if "PLATFORM_ADMIN" in user.roles:
        return True
    if not doc.acl_principals:
        return True
    return bool(set(doc.acl_principals).intersection(set(user.acl_groups)))


@router.get("")
def list_documents(
    source_type: str | None = Query(default=None),
    product_code: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    stmt = select(Document).order_by(desc(Document.updated_at)).limit(limit)
    if source_type:
        stmt = stmt.where(Document.source_type == source_type)
    if product_code:
        prod = db.scalar(select(Product).where(Product.code == product_code.upper()))
        if prod is None:
            return {"source_mode": "live", "acl_filtered_count": 0, "items": []}
        shared_ids = select(DocumentProductLink.document_id).where(
            DocumentProductLink.product_id == prod.id
        )
        stmt = stmt.where(
            or_(Document.product_id == prod.id, Document.id.in_(shared_ids))
        )
    rows = db.scalars(stmt).all()

    visible = [d for d in rows if _can_read(d, user)]
    hidden_count = len(rows) - len(visible)
    source_mode = "mock" if all(d.is_mock for d in visible) and visible else ("live" if visible and all(not d.is_mock for d in visible) else "mixed")

    return {
        "source_mode": source_mode if visible else "mock",
        "acl_filtered_count": hidden_count,
        "items": [
            {
                "id": str(d.id),
                "external_id": d.external_id,
                "source_type": d.source_type,
                "title": d.canonical_title,
                "url": d.canonical_url,
                "owner_name": d.owner_name,
                "acl_principals": d.acl_principals,
                "is_mock": d.is_mock,
            }
            for d in visible
        ],
    }


@router.get("/{doc_ref}/versions")
def list_document_versions(
    doc_ref: str,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        uid = uuid.UUID(doc_ref)
        doc = db.get(Document, uid)
    except ValueError:
        doc = db.scalar(select(Document).where(Document.external_id == doc_ref))
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if not _can_read(doc, user):
        record_audit(
            db,
            actor_type="user",
            actor_id=user.email,
            action="acl.denied",
            resource_type="document",
            resource_id=doc.external_id,
            severity="warning",
            metadata={"endpoint": "list_document_versions"},
        )
        db.commit()
        raise HTTPException(status_code=403, detail="Access denied by document ACL policy.")

    versions = db.scalars(
        select(DocumentVersion)
        .where(DocumentVersion.document_id == doc.id)
        .order_by(DocumentVersion.revision_number.asc().nulls_last(), DocumentVersion.extracted_at.asc())
    ).all()
    return {
        "document_id": str(doc.id),
        "external_id": doc.external_id,
        "title": doc.canonical_title,
        "is_mock": doc.is_mock,
        "versions": [
            {
                "id": str(v.id),
                "version_label": v.version_label,
                "revision_number": v.revision_number,
                "content_hash": v.content_hash,
                "author_name": v.author_name,
                "approval_status": v.approval_status,
                "authority_class": v.authority_class,
                "extraction_status": v.extraction_status,
                "extraction_error": v.extraction_error,
                "raw_object_key": v.raw_object_key,
                "metadata": v.meta or {},
            }
            for v in versions
        ],
    }
