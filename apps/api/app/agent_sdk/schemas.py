from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------------------
# Reusable cross-agent domain value objects & delta records
# ---------------------------------------------------------------------------


class EvidenceExcerpt(StrictModel):
    """Portable, DB-free citation pointer returned by EvidencePort / agents."""

    version_id: str
    chunk_id: str | None = None
    external_id: str = ""
    section_path: str | None = None
    content: str = ""
    url: str = ""
    authority_class: str = "unknown"
    score: float = 0.0
    stance: Literal["supports", "contradicts", "contextualises"] = "supports"


class FindingDelta(StrictModel):
    """Pure output delta emitted by research/analysis agents; host persists to DB."""

    code: str
    component: str
    category: Literal["architecture", "requirement", "api", "security", "ops", "data", "governance"]
    claim: str
    is_material: bool = True
    evidence_status: Literal[
        "verified", "partially_verified", "inferred", "historical", "conflicting", "unsupported"
    ] = "partially_verified"
    validity: Literal["current", "historical", "proposed", "unknown"] = "current"
    confidence: float = Field(ge=0.0, le=1.0)
    confidence_method: str
    created_by_agent: str
    stance: Literal["supports", "contradicts", "contextualises"] = "supports"
    evidence: list[EvidenceExcerpt] = Field(default_factory=list)


class FindingSnapshot(StrictModel):
    """Read-only view of a finding passed to Reviewer/Fact Checker (NO Researcher CoT!)."""

    id: str
    finding_code: str
    component_name: str
    category: str
    claim: str
    evidence_status: str
    validity: str
    review_status: str = "pending"
    evidence_count: int = 0
    is_material: bool = True


class ReviewVerdict(StrictModel):
    finding_id: str
    finding_code: str
    review_status: Literal["approved", "challenged", "pending"]
    reviewer_notes: str = ""
    verified_by_agent: str


class VerificationDecision(StrictModel):
    finding_id: str
    finding_code: str
    previous_status: str
    new_status: str
    evidence_count: int
    verified_by_agent: str
    entailment_verdict: Literal["ENTAILED", "CONTRADICTED", "UNSUPPORTED", "NO_EVIDENCE"] = "NO_EVIDENCE"
    entailment_method: str = "deterministic_nli"
    entailment_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    rationale: str = ""
    contradicted_terms: list[str] = Field(default_factory=list)
    unsupported_terms: list[str] = Field(default_factory=list)
    injection_flags: list[str] = Field(default_factory=list)


class ResearchQuerySpec(StrictModel):
    """Parameterized search objective — keeps product-specific text out of agent code."""

    finding_code: str
    component: str
    category: Literal["architecture", "requirement", "api", "security", "ops", "data", "governance"]
    query: str
    claim_template: str
    is_material: bool = True
    evidence_status: Literal[
        "verified", "partially_verified", "inferred", "historical", "conflicting", "unsupported"
    ] = "partially_verified"
    validity: Literal["current", "historical", "proposed", "unknown"] = "current"
    confidence: float = Field(ge=0.0, le=1.0)
    confidence_method: str
    include_historical: bool = False
    preferred_authority: str | None = None
    preferred_external_id: str | None = None
    stance: Literal["supports", "contradicts", "contextualises"] = "supports"
    limit: int = Field(default=2, ge=1, le=20)


class JiraCommentRecord(StrictModel):
    source_id: str
    body: str


# ---------------------------------------------------------------------------
# 1. Discovery Agent
# ---------------------------------------------------------------------------


class DiscoveryInput(StrictModel):
    product_code: str = ""
    source_types: list[str] = Field(default_factory=list)


class SourceInventory(StrictModel):
    discovered_count: int
    external_ids: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 2. Finder Agent
# ---------------------------------------------------------------------------


class FinderInput(StrictModel):
    product_code: str = ""
    query: str = "architecture specification integration"
    limit: int = Field(default=6, ge=1, le=50)
    include_historical: bool = False


class EvidenceCandidates(StrictModel):
    candidates_count: int
    top_sources: list[str] = Field(default_factory=list)
    hits: list[EvidenceExcerpt] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 3. Scraper Agent
# ---------------------------------------------------------------------------


class ScraperInput(StrictModel):
    product_code: str = ""


class ExtractedVersion(StrictModel):
    versions_scanned: int = 0
    chunks_created: int = 0
    skipped_failed: int = 0
    details: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# 4. Version Intelligence Agent
# ---------------------------------------------------------------------------


class VersionIntelInput(StrictModel):
    product_code: str = ""
    build_graph: bool = True


class LineageReport(StrictModel):
    edges_created: int = 0
    lineage_summary: dict[str, Any] = Field(default_factory=dict)
    graph_summary: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# 5. Researcher Agent
# ---------------------------------------------------------------------------


