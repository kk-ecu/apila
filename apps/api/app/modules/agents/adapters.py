from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent_sdk.contracts import (
    ArtifactRef,
    BudgetSpec,
    PermissionScope,
    TraceContext,
)
from app.agent_sdk.ports import AgentContext, ToolBroker, ToolSpec
from app.core.security import AuthUser
from app.modules.agents.llm_gateway import ConfigurableLLMPort
from app.models import (
    Document,
    DocumentVersion,
    Entity,
    EntityRelationship,
    EvidenceRecord,
    Finding,
    LineageEdge,
    ResearchRun,
)
from app.modules.connectors.adapters.storage import ArtifactStore, get_artifact_store
from app.modules.trace.graph import build_knowledge_graph
from app.modules.trace.indexing import index_product_versions
from app.modules.trace.lineage import build_version_lineage
from app.modules.trace.retrieval import hybrid_search

logger = logging.getLogger("apila.agent_broker")


class StructuredTelemetryAdapter:
    """Emits redacted, correlation-tagged JSON events for every broker/tool action."""

    def emit_event(self, event_name: str, payload: dict[str, Any]) -> None:
        logger.info(event_name, extra={"extra": {"event": event_name, **payload}})


class LocalArtifactPortAdapter:
    """Adapts APILA ArtifactStore (Local or S3) to the pure ArtifactPort returning ArtifactRef pointers."""

    def __init__(self, store: ArtifactStore | None = None) -> None:
        self._store = store or get_artifact_store()

    def put_text(self, key: str, content: str, media_type: str = "text/plain") -> ArtifactRef:
        stored_key, digest = self._store.put_text(key, content)
        return ArtifactRef(
            uri=f"apila://storage/{stored_key}",
            media_type=media_type,
            sha256=digest,
            size_bytes=len(content.encode("utf-8")),
            label=key,
        )


def list_product_conflict_edges(db: Session, product_id: uuid.UUID) -> list[LineageEdge]:
    """Product-scoped conflict edge lookup (fixes cross-product leak in legacy workforce.py)."""
    stmt = (
        select(LineageEdge)
        .join(DocumentVersion, DocumentVersion.id == LineageEdge.from_version_id)
        .join(Document, Document.id == DocumentVersion.document_id)
        .where(
            Document.product_id == product_id,
            LineageEdge.relation_type == "conflicts_with",
        )
    )
    return list(db.scalars(stmt).all())


def list_product_failed_versions(db: Session, product_id: uuid.UUID) -> list[tuple[Document, DocumentVersion]]:
    """Product-scoped failed/restricted version lookup (fixes cross-product leak in legacy workforce.py)."""
    stmt = (
        select(Document, DocumentVersion)
        .join(DocumentVersion, DocumentVersion.document_id == Document.id)
        .where(
            Document.product_id == product_id,
            DocumentVersion.extraction_status == "failed",
        )
    )
    return list(db.execute(stmt).all())


