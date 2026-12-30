from datetime import date, datetime
from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import AuthUser, get_current_user, require_roles
from app.models import (
    Component,
    Conflict,
    Connector,
    Document,
    DocumentProductLink,
    DocumentVersion,
    Gap,
    Product,
    ProductSourceBinding,
    QualityEvaluation,
    ResearchRun,
)
from app.modules.audit.router import record_audit
from app.modules.connectors.sync_service import sync_product_bindings

router = APIRouter(prefix="/products", tags=["products"])


class ProductCreate(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=160)
    description: str = ""
    owner_name: str | None = None
    business_unit: str | None = None
    status: str = "active"
    is_mock: bool = False
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProductUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    owner_name: str | None = None
    business_unit: str | None = None
    status: str | None = None
    metadata: dict[str, Any] | None = None


class BindingCreate(BaseModel):
    connector_id: str
    scope_type: str
    scope_value: str
    is_authoritative: bool = False
    era_label: str | None = None
    priority_weight: float = Field(default=1.0, ge=0.1, le=5.0)
    since_date: date | None = None
    until_date: date | None = None
    max_revisions: int | None = Field(default=None, ge=1, le=200)
    include_patterns: list[str] = Field(default_factory=list)
    exclude_patterns: list[str] = Field(default_factory=list)
    enabled: bool = True


class BindingBulkCreate(BaseModel):
    connector_id: str
    scope_type: str
    scope_values: list[str] = Field(min_length=1, max_length=200)
    is_authoritative: bool = False
    era_label: str | None = None
    priority_weight: float = Field(default=1.0, ge=0.1, le=5.0)
    since_date: date | None = None
    until_date: date | None = None
    max_revisions: int | None = Field(default=None, ge=1, le=200)
    include_patterns: list[str] = Field(default_factory=list)
    exclude_patterns: list[str] = Field(default_factory=list)


class BindingUpdate(BaseModel):
    is_authoritative: bool | None = None
    era_label: str | None = None
    priority_weight: float | None = Field(default=None, ge=0.1, le=5.0)
    since_date: date | None = None
    until_date: date | None = None
    max_revisions: int | None = Field(default=None, ge=1, le=200)
    include_patterns: list[str] | None = None
    exclude_patterns: list[str] | None = None
    enabled: bool | None = None
    reset_cursor: bool = False


class BindingSyncRequest(BaseModel):
    binding_ids: list[str] | None = None
    only_authoritative: bool = False
    era_label: str | None = None
    connector_types: list[str] | None = None
    resume_cursors: bool = True
    dry_run: bool = False
    page_size: int = Field(default=50, ge=1, le=100)
    max_pages_per_binding: int | None = Field(default=None, ge=1, le=100)


class BindingOut(BaseModel):
    id: str
    product_id: str
    connector_id: str
    connector_name: str
    connector_type: str
    is_mock: bool
    scope_type: str
    scope_value: str
    is_authoritative: bool
    era_label: str | None
    priority_weight: float
    since_date: date | None
    until_date: date | None
    max_revisions: int | None
    include_patterns: list[str]
    exclude_patterns: list[str]
    enabled: bool
    cursor_state: dict[str, Any]
    last_synced_at: datetime | None
    last_sync_status: str | None
    docs_indexed: int
    created_at: datetime


class ProductOut(BaseModel):
    id: str
    code: str
    name: str
    description: str
    owner_name: str | None
    business_unit: str | None
    status: str
    is_mock: bool
    components_count: int
    bindings_count: int
    source_breakdown: dict[str, int] = Field(default_factory=dict)
    shared_docs_count: int = 0
    eras_count: int = 0
    indexed_docs: int = 0
    open_conflicts: int = 0
    critical_conflicts: int = 0
    open_gaps: int = 0
    latest_quality_score: float = 0.0
    gates_passed: bool = True
    latest_run_code: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


def _resolve_product(db: Session, product_ref: str) -> Product:
    try:
        uid = uuid.UUID(product_ref)
        p = db.get(Product, uid)
    except ValueError:
        p = db.scalar(select(Product).where(Product.code == product_ref.upper()))
    if not p:
        raise HTTPException(status_code=404, detail=f"Product '{product_ref}' not found.")
    return p


