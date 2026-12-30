from __future__ import annotations

from datetime import date, datetime, timezone
import fnmatch
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.secrets import SecretResolutionError, resolve_secret
from app.models import (
    Connector,
    Document,
    DocumentProductLink,
    DocumentVersion,
    Product,
    ProductSourceBinding,
    SyncJob,
)
from app.modules.audit.router import record_audit
from app.modules.connectors.adapters.base import BaseConnector, ConnectorPermissionError
from app.modules.connectors.adapters.confluence import ConfluenceConnector
from app.modules.connectors.adapters.github import GitHubConnector
from app.modules.connectors.adapters.jira import JiraConnector
from app.modules.connectors.adapters.mock.mock_connectors import MockEnterpriseConnector
from app.modules.connectors.adapters.sharepoint import SharePointConnector
from app.modules.connectors.adapters.storage import get_artifact_store


def resolve_adapter(connector: Connector) -> BaseConnector:
    if connector.is_mock:
        return MockEnterpriseConnector(connector.connector_type)

    token = resolve_secret(connector.secret_ref)
    cfg = connector.config or {}
    email = str(cfg.get("email") or "").strip() or None
    if not email and cfg.get("email_secret_ref"):
        try:
            email = resolve_secret(str(cfg["email_secret_ref"]))
        except SecretResolutionError:
            email = None

    ctype = (connector.connector_type or "").lower()
    if ctype == "confluence":
        return ConfluenceConnector(
            base_url=connector.base_url,
            api_token=token,
            email=email,
            rate_limit_rpm=connector.rate_limit_rpm,
        )
    if ctype == "jira":
        return JiraConnector(
            base_url=connector.base_url,
            api_token=token,
            email=email,
            rate_limit_rpm=connector.rate_limit_rpm,
        )
    if ctype == "sharepoint":
        return SharePointConnector(
            base_url=connector.base_url,
            access_token=token,
            rate_limit_rpm=connector.rate_limit_rpm,
        )
    if ctype == "github":
        return GitHubConnector(
            base_url=connector.base_url,
            access_token=token,
            rate_limit_rpm=connector.rate_limit_rpm,
            include_patterns=cfg.get("include_patterns") or None,
            exclude_patterns=cfg.get("exclude_patterns") or None,
        )
    raise ValueError(
        f"Unsupported live connector type '{connector.connector_type}'. "
        "Supported live types: confluence, jira, sharepoint, github."
    )


def _item_matches_patterns(
    external_id: str,
    title: str,
    include_patterns: list[str] | None,
    exclude_patterns: list[str] | None,
) -> bool:
    candidates = [external_id, title]
    if ":" in external_id:
        candidates.append(external_id.split(":", 2)[-1])
    for pat in exclude_patterns or []:
        if any(fnmatch.fnmatch(c, pat) or fnmatch.fnmatch(c.lower(), pat.lower()) for c in candidates):
            return False
    if include_patterns:
        return any(
            fnmatch.fnmatch(c, pat) or fnmatch.fnmatch(c.lower(), pat.lower())
            for pat in include_patterns
            for c in candidates
        )
    return True


def _link_document_to_product(
    db: Session,
    *,
    doc: Document,
    product: Product | None,
    binding: ProductSourceBinding | None,
) -> bool:
    """Create idempotent DocumentProductLink; mark is_shared=True if >1 product links this doc."""
    if product is None:
        return False
    existing = db.scalar(
        select(DocumentProductLink).where(
            DocumentProductLink.document_id == doc.id,
            DocumentProductLink.product_id == product.id,
        )
    )
    if existing is not None:
        if binding is not None and existing.binding_id is None:
            existing.binding_id = binding.id
        return False

    other_links = db.scalars(
        select(DocumentProductLink).where(DocumentProductLink.document_id == doc.id)
    ).all()
    shared = len(other_links) > 0
    if shared:
        for ol in other_links:
            ol.is_shared = True
    db.add(
        DocumentProductLink(
            document_id=doc.id,
            product_id=product.id,
            binding_id=binding.id if binding else None,
            link_reason="shared_source" if shared else "primary",
            is_shared=shared,
        )
    )
    db.flush()
    return shared


