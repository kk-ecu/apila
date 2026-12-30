from __future__ import annotations

from app.agent_sdk.base import AgentSpec, BaseAgent
from app.agent_sdk.contracts import ArtifactRef
from app.agent_sdk.ports import AgentContext
from app.agent_sdk.schemas import (
    DiscoveryInput,
    EvidenceCandidates,
    EvidenceExcerpt,
    ExtractedVersion,
    FinderInput,
    LineageReport,
    ScraperInput,
    SourceInventory,
    VersionIntelInput,
)


def _to_excerpts(raw_hits: list[dict], stance: str = "supports") -> list[EvidenceExcerpt]:
    out: list[EvidenceExcerpt] = []
    for h in raw_hits:
        out.append(
            EvidenceExcerpt(
                version_id=str(h["version_id"]),
                chunk_id=str(h["chunk_id"]) if h.get("chunk_id") else None,
                external_id=str(h.get("external_id", "")),
                section_path=h.get("section_path"),
                content=str(h.get("content", ""))[:500],
                url=str(h.get("url", "")),
                authority_class=str(h.get("authority_class", "unknown")),
                score=float(h.get("score", 0.0) or 0.0),
                stance=stance,  # type: ignore[arg-type]
            )
        )
    return out


class DiscoveryAgent(BaseAgent[DiscoveryInput, SourceInventory]):
    spec = AgentSpec(
        agent_id="discovery_agent",
        role_number=1,
        name="Discovery Agent",
        version="1.0.0",
        execution_kind="deterministic",
        model_profile=None,
        timeout_seconds=120,
        max_retries=3,
        allowed_tools=("connectors.list_sources",),
        permission_scope=("read:sources", "write:documents"),
        input_schema_ref="DiscoveryInput",
        output_schema_ref="SourceInventory",
        input_model=DiscoveryInput,
        output_model=SourceInventory,
        description="Discovers candidate pages, issues, files, and historical revisions across approved repositories.",
        reuse_tier="tier_3_host_bound",
    )

    async def execute(
        self,
        input_data: DiscoveryInput,
        ctx: AgentContext,
    ) -> tuple[SourceInventory, list[str], list[ArtifactRef]]:
        external_ids: list[str] = await ctx.broker.acall(
            "connectors.list_sources",
            product_id=ctx.permission_scope.product_id,
            source_types=input_data.source_types,
        )
        return (
            SourceInventory(discovered_count=len(external_ids), external_ids=external_ids),
            [],
            [],
        )


class FinderAgent(BaseAgent[FinderInput, EvidenceCandidates]):
    spec = AgentSpec(
        agent_id="finder_agent",
        role_number=2,
        name="Finder Agent",
        version="1.0.0",
        execution_kind="hybrid",
        model_profile="extraction_fast",
        timeout_seconds=90,
        max_retries=2,
        allowed_tools=("trace.hybrid_search",),
        permission_scope=("read:evidence",),
        input_schema_ref="FinderInput",
        output_schema_ref="EvidenceCandidates",
        input_model=FinderInput,
        output_model=EvidenceCandidates,
        description="Executes ACL-aware hybrid search to locate candidate passages, decisions, and entities.",
        reuse_tier="tier_2_domain",
    )

    async def execute(
        self,
        input_data: FinderInput,
        ctx: AgentContext,
    ) -> tuple[EvidenceCandidates, list[str], list[ArtifactRef]]:
        raw_hits: list[dict] = await ctx.broker.acall(
            "trace.hybrid_search",
            query=input_data.query,
            product_code=input_data.product_code or ctx.permission_scope.product_code,
            limit=input_data.limit,
            include_historical=input_data.include_historical,
        )
        excerpts = _to_excerpts(raw_hits)
        ctx.charge_usage(850, 220, 0.0005)
        return (
            EvidenceCandidates(
                candidates_count=len(excerpts),
                top_sources=[h.external_id for h in excerpts[:4]],
                hits=excerpts,
            ),
            [],
            [],
        )


class ScraperAgent(BaseAgent[ScraperInput, ExtractedVersion]):
    spec = AgentSpec(
        agent_id="scraper_agent",
        role_number=3,
        name="Scraper Agent",
        version="1.0.0",
        execution_kind="deterministic",
        model_profile=None,
        timeout_seconds=180,
        max_retries=3,
        allowed_tools=("connectors.fetch_item", "storage.put"),
        permission_scope=("read:sources", "write:versions", "write:chunks"),
        input_schema_ref="ScraperInput",
        output_schema_ref="ExtractedVersion",
        input_model=ScraperInput,
        output_model=ExtractedVersion,
        description="Normalises pages, PDFs, DOCX, and attachments into hashed immutable version records.",
        reuse_tier="tier_2_domain",
    )

    async def execute(
        self,
        input_data: ScraperInput,
        ctx: AgentContext,
    ) -> tuple[ExtractedVersion, list[str], list[ArtifactRef]]:
        idx: dict = await ctx.broker.acall(
            "connectors.fetch_item",
            product_code=input_data.product_code or ctx.permission_scope.product_code,
        )
        warnings: list[str] = []
        skipped = int(idx.get("skipped_failed", 0))
        if skipped > 0:
            warnings.append(f"Isolated {skipped} failed/ACL-denied document version(s).")
        return (
            ExtractedVersion(
                versions_scanned=int(idx.get("versions_scanned", 0)),
                chunks_created=int(idx.get("chunks_created", 0)),
                skipped_failed=skipped,
                details=idx,
            ),
            warnings,
            [],
        )


class VersionIntelligenceAgent(BaseAgent[VersionIntelInput, LineageReport]):
    spec = AgentSpec(
        agent_id="version_intelligence_agent",
        role_number=4,
        name="Version Intelligence Agent",
        version="1.0.0",
        execution_kind="hybrid",
        model_profile="reasoning_standard",
        timeout_seconds=180,
        max_retries=2,
        allowed_tools=("trace.get_lineage", "trace.diff_versions"),
        permission_scope=("read:versions", "write:lineage"),
        input_schema_ref="VersionIntelInput",
        output_schema_ref="LineageReport",
        input_model=VersionIntelInput,
        output_model=LineageReport,
        description="Builds revision/duplicate/supersession lineage and assesses authority without discarding history.",
        reuse_tier="tier_1_core",
    )

    async def execute(
        self,
        input_data: VersionIntelInput,
        ctx: AgentContext,
    ) -> tuple[LineageReport, list[str], list[ArtifactRef]]:
        pcode = input_data.product_code or ctx.permission_scope.product_code
        lin: dict = await ctx.broker.acall("trace.get_lineage", product_code=pcode)
        grp: dict = {}
        if input_data.build_graph:
            grp = await ctx.broker.acall("trace.diff_versions", product_code=pcode, build_graph=True)
        ctx.charge_usage(1600, 420, 0.0015)
        return (
            LineageReport(
                edges_created=int(lin.get("edges_created", lin.get("lineage_edges", 0)) or 0),
                lineage_summary=lin,
                graph_summary=grp,
            ),
            [],
            [],
        )