def _serialize_binding(db: Session, b: ProductSourceBinding) -> BindingOut:
    conn = db.get(Connector, b.connector_id)
    return BindingOut(
        id=str(b.id),
        product_id=str(b.product_id),
        connector_id=str(b.connector_id),
        connector_name=conn.name if conn else "unknown",
        connector_type=conn.connector_type if conn else "unknown",
        is_mock=bool(conn.is_mock) if conn else True,
        scope_type=b.scope_type,
        scope_value=b.scope_value,
        is_authoritative=bool(b.is_authoritative),
        era_label=b.era_label,
        priority_weight=float(b.priority_weight or 1.0),
        since_date=b.since_date,
        until_date=b.until_date,
        max_revisions=b.max_revisions,
        include_patterns=list(b.include_patterns or []),
        exclude_patterns=list(b.exclude_patterns or []),
        enabled=bool(b.enabled),
        cursor_state=dict(b.cursor_state or {}),
        last_synced_at=b.last_synced_at,
        last_sync_status=b.last_sync_status,
        docs_indexed=int(b.docs_indexed or 0),
        created_at=b.created_at,
    )


def _serialize_product(db: Session, p: Product) -> ProductOut:
    comp_count = db.scalar(select(func.count(Component.id)).where(Component.product_id == p.id)) or 0
    bindings = db.scalars(select(ProductSourceBinding).where(ProductSourceBinding.product_id == p.id)).all()
    breakdown: dict[str, int] = {"confluence": 0, "jira": 0, "sharepoint": 0, "github": 0}
    eras: set[str] = set()
    for b in bindings:
        conn = db.get(Connector, b.connector_id)
        if conn:
            key = (conn.connector_type or "").lower()
            breakdown[key] = breakdown.get(key, 0) + 1
        if b.era_label:
            eras.add(b.era_label)
    shared_cnt = (
        db.scalar(
            select(func.count(DocumentProductLink.id)).where(
                DocumentProductLink.product_id == p.id,
                DocumentProductLink.is_shared.is_(True),
            )
        )
        or 0
    )
    linked_doc_sub = select(DocumentProductLink.document_id).where(DocumentProductLink.product_id == p.id)
    indexed_docs_cnt = (
        db.scalar(
            select(func.count(Document.id)).where(
                or_(Document.product_id == p.id, Document.id.in_(linked_doc_sub))
            )
        )
        or 0
    )
    open_conflicts_cnt = (
        db.scalar(
            select(func.count(Conflict.id)).where(
                Conflict.product_id == p.id,
                Conflict.resolution_status == "open",
            )
        )
        or 0
    )
    critical_conflicts_cnt = (
        db.scalar(
            select(func.count(Conflict.id)).where(
                Conflict.product_id == p.id,
                Conflict.resolution_status == "open",
                Conflict.severity == "critical",
            )
        )
        or 0
    )
    open_gaps_cnt = (
        db.scalar(
            select(func.count(Gap.id)).where(
                Gap.product_id == p.id,
                Gap.resolution_status.in_(("open", "proposed")),
            )
        )
        or 0
    )
    latest_run = db.scalar(
        select(ResearchRun)
        .where(ResearchRun.product_id == p.id)
        .order_by(ResearchRun.created_at.desc())
        .limit(1)
    )
    latest_eval = db.scalar(
        select(QualityEvaluation)
        .join(ResearchRun, QualityEvaluation.run_id == ResearchRun.id)
        .where(ResearchRun.product_id == p.id)
        .order_by(QualityEvaluation.evaluated_at.desc())
        .limit(1)
    )
    return ProductOut(
        id=str(p.id),
        code=p.code,
        name=p.name,
        description=p.description,
        owner_name=p.owner_name,
        business_unit=p.business_unit,
        status=p.status,
        is_mock=p.is_mock,
        components_count=comp_count,
        bindings_count=len(bindings),
        source_breakdown=breakdown,
        shared_docs_count=shared_cnt,
        eras_count=len(eras),
        indexed_docs=indexed_docs_cnt,
        open_conflicts=open_conflicts_cnt,
        critical_conflicts=critical_conflicts_cnt,
        open_gaps=open_gaps_cnt,
        latest_quality_score=float(latest_eval.weighted_score) if latest_eval else 0.0,
        gates_passed=bool(latest_eval.gates_passed) if latest_eval else True,
        latest_run_code=latest_run.run_code if latest_run else None,
        metadata=dict(p.meta or {}),
        created_at=p.created_at,
    )


