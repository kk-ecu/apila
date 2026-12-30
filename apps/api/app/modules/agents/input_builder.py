from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent_sdk.schemas import (
    AuditInput,
    BridgeGapInput,
    ConflictInput,
    DiagramInput,
    DiscoveryInput,
    EditorialInput,
    FactCheckInput,
    FinderInput,
    FindingSnapshot,
    GapInput,
    PublishInput,
    RaterInput,
    ResearchPlanInput,
    ResearchQuerySpec,
    ReviewerInput,
    ScraperInput,
    SectionDraftInput,
    TrackInput,
    VersionIntelInput,
)
from app.models import EvidenceRecord, Finding, Product, ResearchRun

# Domain research profiles live in HOST configuration, NEVER hardcoded inside pure agents.
_PAY_CORE_REQUIREMENTS_SPECS = [
    ResearchQuerySpec(
        finding_code="F-005",
        component="Reconciliation Engine",
        category="requirement",
        query="NFR-04 reconciliation 45 minutes cutoff",
        claim_template="End-of-day ledger reconciliation must complete within 45 minutes of 19:00 UTC cutoff (NFR-04).",
        is_material=True,
        evidence_status="partially_verified",
        validity="current",
        confidence=0.90,
        confidence_method="Extracted from hybrid retrieval; awaiting independent Fact Checker",
        limit=1,
    )
]

_PAY_CORE_ARCHITECTURE_SPECS = [
    ResearchQuerySpec(
        finding_code="F-001",
        component="Clearing Gateway",
        category="architecture",
        query="Kafka clearing.tx.v1 asynchronous",
        claim_template="Payment instructions are processed asynchronously via Kafka topic `clearing.tx.v1`.",
        is_material=True,
        evidence_status="partially_verified",
        validity="current",
        confidence=0.93,
        confidence_method="Grounded in Approved Confluence V4 / OpenAPI 2.4 chunks",
        limit=2,
    ),
    ResearchQuerySpec(
        finding_code="F-006",
        component="Legacy Queue Bridge",
        category="architecture",
        query="RabbitMQ clearing.inbound",
        claim_template="RabbitMQ queue `clearing.inbound` belongs to historical V2/V3 architecture superseded by Kafka V4.",
        is_material=False,
        evidence_status="historical",
        validity="historical",
        confidence=0.92,
        confidence_method="Verified historical via lineage edges",
        include_historical=True,
        preferred_authority="historical",
        stance="contextualises",
        limit=2,
    ),
]

_PAY_CORE_JIRA_SPECS = [
    ResearchQuerySpec(
        finding_code="F-007",
        component="Fee Calculator",
        category="ops",
        query="PAY-482 webhook retry backoff",
        claim_template="Partner webhook retry likely uses capped exponential backoff [Inference — unconfirmed in runbook].",
        is_material=False,
        evidence_status="inferred",
        validity="unknown",
        confidence=0.42,
        confidence_method="Explicitly labelled inference from open bug PAY-390",
        preferred_external_id="PAY-390",
        stance="contextualises",
        limit=2,
    )
]

_PAY_CORE_CONFLICT_PROBES = [
    ResearchQuerySpec(
        finding_code="F-002",
        component="Idempotency Ledger",
        category="architecture",
        query="idempotency 48 hours 72h PAY-482",
        claim_template="Approved V4 defines 48-hour idempotency retention, contradicting Jira PAY-482 (72h hotfix deployed).",
        is_material=True,
        evidence_status="conflicting",
        validity="current",
        confidence=0.91,
        confidence_method="Preserved both conflicting claims without silent overwrite",
        stance="contradicts",
        limit=2,
    ),
    ResearchQuerySpec(
        finding_code="F-003",
        component="Settlement Fallback API",
        category="api",
        query="/v2/settle/sync decommissioned active",
        claim_template="Draft ISO 20022 V2 claims POST /v2/settle/sync is decommissioned, contradicting Approved V4 and OpenAPI 2.4.",
        is_material=True,
        evidence_status="conflicting",
        validity="unknown",
        confidence=0.89,
        confidence_method="Cross-repo contradiction preserved for Architecture Board",
        stance="contradicts",
        limit=2,
    ),
]