async def run_connector_sync(
    db: Session,
    connector: Connector,
    *,
    actor_id: str,
    sync_mode: str = "incremental",
    product_code: str | None = "PAY-CORE",
    scope: str = "default",
    binding: ProductSourceBinding | None = None,
    resume_cursor: bool = False,
    since_date: date | None = None,
    until_date: date | None = None,
    max_revisions: int | None = None,
    include_patterns: list[str] | None = None,
    exclude_patterns: list[str] | None = None,
    era_label: str | None = None,
    page_size: int = 50,
    max_pages: int | None = None,
) -> dict[str, Any]:
    adapter = resolve_adapter(connector)
    store = get_artifact_store()
    product = (
        db.get(Product, binding.product_id)
        if binding is not None
        else (
            db.scalar(select(Product).where(Product.code == product_code.upper()))
            if product_code
            else None
        )
    )

    eff_scope = binding.scope_value if binding is not None else scope
    eff_since = since_date if since_date is not None else (binding.since_date if binding else None)
    eff_until = until_date if until_date is not None else (binding.until_date if binding else None)
    eff_max_rev = max_revisions if max_revisions is not None else (binding.max_revisions if binding else None)
    eff_include = include_patterns if include_patterns is not None else (list(binding.include_patterns or []) if binding else [])
    eff_exclude = exclude_patterns if exclude_patterns is not None else (list(binding.exclude_patterns or []) if binding else [])
    eff_era = era_label if era_label is not None else (binding.era_label if binding else None)

    initial_cursor: str | None = None
    if resume_cursor and binding is not None and isinstance(binding.cursor_state, dict):
        saved = binding.cursor_state.get("next_cursor")
        if saved:
            initial_cursor = str(saved)

    job = SyncJob(
        connector_id=connector.id,
        product_id=product.id if product else None,
        sync_mode=sync_mode,
        cursor_state={"start_cursor": initial_cursor, "scope": eff_scope, "era_label": eff_era},
        status="running",
        started_at=datetime.now(timezone.utc),
    )
    db.add(job)
    db.flush()

    scanned = 0
    changed = 0
    shared_linked = 0
    skipped_filtered = 0
    denied = 0
    errors: list[str] = []
    pages_done = 0

    cursor: str | None = initial_cursor
    next_cursor_saved: str | None = None
    while True:
        page = await adapter.discover(eff_scope, cursor=cursor, page_size=page_size)
        pages_done += 1
        for item in page.items:
            scanned += 1
            if not _item_matches_patterns(item.external_id, item.title, eff_include, eff_exclude):
                skipped_filtered += 1
                continue
            if item.modified_at is not None:
                m_date = item.modified_at.date()
                if eff_since is not None and m_date < eff_since:
                    skipped_filtered += 1
                    continue
                if eff_until is not None and m_date > eff_until:
                    skipped_filtered += 1
                    continue

            doc = db.scalar(
                select(Document).where(
                    Document.connector_id == connector.id,
                    Document.external_id == item.external_id,
                )
            )
            if doc is None:
                doc = Document(
                    connector_id=connector.id,
                    product_id=product.id if product else None,
                    external_id=item.external_id,
                    source_type=item.source_type,
                    canonical_title=item.title,
                    canonical_url=item.url,
                    parent_external_id=item.parent_external_id,
                    owner_name=item.owner_name,
                    acl_principals=item.acl_principals,
                    is_mock=item.is_mock,
                )
                db.add(doc)
                db.flush()
            else:
                doc.canonical_title = item.title
                doc.acl_principals = item.acl_principals
                doc.is_mock = item.is_mock

            if _link_document_to_product(db, doc=doc, product=product, binding=binding):
                shared_linked += 1

            item_era = eff_era or (item.metadata.get("era_label") if isinstance(item.metadata, dict) else None)

            if item.access_denied:
                denied += 1
                msg = item.access_error or f"403 Forbidden on {item.external_id}"
                errors.append(msg)
                existing_denied = db.scalar(
                    select(DocumentVersion).where(
                        DocumentVersion.document_id == doc.id,
                        DocumentVersion.version_label == item.version_label,
                        DocumentVersion.extraction_status == "failed",
                    )
                )
                if existing_denied is None:
                    db.add(
                        DocumentVersion(
                            document_id=doc.id,
                            version_label=item.version_label,
                            revision_number=item.revision_number,
                            content_hash="sha256:locked",
                            raw_object_key="",
                            author_name=item.author_name,
                            approval_status=item.approval_status,
                            authority_class="unresolved",
                            extraction_status="failed",
                            extraction_error=msg,
                            era_label=item_era,
                            source_binding_id=binding.id if binding else None,
                            meta={"is_mock": item.is_mock, "acl_denied": True},
                        )
                    )
                    changed += 1
                record_audit(
                    db,
                    actor_type="system",
                    actor_id=f"connector.{connector.connector_type}",
                    action="acl.denied",
                    resource_type="document",
                    resource_id=item.external_id,
                    severity="warning",
                    metadata={"error": msg, "acl_principals": item.acl_principals, "is_mock": item.is_mock},
                )
                continue

            # Persist version history where available (capped by max_revisions for 30-yr legacy docs)
            try:
                versions = await adapter.list_versions(item.external_id)
            except ConnectorPermissionError as exc:
                denied += 1
                errors.append(str(exc))
                continue

            if not versions:
                versions_to_save = [
                    (
                        item.version_label,
                        item.revision_number,
                        item.content_text,
                        item.author_name,
                        item.approval_status,
                        item.content_hash,
                        item.modified_at,
                    )
                ]
            else:
                v_list = versions
                if eff_max_rev is not None and eff_max_rev > 0 and len(v_list) > eff_max_rev:
                    # Keep the newest N revisions while retaining the oldest baseline when >1
                    if eff_max_rev == 1:
                        v_list = v_list[-1:]
                    else:
                        v_list = [v_list[0], *v_list[-(eff_max_rev - 1) :]]
                versions_to_save = [
                    (
                        v.version_label,
                        v.revision_number,
                        v.content_text,
                        v.author_name,
                        v.approval_status,
                        v.content_hash,
                        v.modified_at or item.modified_at,
                    )
                    for v in v_list
                ]

            for v_label, v_rev, v_text, v_author, v_status, v_hash, v_mod in versions_to_save:
                exists_v = db.scalar(
                    select(DocumentVersion).where(
                        DocumentVersion.document_id == doc.id,
                        DocumentVersion.version_label == v_label,
                        DocumentVersion.content_hash == v_hash,
                    )
                )
                if exists_v is not None:
                    if item_era and not exists_v.era_label:
                        exists_v.era_label = item_era
                    continue
                obj_key = f"{connector.connector_type}/{item.external_id}/{v_label}.txt"
                store.put_text(obj_key, v_text)
                ver_year = v_mod.year if v_mod else None
                db.add(
                    DocumentVersion(
                        document_id=doc.id,
                        version_label=v_label,
                        revision_number=v_rev,
                        content_hash=v_hash,
                        raw_object_key=obj_key,
                        author_name=v_author,
                        approval_status=v_status,
                        authority_class=(
                            "current_approved"
                            if (v_status == "approved" and (binding is None or binding.is_authoritative))
                            else ("historical" if v_status in ("archived", "superseded") else "unresolved")
                        ),
                        extraction_status="extracted",
                        era_label=item_era,
                        source_binding_id=binding.id if binding else None,
                        meta={
                            "is_mock": item.is_mock,
                            "labels": item.labels,
                            "related_external_ids": item.related_external_ids,
                            "comments": item.metadata.get("comments", []),
                            "changelog": item.metadata.get("changelog", []),
                            "attachments": [a.filename for a in item.attachments],
                            "modified_at": v_mod.isoformat() if v_mod else None,
                            "year": ver_year,
                            "is_authoritative_binding": bool(binding.is_authoritative) if binding else None,
                        },
                    )
                )
                changed += 1

        next_cursor_saved = page.next_cursor
        if binding is not None:
            binding.cursor_state = {
                "next_cursor": next_cursor_saved,
                "scope": eff_scope,
                "pages_done": pages_done,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            db.flush()

        if not page.next_cursor:
            break
        if max_pages is not None and pages_done >= max_pages:
            break
        cursor = page.next_cursor

    partial = next_cursor_saved is not None
    job.items_scanned = scanned
    job.items_changed = changed
    job.cursor_state = {
        "next_cursor": next_cursor_saved,
        "scope": eff_scope,
        "pages_done": pages_done,
        "era_label": eff_era,
    }
    job.status = "paused" if partial else "completed"
    job.error_summary = "; ".join(errors) if errors else None
    job.finished_at = datetime.now(timezone.utc)

    if binding is not None:
        binding.last_synced_at = datetime.now(timezone.utc)
        binding.last_sync_status = "partial" if partial else ("degraded" if denied > 0 else "healthy")
        linked_cnt = len(
            db.scalars(
                select(DocumentProductLink).where(
                    DocumentProductLink.product_id == binding.product_id,
                    DocumentProductLink.binding_id == binding.id,
                )
            ).all()
        )
        binding.docs_indexed = linked_cnt

    connector.last_health_at = datetime.now(timezone.utc)
    if denied > 0:
        connector.status = "degraded"
        connector.last_error = errors[0]
    else:
        connector.status = "healthy"
        connector.last_error = None

    record_audit(
        db,
        actor_type="user",
        actor_id=actor_id,
        action="connector.sync_completed",
        resource_type="sync_job",
        resource_id=str(job.id),
        severity="warning" if denied > 0 else "info",
        metadata={
            "connector": connector.name,
            "scope": eff_scope,
            "era_label": eff_era,
            "sync_mode": sync_mode,
            "items_scanned": scanned,
            "items_changed": changed,
            "shared_linked": shared_linked,
            "skipped_filtered": skipped_filtered,
            "acl_denied": denied,
            "partial": partial,
            "is_mock": connector.is_mock,
        },
    )
    db.commit()
    return {
        "job_id": str(job.id),
        "binding_id": str(binding.id) if binding else None,
        "scope": eff_scope,
        "era_label": eff_era,
        "status": job.status,
        "source_mode": "mock" if connector.is_mock else "live",
        "items_scanned": scanned,
        "items_changed": changed,
        "shared_linked": shared_linked,
        "skipped_filtered": skipped_filtered,
        "acl_denied": denied,
        "next_cursor": next_cursor_saved,
        "error_summary": job.error_summary,
    }


async def sync_product_bindings(
    db: Session,
    product: Product,
    *,
    actor_id: str,
    binding_ids: list[uuid.UUID] | None = None,
    only_authoritative: bool = False,
    era_label: str | None = None,
    connector_types: list[str] | None = None,
    resume_cursors: bool = True,
    dry_run: bool = False,
    page_size: int = 50,
    max_pages_per_binding: int | None = None,
) -> dict[str, Any]:
    """Fan out sync across 1..N enabled ProductSourceBindings ordered by priority_weight DESC."""
    stmt = (
        select(ProductSourceBinding)
        .where(ProductSourceBinding.product_id == product.id, ProductSourceBinding.enabled.is_(True))
        .order_by(ProductSourceBinding.priority_weight.desc(), ProductSourceBinding.is_authoritative.desc())
    )
    bindings = list(db.scalars(stmt).all())
    if binding_ids:
        bid_set = set(binding_ids)
        bindings = [b for b in bindings if b.id in bid_set]
    if only_authoritative:
        bindings = [b for b in bindings if b.is_authoritative]
    if era_label:
        bindings = [b for b in bindings if (b.era_label or "").lower() == era_label.lower()]

    plan: list[dict[str, Any]] = []
    for b in bindings:
        conn = db.get(Connector, b.connector_id)
        if conn is None:
            continue
        if connector_types and conn.connector_type.lower() not in {t.lower() for t in connector_types}:
            continue
        plan.append(
            {
                "binding": b,
                "connector": conn,
                "summary": {
                    "binding_id": str(b.id),
                    "connector": conn.name,
                    "connector_type": conn.connector_type,
                    "scope_type": b.scope_type,
                    "scope_value": b.scope_value,
                    "era_label": b.era_label,
                    "is_authoritative": b.is_authoritative,
                    "priority_weight": float(b.priority_weight or 1.0),
                    "resume_from_cursor": (b.cursor_state or {}).get("next_cursor") if resume_cursors else None,
                },
            }
        )

    if dry_run:
        return {
            "product_code": product.code,
            "dry_run": True,
            "bindings_planned": len(plan),
            "plan": [p["summary"] for p in plan],
        }

    results: list[dict[str, Any]] = []
    totals = {"items_scanned": 0, "items_changed": 0, "shared_linked": 0, "skipped_filtered": 0, "acl_denied": 0}
    for entry in plan:
        res = await run_connector_sync(
            db,
            entry["connector"],
            actor_id=actor_id,
            sync_mode="incremental" if resume_cursors else "full",
            product_code=product.code,
            binding=entry["binding"],
            resume_cursor=resume_cursors,
            page_size=page_size,
            max_pages=max_pages_per_binding,
        )
        results.append(res)
        for k in totals:
            totals[k] += int(res.get(k, 0))

    return {
        "product_code": product.code,
        "dry_run": False,
        "bindings_synced": len(results),
        "totals": totals,
        "results": results,
    }