@router.get("", response_model=list[ProductOut])
def list_products(
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> list[ProductOut]:
    rows = db.scalars(select(Product).order_by(Product.code)).all()
    return [_serialize_product(db, p) for p in rows]


@router.post("", response_model=ProductOut, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("RESEARCHER")),
) -> ProductOut:
    existing = db.scalar(select(Product).where(Product.code == payload.code.upper()))
    if existing:
        raise HTTPException(status_code=409, detail=f"Product code '{payload.code.upper()}' already exists.")
    product = Product(
        code=payload.code.upper(),
        name=payload.name,
        description=payload.description,
        owner_name=payload.owner_name or user.display_name,
        business_unit=payload.business_unit,
        status=payload.status,
        is_mock=payload.is_mock,
        meta=payload.metadata,
    )
    db.add(product)
    db.flush()
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="product.created",
        resource_type="product",
        resource_id=product.code,
        metadata={"name": product.name, "is_mock": product.is_mock},
    )
    db.commit()
    db.refresh(product)
    return _serialize_product(db, product)


@router.get("/{product_id}", response_model=ProductOut)
def get_product(
    product_id: str,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> ProductOut:
    return _serialize_product(db, _resolve_product(db, product_id))


@router.patch("/{product_id}", response_model=ProductOut)
def update_product(
    product_id: str,
    payload: ProductUpdate,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("RESEARCHER")),
) -> ProductOut:
    p = _resolve_product(db, product_id)
    data = payload.model_dump(exclude_unset=True)
    if "metadata" in data:
        p.meta = data.pop("metadata") or {}
    for field, val in data.items():
        setattr(p, field, val)
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="product.updated",
        resource_type="product",
        resource_id=p.code,
        metadata=payload.model_dump(exclude_unset=True),
    )
    db.commit()
    db.refresh(p)
    return _serialize_product(db, p)


@router.get("/{product_id}/bindings", response_model=list[BindingOut])
def list_bindings(
    product_id: str,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> list[BindingOut]:
    p = _resolve_product(db, product_id)
    rows = db.scalars(
        select(ProductSourceBinding)
        .where(ProductSourceBinding.product_id == p.id)
        .order_by(ProductSourceBinding.priority_weight.desc(), ProductSourceBinding.created_at.asc())
    ).all()
    return [_serialize_binding(db, b) for b in rows]


@router.post("/{product_id}/bindings", response_model=BindingOut, status_code=status.HTTP_201_CREATED)
def add_binding(
    product_id: str,
    payload: BindingCreate,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("CONNECTOR_ADMIN")),
) -> BindingOut:
    p = _resolve_product(db, product_id)
    conn = db.get(Connector, uuid.UUID(payload.connector_id))
    if not conn:
        raise HTTPException(status_code=404, detail="Connector not found.")
    existing = db.scalar(
        select(ProductSourceBinding).where(
            ProductSourceBinding.product_id == p.id,
            ProductSourceBinding.connector_id == conn.id,
            ProductSourceBinding.scope_type == payload.scope_type,
            ProductSourceBinding.scope_value == payload.scope_value.strip(),
        )
    )
    if existing:
        raise HTTPException(status_code=409, detail="Binding already exists for this scope.")
    binding = ProductSourceBinding(
        product_id=p.id,
        connector_id=conn.id,
        scope_type=payload.scope_type,
        scope_value=payload.scope_value.strip(),
        is_authoritative=payload.is_authoritative,
        era_label=payload.era_label,
        priority_weight=payload.priority_weight,
        since_date=payload.since_date,
        until_date=payload.until_date,
        max_revisions=payload.max_revisions,
        include_patterns=payload.include_patterns,
        exclude_patterns=payload.exclude_patterns,
        enabled=payload.enabled,
    )
    db.add(binding)
    db.flush()
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="binding.created",
        resource_type="product",
        resource_id=p.code,
        metadata={"scope_type": binding.scope_type, "scope_value": binding.scope_value, "era_label": binding.era_label},
    )
    db.commit()
    db.refresh(binding)
    return _serialize_binding(db, binding)