def _default_track_specs(product_code: str, track: str, product_name: str = "") -> list[ResearchQuerySpec]:
    if product_code == "PAY-CORE":
        return {
            "requirements": _PAY_CORE_REQUIREMENTS_SPECS,
            "architecture": _PAY_CORE_ARCHITECTURE_SPECS,
            "jira": _PAY_CORE_JIRA_SPECS,
            "conflicts": _PAY_CORE_CONFLICT_PROBES,
        }.get(track, [])

    subject = (product_name or product_code).strip()
    if track == "requirements":
        return [
            ResearchQuerySpec(
                finding_code="F-REQ-001",
                component=subject,
                category="requirement",
                query=f"{subject} SLA SLO NFR availability latency requirement",
                claim_template=f"Documented functional and non-functional requirements retrieved for {subject}.",
                is_material=True,
                evidence_status="partially_verified",
                validity="current",
                confidence=0.80,
                confidence_method="Retrieved via hybrid search; awaiting independent Fact Checker",
                limit=2,
            )
        ]
    if track == "architecture":
        return [
            ResearchQuerySpec(
                finding_code="F-ARC-001",
                component=subject,
                category="architecture",
                query=f"{subject} architecture components integration API service",
                claim_template=f"Core architecture, integration boundaries, and interfaces retrieved for {subject}.",
                is_material=True,
                evidence_status="partially_verified",
                validity="current",
                confidence=0.82,
                confidence_method="Retrieved via hybrid search across authoritative and active sources",
                limit=2,
            )
        ]
    if track == "jira":
        return [
            ResearchQuerySpec(
                finding_code="F-ENG-001",
                component=subject,
                category="ops",
                query=f"{subject} hotfix migration incident bug change ticket",
                claim_template=f"Engineering change history and operational notes retrieved for {subject}.",
                is_material=False,
                evidence_status="partially_verified",
                validity="unknown",
                confidence=0.65,
                confidence_method="Extracted from engineering/operational records",
                stance="contextualises",
                limit=2,
            )
        ]
    if track == "conflicts":
        return [
            ResearchQuerySpec(
                finding_code="F-CON-001",
                component=subject,
                category="architecture",
                query=f"{subject} deprecated legacy timeout retention override conflict",
                claim_template=f"Potential drift or contradiction probe executed across indexed versions of {subject}.",
                is_material=False,
                evidence_status="partially_verified",
                validity="unknown",
                confidence=0.70,
                confidence_method="Cross-version probe; dynamic Plumbline scan records confirmed contradictions",
                stance="contextualises",
                limit=2,
            )
        ]
    return []


def _finding_snapshots(db: Session, run: ResearchRun) -> list[FindingSnapshot]:
    """Read-only snapshots for independent Reviewer/Fact Checker (NO Researcher CoT!)."""
    rows = db.scalars(select(Finding).where(Finding.run_id == run.id)).all()
    snaps: list[FindingSnapshot] = []
    for f in rows:
        ev_count = len(db.scalars(select(EvidenceRecord).where(EvidenceRecord.finding_id == f.id)).all())
        snaps.append(
            FindingSnapshot(
                id=str(f.id),
                finding_code=f.finding_code,
                component_name=f.component_name or "",
                category=f.category,
                claim=f.claim,
                evidence_status=f.evidence_status,
                validity=f.validity,
                review_status=f.review_status,
                evidence_count=ev_count,
                is_material=bool(f.is_material),
            )
        )
    return snaps


_SOURCE_TYPE_MAP: dict[str, str] = {
    "confluence": "confluence_page",
    "confluence_page": "confluence_page",
    "jira": "jira_issue",
    "jira_issue": "jira_issue",
    "sharepoint": "sharepoint_file",
    "sharepoint_file": "sharepoint_file",
    "api": "api_spec",
    "api_spec": "api_spec",
    "upload": "upload",
}