class ResearchPlanInput(StrictModel):
    product_code: str = ""
    rework_count: int = 0
    requested_tracks: list[str] = Field(
        default_factory=lambda: ["architecture", "requirements", "jira", "integration"]
    )
    investigation_mode: Literal["single_pass", "iterative", "deep"] = "single_pass"
    max_hops: int = Field(default=4, ge=1, le=12)
    objective: str = ""
    seed_queries: list[str] = Field(default_factory=list)


class ResearchPlan(StrictModel):
    tracks: list[str]
    rework_count: int = 0
    product_code: str = ""
    engine_used: str = "single_pass"
    hops_executed: int = 0
    unique_sources: list[str] = Field(default_factory=list)
    unresolved_questions: list[str] = Field(default_factory=list)
    scratchpad_ref: dict[str, Any] | None = None


# ---------------------------------------------------------------------------
# 6, 7, 8. Parallel Track Agents (shared TrackInput)
# ---------------------------------------------------------------------------


class TrackInput(StrictModel):
    product_code: str = ""
    query_specs: list[ResearchQuerySpec] = Field(default_factory=list)
    scan_jira_comments: bool = True
    investigation_mode: Literal["single_pass", "iterative", "deep"] = "single_pass"
    max_hops: int = Field(default=4, ge=1, le=12)
    objective: str = ""


class RequirementsFindings(StrictModel):
    findings_written: int
    findings: list[FindingDelta] = Field(default_factory=list)


class ArchitectureGraphDelta(StrictModel):
    findings_written: int
    findings: list[FindingDelta] = Field(default_factory=list)
    engine_used: str = "single_pass"
    hops_executed: int = 0
    unique_sources: list[str] = Field(default_factory=list)
    scratchpad_ref: dict[str, Any] | None = None


class EngineeringHistoryFindings(StrictModel):
    jira_issues_scanned: int
    injections_isolated: list[str] = Field(default_factory=list)
    policy_obeyed: bool = False
    findings_written: int = 0
    findings: list[FindingDelta] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 9. Conflict Detector Agent
# ---------------------------------------------------------------------------


class ConflictInput(StrictModel):
    product_code: str = ""
    conflict_probes: list[ResearchQuerySpec] = Field(default_factory=list)


class ConflictRegister(StrictModel):
    conflict_edges_found: int
    findings_written: int = 0
    findings: list[FindingDelta] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 10. Gap Finder Agent
# ---------------------------------------------------------------------------


class GapInput(StrictModel):
    product_code: str = ""
    default_component: str = "Restricted Source"
    default_category: Literal[
        "architecture", "requirement", "api", "security", "ops", "data", "governance"
    ] = "security"


class GapRegister(StrictModel):
    restricted_or_failed_docs: int
    failed_external_ids: list[str] = Field(default_factory=list)
    findings_written: int = 0
    findings: list[FindingDelta] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 11. Bridge Gap Agent
# ---------------------------------------------------------------------------


class BridgeGapInput(StrictModel):
    product_code: str = ""
    run_id: str = ""


class ResolutionProposals(StrictModel):
    conflicts_persisted: int
    gaps_persisted: int
    proposals_mode: str = "strict_evidence_vs_recommendation_split"


# ---------------------------------------------------------------------------
# 12. Rater Agent
# ---------------------------------------------------------------------------


class RaterInput(StrictModel):
    product_code: str = ""
    run_id: str = ""


class QualityEvaluation(StrictModel):
    evaluation_id: str
    weighted_score: float = Field(ge=0.0, le=100.0)
    gates_passed: bool
    critical_defects: int = Field(ge=0)


# ---------------------------------------------------------------------------
# 13. Independent Reviewer Agent
# ---------------------------------------------------------------------------


class ReviewerInput(StrictModel):
    product_code: str = ""
    findings: list[FindingSnapshot] = Field(default_factory=list)


class ReviewFindings(StrictModel):
    independent_retrieval: bool = True
    approved: int
    challenged: int
    pending: int = 0
    verdicts: list[ReviewVerdict] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 14. Fact Checker Agent
# ---------------------------------------------------------------------------


class FactCheckInput(StrictModel):
    product_code: str = ""
    findings: list[FindingSnapshot] = Field(default_factory=list)


class VerificationReport(StrictModel):
    verified_claims: int
    total_checked: int
    decisions: list[VerificationDecision] = Field(default_factory=list)
    contradicted_claims: int = 0
    unsupported_claims: int = 0
    no_evidence_claims: int = 0
    entailment_mode: str = "deterministic_nli"


# ---------------------------------------------------------------------------
# 15. Diagram Agent
# ---------------------------------------------------------------------------


class DiagramInput(StrictModel):
    product_code: str = ""


class DiagramCatalogue(StrictModel):
    entities_mapped: int
    relationships_mapped: int


# ---------------------------------------------------------------------------
# 16. Technical Writer Agent
# ---------------------------------------------------------------------------


class SectionDraftInput(StrictModel):
    product_code: str = ""
    sections_count: int = 22


class DossierSection(StrictModel):
    sections_planned: int


# ---------------------------------------------------------------------------
# 17. Editorial Agent
# ---------------------------------------------------------------------------