@router.post("/{product_id}/bindings/bulk", status_code=status.HTTP_201_CREATED)
def add_bindings_bulk(
    product_id: str,
    payload: BindingBulkCreate,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("CONNECTOR_ADMIN")),
) -> dict[str, Any]:
    """Bind 1 to 200 Confluence spaces, Jira projects, SharePoint sites, or GitHub repos in one call."""
    p = _resolve_product(db, product_id)
    conn = db.get(Connector, uuid.UUID(payload.connector_id))
    if not conn:
        raise HTTPException(status_code=404, detail="Connector not found.")

    created: list[BindingOut] = []
    skipped = 0
    seen: set[str] = set()
    for raw in payload.scope_values:
        val = raw.strip()
        if not val or val.lower() in seen:
            continue
        seen.add(val.lower())
        exists = db.scalar(
            select(ProductSourceBinding).where(
                ProductSourceBinding.product_id == p.id,
                ProductSourceBinding.connector_id == conn.id,
                ProductSourceBinding.scope_type == payload.scope_type,
                ProductSourceBinding.scope_value == val,
            )
        )
        if exists:
            skipped += 1
            continue
        b = ProductSourceBinding(
            product_id=p.id,
            connector_id=conn.id,
            scope_type=payload.scope_type,
            scope_value=val,
            is_authoritative=payload.is_authoritative,
            era_label=payload.era_label,
            priority_weight=payload.priority_weight,
            since_date=payload.since_date,
            until_date=payload.until_date,
            max_revisions=payload.max_revisions,
            include_patterns=payload.include_patterns,
            exclude_patterns=payload.exclude_patterns,
            enabled=True,
        )
        db.add(b)
        db.flush()
        created.append(_serialize_binding(db, b))

    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="binding.bulk_created",
        resource_type="product",
        resource_id=p.code,
        metadata={"connector": conn.name, "created": len(created), "skipped": skipped, "era_label": payload.era_label},
    )
    db.commit()
    return {"product_code": p.code, "created_count": len(created), "skipped_count": skipped, "bindings": created}


@router.patch("/{product_id}/bindings/{binding_id}", response_model=BindingOut)
def update_binding(
    product_id: str,
    binding_id: str,
    payload: BindingUpdate,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("CONNECTOR_ADMIN")),
) -> BindingOut:
    p = _resolve_product(db, product_id)
    b = db.get(ProductSourceBinding, uuid.UUID(binding_id))
    if not b or b.product_id != p.id:
        raise HTTPException(status_code=404, detail="Binding not found for this product.")
    data = payload.model_dump(exclude_unset=True)
    reset_cursor = data.pop("reset_cursor", False)
    for k, v in data.items():
        setattr(b, k, v)
    if reset_cursor:
        b.cursor_state = {}
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="binding.updated",
        resource_type="binding",
        resource_id=str(b.id),
        metadata={"product_code": p.code, "updated": list(data.keys()), "reset_cursor": reset_cursor},
    )
    db.commit()
    db.refresh(b)
    return _serialize_binding(db, b)


@router.delete("/{product_id}/bindings/{binding_id}", status_code=status.HTTP_200_OK)
def delete_binding(
    product_id: str,
    binding_id: str,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("CONNECTOR_ADMIN")),
) -> dict[str, Any]:
    p = _resolve_product(db, product_id)
    b = db.get(ProductSourceBinding, uuid.UUID(binding_id))
    if not b or b.product_id != p.id:
        raise HTTPException(status_code=404, detail="Binding not found for this product.")
    scope_val = b.scope_value
    db.delete(b)
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="binding.deleted",
        resource_type="binding",
        resource_id=binding_id,
        metadata={"product_code": p.code, "scope_value": scope_val},
    )
    db.commit()
    return {"deleted": True, "id": binding_id}


@router.post("/{product_id}/bindings/sync")
async def fanout_sync_bindings(
    product_id: str,
    payload: BindingSyncRequest,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("RESEARCHER")),
) -> dict[str, Any]:
    """Fan out sync across all matching enabled bindings with persisted cursor resume."""
    p = _resolve_product(db, product_id)
    b_uuids = [uuid.UUID(x) for x in payload.binding_ids] if payload.binding_ids else None
    return await sync_product_bindings(
        db,
        p,
        actor_id=user.email,
        binding_ids=b_uuids,
        only_authoritative=payload.only_authoritative,
        era_label=payload.era_label,
        connector_types=payload.connector_types,
        resume_cursors=payload.resume_cursors,
        dry_run=payload.dry_run,
        page_size=payload.page_size,
        max_pages_per_binding=payload.max_pages_per_binding,
    )