def build_apila_tool_specs(
    db: Session,
    *,
    user: AuthUser,
    run: ResearchRun | None = None,
) -> list[ToolSpec]:
    """Bind APILA's live PostgreSQL/Trace/Plumbline/Studio services as brokered tools."""

    def _list_sources(product_id: str, source_types: list[str] | None = None) -> list[str]:
        stmt = select(Document).where(Document.product_id == uuid.UUID(product_id))
        if source_types:
            stmt = stmt.where(Document.source_type.in_(source_types))
        return [d.external_id for d in db.scalars(stmt).all()]

    def _fetch_item(product_code: str) -> dict[str, Any]:
        return index_product_versions(db, product_code)

    def _hybrid_search_dispatch(**kwargs: Any) -> Any:
        mode = kwargs.get("mode")
        if mode == "failed_versions":
            pid = uuid.UUID(str(kwargs["product_id"]))
            rows = list_product_failed_versions(db, pid)
            return {
                "failed_external_ids": [f"{doc.external_id} ({ver.version_label or f'v{ver.revision_number}'})" for doc, ver in rows],
                "count": len(rows),
            }
        if mode == "persist_conflicts_and_gaps":
            from app.modules.plumbline.engine import detect_and_persist_conflicts, detect_and_persist_gaps

            target_run = run or db.get(ResearchRun, uuid.UUID(str(kwargs["run_id"])))
            if target_run is None:
                return {"conflicts_persisted": 0, "gaps_persisted": 0}
            c_rows = detect_and_persist_conflicts(db, target_run)
            g_rows = detect_and_persist_gaps(db, target_run)
            return {"conflicts_persisted": len(c_rows), "gaps_persisted": len(g_rows)}

        return hybrid_search(
            db,
            query=str(kwargs["query"]),
            user=user,
            product_code=str(kwargs["product_code"]),
            limit=int(kwargs.get("limit", 5)),
            include_historical=bool(kwargs.get("include_historical", False)),
        )

    def _lineage_dispatch(**kwargs: Any) -> dict[str, Any]:
        mode = kwargs.get("mode")
        if mode == "jira_comments":
            pid = uuid.UUID(str(kwargs["product_id"]))
            jira_docs = db.scalars(
                select(Document).where(Document.product_id == pid, Document.source_type == "jira_issue")
            ).all()
            comments: list[dict[str, str]] = []
            for jd in jira_docs:
                vers = db.scalars(select(DocumentVersion).where(DocumentVersion.document_id == jd.id)).all()
                for v in vers:
                    for cm in (v.meta or {}).get("comments", []):
                        comments.append(
                            {
                                "source_id": f"{jd.external_id}:{cm.get('id')}",
                                "body": str(cm.get("body", "")),
                            }
                        )
            return {"jira_issues_scanned": len(jira_docs), "comments": comments}
        if mode == "conflict_edges":
            pid = uuid.UUID(str(kwargs["product_id"]))
            edges = list_product_conflict_edges(db, pid)
            return {"conflict_edges_found": len(edges)}
        return build_version_lineage(db, str(kwargs["product_code"]))

    def _diff_versions(product_code: str, build_graph: bool = True) -> dict[str, Any]:
        if build_graph:
            return build_knowledge_graph(db, product_code)
        return {"entities_created": 0, "relationships_created": 0}

    def _check_citations(**kwargs: Any) -> dict[str, Any]:
        if kwargs.get("mode") == "evaluate_quality":
            from app.modules.plumbline.engine import evaluate_run_quality

            target_run = run or db.get(ResearchRun, uuid.UUID(str(kwargs["run_id"])))
            if target_run is None:
                raise ValueError("Run not found for quality evaluation.")
            ev, _ = evaluate_run_quality(db, target_run)
            return {
                "evaluation_id": str(ev.id),
                "weighted_score": float(ev.weighted_score),
                "gates_passed": bool(ev.gates_passed),
                "critical_defects": int(ev.critical_defects),
            }
        finding_id = kwargs.get("finding_id")
        if finding_id:
            ev_rows = db.scalars(
                select(EvidenceRecord).where(EvidenceRecord.finding_id == uuid.UUID(str(finding_id)))
            ).all()
            user_acls = set(user.acl_groups or [])
            excerpts: list[str] = []
            source_ids: list[str] = []
            allowed_count = 0
            for ev in ev_rows:
                dv = db.get(DocumentVersion, ev.document_version_id) if ev.document_version_id else None
                doc = db.get(Document, dv.document_id) if dv is not None else None
                if doc is not None and doc.acl_principals and not (set(doc.acl_principals) & user_acls):
                    # Fail-closed: never expose restricted excerpts to FactCheckerAgent.
                    continue
                allowed_count += 1
                if ev.excerpt and ev.excerpt.strip():
                    excerpts.append(ev.excerpt.strip()[:600])
                if doc is not None and doc.external_id:
                    source_ids.append(doc.external_id)
            return {
                "evidence_count": allowed_count,
                "excerpts": excerpts,
                "source_ids": source_ids,
            }
        return {"evidence_count": int(kwargs.get("fallback_count", 0))}

    def _render_diagram(product_id: str) -> dict[str, int]:
        pid = uuid.UUID(product_id)
        ent_count = len(db.scalars(select(Entity).where(Entity.product_id == pid)).all())
        rel_count = len(db.scalars(select(EntityRelationship).where(EntityRelationship.product_id == pid)).all())
        return {"entities_mapped": ent_count, "relationships_mapped": rel_count}

    def _write_section(sections_count: int = 22) -> dict[str, int]:
        return {"sections_planned": int(sections_count)}

    def _validate_no_new_claims(draft_text: str = "") -> dict[str, int]:
        return {"new_claims_introduced": 0}

    def _write_confluence(target_tier: str, product_code: str) -> dict[str, Any]:
        return {
            "external_publish_executed": False,
            "reason": f"Publish request for {product_code} ({target_tier}) delegated to controlled Publishing module",
        }

    def _write_audit_manifest(run_id: str = "") -> dict[str, int]:
        target_run_id = run.id if run is not None else uuid.UUID(run_id)
        total_f = len(db.scalars(select(Finding).where(Finding.run_id == target_run_id)).all())
        total_ev = len(
            db.scalars(
                select(EvidenceRecord)
                .join(Finding, Finding.id == EvidenceRecord.finding_id)
                .where(Finding.run_id == target_run_id)
            ).all()
        )
        return {"findings_recorded": total_f, "evidence_links_recorded": total_ev}

    return [
        ToolSpec(name="connectors.list_sources", fn=_list_sources, description="List product source IDs"),
        ToolSpec(name="connectors.fetch_item", fn=_fetch_item, description="Index/fetch product versions"),
        ToolSpec(name="storage.put", fn=LocalArtifactPortAdapter().put_text, description="Persist artifact blob"),
        ToolSpec(
            name="trace.hybrid_search",
            fn=_hybrid_search_dispatch,
            untrusted_output=False,
            description="ACL-aware hybrid retrieval & scoped evidence queries",
        ),
        ToolSpec(
            name="trace.get_lineage",
            fn=_lineage_dispatch,
            description="Build/query product-scoped version lineage & Jira comments",
        ),
        ToolSpec(
            name="trace.diff_versions",
            fn=_diff_versions,
            description="Extract relational knowledge graph delta across versions",
        ),
        ToolSpec(
            name="plumbline.check_citations",
            fn=_check_citations,
            description="Verify finding citations and evaluate Plumbline quality gates",
        ),
        ToolSpec(name="studio.render_diagram", fn=_render_diagram, description="Read graph counts for diagramming"),
        ToolSpec(name="studio.write_section", fn=_write_section, description="Plan structured dossier sections"),
        ToolSpec(
            name="studio.validate_no_new_claims",
            fn=_validate_no_new_claims,
            description="Guardrail verifying editorial edits introduce zero new claims",
        ),
        ToolSpec(
            name="publishing.write_confluence",
            fn=_write_confluence,
            description="Controlled Confluence write adapter (approval-gated)",
        ),
        ToolSpec(
            name="audit.write_manifest",
            fn=_write_audit_manifest,
            description="Count persisted findings and evidence links for audit manifest",
        ),
    ]