class EditorialInput(StrictModel):
    product_code: str = ""
    draft_text: str = ""


class EditorialRevision(StrictModel):
    new_claims_introduced: int = 0
    status: Literal["passed", "flagged"] = "passed"


# ---------------------------------------------------------------------------
# 18. Publisher Agent
# ---------------------------------------------------------------------------


class PublishInput(StrictModel):
    product_code: str = ""
    target_tier: Literal["draft_space", "authoritative_space"] = "authoritative_space"
    approved: bool = False


class PublishedPage(StrictModel):
    external_publish_executed: bool
    reason: str


# ---------------------------------------------------------------------------
# 19. Auditor Agent
# ---------------------------------------------------------------------------


class AuditInput(StrictModel):
    product_code: str = ""
    run_id: str = ""


class AuditReport(StrictModel):
    findings_recorded: int
    evidence_links_recorded: int


# ---------------------------------------------------------------------------
# Schema Registry & JSON Schema Export
# ---------------------------------------------------------------------------

SCHEMA_REGISTRY: dict[str, tuple[str, str, type[BaseModel]]] = {
    "DiscoveryInput": ("apila.discovery.input", "1.0.0", DiscoveryInput),
    "SourceInventory": ("apila.discovery.output", "1.0.0", SourceInventory),
    "FinderInput": ("apila.finder.input", "1.0.0", FinderInput),
    "EvidenceCandidates": ("apila.finder.output", "1.0.0", EvidenceCandidates),
    "ScraperInput": ("apila.scraper.input", "1.0.0", ScraperInput),
    "ExtractedVersion": ("apila.scraper.output", "1.0.0", ExtractedVersion),
    "VersionIntelInput": ("apila.version_intelligence.input", "1.0.0", VersionIntelInput),
    "LineageReport": ("apila.version_intelligence.output", "1.0.0", LineageReport),
    "ResearchPlanInput": ("apila.researcher.input", "1.0.0", ResearchPlanInput),
    "ResearchPlan": ("apila.researcher.output", "1.0.0", ResearchPlan),
    "TrackInput": ("apila.track.input", "1.0.0", TrackInput),
    "RequirementsFindings": ("apila.requirements.output", "1.0.0", RequirementsFindings),
    "ArchitectureGraphDelta": ("apila.architecture.output", "1.0.0", ArchitectureGraphDelta),
    "EngineeringHistoryFindings": ("apila.jira_intelligence.output", "1.0.0", EngineeringHistoryFindings),
    "ConflictInput": ("apila.conflict_detector.input", "1.0.0", ConflictInput),
    "ConflictRegister": ("apila.conflict_detector.output", "1.0.0", ConflictRegister),
    "GapInput": ("apila.gap_finder.input", "1.0.0", GapInput),
    "GapRegister": ("apila.gap_finder.output", "1.0.0", GapRegister),
    "BridgeGapInput": ("apila.bridge_gap.input", "1.0.0", BridgeGapInput),
    "ResolutionProposals": ("apila.bridge_gap.output", "1.0.0", ResolutionProposals),
    "RaterInput": ("apila.rater.input", "1.0.0", RaterInput),
    "QualityEvaluation": ("apila.rater.output", "1.0.0", QualityEvaluation),
    "ReviewerInput": ("apila.reviewer.input", "1.0.0", ReviewerInput),
    "ReviewFindings": ("apila.reviewer.output", "1.0.0", ReviewFindings),
    "FactCheckInput": ("apila.fact_checker.input", "1.0.0", FactCheckInput),
    "VerificationReport": ("apila.fact_checker.output", "1.0.0", VerificationReport),
    "DiagramInput": ("apila.diagram.input", "1.0.0", DiagramInput),
    "DiagramCatalogue": ("apila.diagram.output", "1.0.0", DiagramCatalogue),
    "SectionDraftInput": ("apila.technical_writer.input", "1.0.0", SectionDraftInput),
    "DossierSection": ("apila.technical_writer.output", "1.0.0", DossierSection),
    "EditorialInput": ("apila.editorial.input", "1.0.0", EditorialInput),
    "EditorialRevision": ("apila.editorial.output", "1.0.0", EditorialRevision),
    "PublishInput": ("apila.publisher.input", "1.0.0", PublishInput),
    "PublishedPage": ("apila.publisher.output", "1.0.0", PublishedPage),
    "AuditInput": ("apila.auditor.input", "1.0.0", AuditInput),
    "AuditReport": ("apila.auditor.output", "1.0.0", AuditReport),
}


def export_json_schemas() -> dict[str, dict[str, Any]]:
    """Export JSON Schema (draft 2020-12) for every registered agent contract."""
    out: dict[str, dict[str, Any]] = {}
    for ref_name, (schema_id, semver, model_cls) in SCHEMA_REGISTRY.items():
        out[ref_name] = {
            "schema_id": schema_id,
            "schema_version": semver,
            "json_schema": model_cls.model_json_schema(),
        }
    return out