@router.get("/{product_id}/shared-documents")
def list_shared_documents(
    product_id: str,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """Return ACL-filtered documents shared across this product and 1+ other products."""
    p = _resolve_product(db, product_id)
    is_admin = "PLATFORM_ADMIN" in user.roles
    user_acls = set(user.acl_groups or [])

    links = db.scalars(
        select(DocumentProductLink).where(
            DocumentProductLink.product_id == p.id,
            DocumentProductLink.is_shared.is_(True),
        )
    ).all()
    out: list[dict[str, Any]] = []
    for lnk in links:
        doc = db.get(Document, lnk.document_id)
        if not doc:
            continue
        if not is_admin and doc.acl_principals and not (set(doc.acl_principals) & user_acls):
            continue
        all_links = db.scalars(
            select(DocumentProductLink).where(DocumentProductLink.document_id == doc.id)
        ).all()
        prod_codes = sorted(
            {
                db.get(Product, al.product_id).code
                for al in all_links
                if db.get(Product, al.product_id) is not None
            }
        )
        out.append(
            {
                "document_id": str(doc.id),
                "external_id": doc.external_id,
                "title": doc.canonical_title,
                "source_type": doc.source_type,
                "url": doc.canonical_url,
                "linked_products": prod_codes,
                "link_reason": lnk.link_reason,
            }
        )
    return out


@router.get("/{product_id}/timeline")
def get_product_era_timeline(
    product_id: str,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Build the 'Aaha Moment' chronological era evolution view across all bound sources & versions."""
    p = _resolve_product(db, product_id)
    is_admin = "PLATFORM_ADMIN" in user.roles
    user_acls = set(user.acl_groups or [])

    bindings = db.scalars(
        select(ProductSourceBinding).where(ProductSourceBinding.product_id == p.id)
    ).all()
    doc_links = db.scalars(
        select(DocumentProductLink).where(DocumentProductLink.product_id == p.id)
    ).all()
    linked_doc_ids = {dl.document_id for dl in doc_links}
    shared_doc_ids = {dl.document_id for dl in doc_links if dl.is_shared}
    primary_docs = db.scalars(select(Document).where(Document.product_id == p.id)).all()
    all_doc_ids = linked_doc_ids | {d.id for d in primary_docs}

    eras: dict[str, dict[str, Any]] = {}

    def _bucket(label: str) -> dict[str, Any]:
        return eras.setdefault(
            label,
            {
                "era_label": label,
                "bindings_count": 0,
                "authoritative_bindings": 0,
                "docs_count": 0,
                "versions_count": 0,
                "shared_docs_count": 0,
                "source_types": {},
                "sample_titles": [],
                "years": [],
            },
        )

    for b in bindings:
        lbl = b.era_label or "Unassigned / General"
        entry = _bucket(lbl)
        entry["bindings_count"] += 1
        if b.is_authoritative:
            entry["authoritative_bindings"] += 1
        conn = db.get(Connector, b.connector_id)
        if conn:
            st = (conn.connector_type or "other").lower()
            entry["source_types"][st] = entry["source_types"].get(st, 0) + 1

    seen_doc_era: set[tuple[str, str]] = set()
    for doc_id in all_doc_ids:
        doc = db.get(Document, doc_id)
        if not doc:
            continue
        if not is_admin and doc.acl_principals and not (set(doc.acl_principals) & user_acls):
            continue
        vers = db.scalars(select(DocumentVersion).where(DocumentVersion.document_id == doc.id)).all()
        for v in vers:
            lbl = v.era_label or (v.meta or {}).get("era_label") or "Unassigned / General"
            entry = _bucket(lbl)
            entry["versions_count"] += 1
            if (lbl, str(doc.id)) not in seen_doc_era:
                seen_doc_era.add((lbl, str(doc.id)))
                entry["docs_count"] += 1
                if doc.id in shared_doc_ids:
                    entry["shared_docs_count"] += 1
                if len(entry["sample_titles"]) < 4:
                    entry["sample_titles"].append(doc.canonical_title)
            yr = (v.meta or {}).get("year")
            if isinstance(yr, int):
                entry["years"].append(yr)

    timeline_list = []
    for entry in eras.values():
        yrs = sorted(set(entry.pop("years")))
        entry["year_span"] = f"{yrs[0]}–{yrs[-1]}" if len(yrs) >= 2 else (str(yrs[0]) if yrs else "—")
        entry["sort_year"] = yrs[0] if yrs else 9999
        timeline_list.append(entry)
    timeline_list.sort(key=lambda e: (e["sort_year"], e["era_label"]))

    open_conflicts = db.scalars(
        select(Conflict).where(Conflict.product_id == p.id, Conflict.resolution_status == "open")
    ).all()

    return {
        "product_code": p.code,
        "product_name": p.name,
        "total_bindings": len(bindings),
        "total_documents": len(all_doc_ids),
        "shared_documents": len(shared_doc_ids),
        "open_conflicts": len(open_conflicts),
        "eras": timeline_list,
    }
