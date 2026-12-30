import difflib
from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import AuthUser, get_current_user, require_roles
from app.models import (
    Document,
    DocumentVersion,
    Entity,
    EntityRelationship,
    LineageEdge,
    Product,
)
from app.modules.audit.router import record_audit
from app.modules.connectors.adapters.storage import get_artifact_store
from app.modules.documents.router import _can_read
from app.modules.trace.graph import build_knowledge_graph
from app.modules.trace.indexing import index_product_versions
from app.modules.trace.lineage import build_version_lineage
from app.modules.trace.retrieval import hybrid_search

router = APIRouter(tags=["trace"])


@router.post("/trace/index")
def run_trace_pipeline(
    product_code: str = "PAY-CORE",
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("RESEARCHER")),
) -> dict[str, Any]:
    idx_stats = index_product_versions(db, product_code)
    lin_stats = build_version_lineage(db, product_code)
    grp_stats = build_knowledge_graph(db, product_code)
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="trace.indexed",
        resource_type="product",
        resource_id=product_code.upper(),
        metadata={**idx_stats, **lin_stats, **grp_stats},
    )
    db.commit()
    return {
        "product_code": product_code.upper(),
        "indexing": idx_stats,
        "lineage": lin_stats,
        "graph": grp_stats,
    }


@router.get("/documents/{doc_ref:path}/lineage")
def get_document_lineage(
    doc_ref: str,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        doc = db.get(Document, uuid.UUID(doc_ref))
    except ValueError:
        doc = db.scalar(select(Document).where(Document.external_id == doc_ref))
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if not _can_read(doc, user):
        raise HTTPException(status_code=403, detail="Access denied by document ACL policy.")

    vers = db.scalars(select(DocumentVersion).where(DocumentVersion.document_id == doc.id)).all()
    ver_ids = [v.id for v in vers]
    edges = db.scalars(
        select(LineageEdge).where(
            (LineageEdge.from_version_id.in_(ver_ids)) | (LineageEdge.to_version_id.in_(ver_ids))
        )
    ).all() if ver_ids else []

    def _label(vid: uuid.UUID) -> str:
        dv = db.get(DocumentVersion, vid)
        if not dv:
            return str(vid)
        d = db.get(Document, dv.document_id)
        return f"{d.external_id if d else '?'} {dv.version_label}"

    return {
        "document_id": str(doc.id),
        "external_id": doc.external_id,
        "versions": [
            {
                "id": str(v.id),
                "version_label": v.version_label,
                "approval_status": v.approval_status,
                "authority_class": v.authority_class,
                "authority_rationale": v.authority_rationale,
            }
            for v in vers
        ],
        "edges": [
            {
                "from": _label(e.from_version_id),
                "to": _label(e.to_version_id),
                "relation_type": e.relation_type,
                "confidence": float(e.confidence) if e.confidence is not None else None,
                "evidence_note": e.evidence_note,
                "detected_by": e.detected_by,
            }
            for e in edges
        ],
    }


@router.get("/versions/compare")
def compare_versions(
    left: str = Query(..., description="DocumentVersion UUID"),
    right: str = Query(..., description="DocumentVersion UUID"),
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    lv = db.get(DocumentVersion, uuid.UUID(left))
    rv = db.get(DocumentVersion, uuid.UUID(right))
    if not lv or not rv:
        raise HTTPException(status_code=404, detail="One or both versions not found.")
    ld = db.get(Document, lv.document_id)
    rd = db.get(Document, rv.document_id)
    if (ld and not _can_read(ld, user)) or (rd and not _can_read(rd, user)):
        raise HTTPException(status_code=403, detail="Access denied by document ACL policy.")

    store = get_artifact_store()
    lt = store.get_text(lv.raw_object_key) if lv.raw_object_key and store.exists(lv.raw_object_key) else ""
    rt = store.get_text(rv.raw_object_key) if rv.raw_object_key and store.exists(rv.raw_object_key) else ""
    diff_lines = list(
        difflib.unified_diff(
            lt.splitlines(),
            rt.splitlines(),
            fromfile=f"{ld.external_id if ld else left} {lv.version_label}",
            tofile=f"{rd.external_id if rd else right} {rv.version_label}",
            lineterm="",
        )
    )
    return {
        "left": {
            "id": str(lv.id),
            "external_id": ld.external_id if ld else "",
            "version_label": lv.version_label,
            "approval_status": lv.approval_status,
            "authority_class": lv.authority_class,
            "authority_rationale": lv.authority_rationale,
        },
        "right": {
            "id": str(rv.id),
            "external_id": rd.external_id if rd else "",
            "version_label": rv.version_label,
            "approval_status": rv.approval_status,
            "authority_class": rv.authority_class,
            "authority_rationale": rv.authority_rationale,
        },
        "unified_diff": diff_lines,
    }


@router.get("/products/{product_ref}/graph")
def get_product_graph(
    product_ref: str,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    product = db.scalar(select(Product).where(Product.code == product_ref.upper()))
    if not product:
        raise HTTPException(status_code=404, detail="Product not found.")
    entities = db.scalars(select(Entity).where(Entity.product_id == product.id)).all()
    rels = db.scalars(select(EntityRelationship).where(EntityRelationship.product_id == product.id)).all()
    ent_names = {e.id: e.name for e in entities}
    return {
        "product_code": product.code,
        "entities": [
            {
                "id": str(e.id),
                "type": e.entity_type,
                "canonical_key": e.canonical_key,
                "name": e.name,
                "sources": (e.attributes or {}).get("sources", []),
            }
            for e in entities
        ],
        "relationships": [
            {
                "from": ent_names.get(r.from_entity_id, str(r.from_entity_id)),
                "to": ent_names.get(r.to_entity_id, str(r.to_entity_id)),
                "relation_type": r.relation_type,
                "confidence": float(r.confidence) if r.confidence is not None else None,
            }
            for r in rels
        ],
    }


@router.get("/evidence/search")
def search_evidence(
    q: str = Query(..., min_length=1),
    product_code: str | None = Query(default=None),
    include_historical: bool = Query(default=True),
    include_drafts: bool = Query(default=True),
    era_label: str | None = Query(default=None),
    from_year: int | None = Query(default=None, ge=1970, le=2100),
    to_year: int | None = Query(default=None, ge=1970, le=2100),
    limit: int = Query(default=8, ge=1, le=25),
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    items = hybrid_search(
        db,
        query=q,
        user=user,
        product_code=product_code,
        include_historical=include_historical,
        include_drafts=include_drafts,
        era_label=era_label,
        from_year=from_year,
        to_year=to_year,
        limit=limit,
    )
    return {
        "query": q,
        "include_historical": include_historical,
        "include_drafts": include_drafts,
        "era_label": era_label,
        "from_year": from_year,
        "to_year": to_year,
        "count": len(items),
        "items": items,
    }