def resolve_run_source_types(db: Session, run: ResearchRun, product: Product) -> list[str]:
    """Resolve effective DB Document.source_type filter from run.scope_config or product bindings."""
    scope = run.scope_config if isinstance(run.scope_config, dict) else {}
    raw_sources = scope.get("sources")
    if isinstance(raw_sources, list) and len(raw_sources) > 0:
        mapped = sorted(
            {
                _SOURCE_TYPE_MAP[str(s).strip().lower()]
                for s in raw_sources
                if str(s).strip().lower() in _SOURCE_TYPE_MAP
            }
        )
        if mapped:
            return mapped

    from app.models import Connector, ProductSourceBinding

    rows = db.scalars(
        select(Connector.connector_type)
        .join(ProductSourceBinding, ProductSourceBinding.connector_id == Connector.id)
        .where(ProductSourceBinding.product_id == product.id)
    ).all()
    if rows:
        return sorted({_SOURCE_TYPE_MAP.get(r.lower(), r) for r in rows})
    return []


def build_stage_task_input(
    db: Session,
    *,
    agent_id: str,
    run: ResearchRun,
    product: Product,
    overrides: dict[str, Any] | None = None,
    investigation_mode: str = "single_pass",
) -> Any:
    """Build strictly typed TaskEnvelope.payload for a given agent role inside APILA runs."""
    pcode = product.code
    if agent_id == "discovery_agent":
        source_types = resolve_run_source_types(db, run, product)
        return DiscoveryInput(product_code=pcode, source_types=source_types)
    if agent_id == "finder_agent":
        query = "Kafka settlement idempotency sync" if pcode == "PAY-CORE" else f"{product.name} architecture integration"
        return FinderInput(product_code=pcode, query=query, limit=6)
    if agent_id == "scraper_agent":
        return ScraperInput(product_code=pcode)
    if agent_id == "version_intelligence_agent":
        return VersionIntelInput(product_code=pcode, build_graph=True)
    if agent_id == "researcher_agent":
        return ResearchPlanInput(
            product_code=pcode,
            rework_count=int(run.rework_count or 0),
            investigation_mode=investigation_mode,  # type: ignore[arg-type]
        )
    if agent_id == "requirements_agent":
        return TrackInput(product_code=pcode, query_specs=_default_track_specs(pcode, "requirements", product.name))
    if agent_id == "architecture_agent":
        return TrackInput(
            product_code=pcode,
            query_specs=_default_track_specs(pcode, "architecture", product.name),
            investigation_mode=investigation_mode,  # type: ignore[arg-type]
        )
    if agent_id == "jira_intelligence_agent":
        return TrackInput(
            product_code=pcode,
            query_specs=_default_track_specs(pcode, "jira", product.name),
            scan_jira_comments=True,
        )
    if agent_id == "conflict_detector_agent":
        return ConflictInput(product_code=pcode, conflict_probes=_default_track_specs(pcode, "conflicts", product.name))
    if agent_id == "gap_finder_agent":
        return GapInput(
            product_code=pcode,
            default_component="Signing HSM Adapter" if pcode == "PAY-CORE" else "Restricted Source",
            default_category="security",
        )
    if agent_id == "bridge_gap_agent":
        return BridgeGapInput(product_code=pcode, run_id=str(run.id))
    if agent_id == "rater_agent":
        return RaterInput(product_code=pcode, run_id=str(run.id))
    if agent_id == "reviewer_agent":
        return ReviewerInput(product_code=pcode, findings=_finding_snapshots(db, run))
    if agent_id == "fact_checker_agent":
        return FactCheckInput(product_code=pcode, findings=_finding_snapshots(db, run))
    if agent_id == "diagram_agent":
        return DiagramInput(product_code=pcode)
    if agent_id == "technical_writer_agent":
        return SectionDraftInput(product_code=pcode, sections_count=22)
    if agent_id == "editorial_agent":
        return EditorialInput(product_code=pcode)
    if agent_id == "publisher_agent":
        return PublishInput(product_code=pcode, target_tier="authoritative_space", approved=False)
    if agent_id == "auditor_agent":
        return AuditInput(product_code=pcode, run_id=str(run.id))
    return overrides or {}