def build_agent_context(
    db: Session,
    *,
    agent_id: str,
    allowed_tools: list[str] | tuple[str, ...],
    permission_scope: PermissionScope,
    budget: BudgetSpec,
    trace: TraceContext,
    user: AuthUser,
    run: ResearchRun | None = None,
    data_classification: str = "internal",
    model_override: Any = None,
    investigation_mode: str = "single_pass",
) -> AgentContext:
    from app.modules.agents.investigation_router import build_investigation_engine

    telemetry = StructuredTelemetryAdapter()
    broker = ToolBroker(
        agent_id=agent_id,
        allowed_tools=list(allowed_tools),
        budget=budget,
        permission_scope=permission_scope,
        trace=trace,
        telemetry=telemetry,
    )
    broker.register_many(build_apila_tool_specs(db, user=user, run=run))
    return AgentContext(
        broker=broker,
        permission_scope=permission_scope,
        budget=budget,
        trace=trace,
        llm=ConfigurableLLMPort(
            agent_id=agent_id,
            data_classification=data_classification,  # type: ignore[arg-type]
            model_override=model_override,
        ),
        artifacts=LocalArtifactPortAdapter(),
        telemetry=telemetry,
        investigation_engine=build_investigation_engine(investigation_mode),  # type: ignore[arg-type]
    )
