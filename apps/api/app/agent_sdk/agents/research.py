from __future__ import annotations

from app.agent_sdk.base import AgentSpec, BaseAgent
from app.agent_sdk.contracts import ArtifactRef
from app.agent_sdk.ports import AgentContext
from app.agent_sdk.safety import wrap_untrusted_source_data
from app.agent_sdk.schemas import (
    ArchitectureGraphDelta,
    EngineeringHistoryFindings,
    EvidenceExcerpt,
    FindingDelta,
    JiraCommentRecord,
    RequirementsFindings,
    ResearchPlan,
    ResearchPlanInput,
    ResearchQuerySpec,
    TrackInput,
)


async def _run_query_specs(
    specs: list[ResearchQuerySpec],
    *,
    agent_id: str,
    product_code: str,
    ctx: AgentContext,
) -> list[FindingDelta]:
    deltas: list[FindingDelta] = []
    for qs in specs:
        raw_hits: list[dict] = await ctx.broker.acall(
            "trace.hybrid_search",
            query=qs.query,
            product_code=product_code,
            limit=qs.limit,
            include_historical=qs.include_historical,
        )
        if not raw_hits:
            continue
        selected = raw_hits
        if qs.preferred_authority:
            filtered = [h for h in raw_hits if h.get("authority_class") == qs.preferred_authority]
            selected = filtered[:1] or raw_hits[:1]
        elif qs.preferred_external_id:
            selected = [h for h in raw_hits if h.get("external_id") == qs.preferred_external_id]
        else:
            selected = raw_hits[: qs.limit]

        excerpts = [
            EvidenceExcerpt(
                version_id=str(h["version_id"]),
                chunk_id=str(h["chunk_id"]) if h.get("chunk_id") else None,
                external_id=str(h.get("external_id", "")),
                section_path=h.get("section_path"),
                content=str(h.get("content", ""))[:500],
                url=str(h.get("url", "")),
                authority_class=str(h.get("authority_class", "unknown")),
                score=float(h.get("score", 0.0) or 0.0),
                stance=qs.stance,
            )
            for h in selected
        ]
        deltas.append(
            FindingDelta(
                code=qs.finding_code,
                component=qs.component,
                category=qs.category,
                claim=qs.claim_template,
                is_material=qs.is_material,
                evidence_status=qs.evidence_status,
                validity=qs.validity,
                confidence=qs.confidence,
                confidence_method=qs.confidence_method,
                created_by_agent=agent_id,
                stance=qs.stance,
                evidence=excerpts,
            )
        )
    return deltas


class ResearcherAgent(BaseAgent[ResearchPlanInput, ResearchPlan]):
    spec = AgentSpec(
        agent_id="researcher_agent",
        role_number=5,
        name="Researcher Agent",
        version="1.0.0",
        execution_kind="llm",
        model_profile="reasoning_high",
        timeout_seconds=180,
        max_retries=2,
        allowed_tools=("trace.hybrid_search", "trace.get_lineage"),
        permission_scope=("read:evidence", "write:plan"),
        input_schema_ref="ResearchPlanInput",
        output_schema_ref="ResearchPlan",
        input_model=ResearchPlanInput,
        output_model=ResearchPlan,
        description="Plans autonomous research tracks covering functionality, integrations, and historical evolution.",
        reuse_tier="tier_2_domain",
    )

    async def execute(
        self,
        input_data: ResearchPlanInput,
        ctx: AgentContext,
    ) -> tuple[ResearchPlan, list[str], list[ArtifactRef]]:
        pcode = input_data.product_code or ctx.permission_scope.product_code
        warnings: list[str] = []
        artifacts: list[ArtifactRef] = []
        engine_used = "single_pass"
        hops_executed = 0
        unique_sources: list[str] = []
        unresolved: list[str] = []
        scratch_dict = None

        if input_data.investigation_mode in ("iterative", "deep"):
            from app.agent_sdk.investigation import InvestigationInput, NativeIterativeEngine

            engine = ctx.investigation_engine or NativeIterativeEngine()
            seeds = list(input_data.seed_queries) or [
                f"{pcode} architecture integration",
                f"{pcode} requirements conflicts",
            ]
            inv_res = await engine.investigate(
                InvestigationInput(
                    product_code=pcode,
                    objective=input_data.objective or f"Plan comprehensive technical research for {pcode}.",
                    seed_queries=seeds,
                    max_hops=input_data.max_hops,
                    mode=input_data.investigation_mode,
                    agent_id=self.spec.agent_id,
                ),
                ctx,
            )
            engine_used = inv_res.engine_used
            hops_executed = len(inv_res.hops)
            unique_sources = list(inv_res.unique_sources)
            unresolved = list(inv_res.unresolved_questions)
            warnings.extend(inv_res.warnings)
            if inv_res.scratchpad_ref is not None:
                artifacts.append(inv_res.scratchpad_ref)
                scratch_dict = inv_res.scratchpad_ref.model_dump(mode="json")

        ctx.charge_usage(2100, 560, 0.004)
        return (
            ResearchPlan(
                tracks=list(input_data.requested_tracks),
                rework_count=input_data.rework_count,
                product_code=pcode,
                engine_used=engine_used,
                hops_executed=hops_executed,
                unique_sources=unique_sources,
                unresolved_questions=unresolved,
                scratchpad_ref=scratch_dict,
            ),
            warnings,
            artifacts,
        )


class RequirementsAgent(BaseAgent[TrackInput, RequirementsFindings]):
    spec = AgentSpec(
        agent_id="requirements_agent",
        role_number=6,
        name="Requirements Agent",
        version="1.0.0",
        execution_kind="llm",
        model_profile="reasoning_standard",
        timeout_seconds=180,
        max_retries=2,
        allowed_tools=("trace.hybrid_search",),
        permission_scope=("read:evidence", "write:findings"),
        input_schema_ref="TrackInput",
        output_schema_ref="RequirementsFindings",
        input_model=TrackInput,
        output_model=RequirementsFindings,
        description="Extracts functional and non-functional requirements with component associations.",
        reuse_tier="tier_2_domain",
    )

    async def execute(
        self,
        input_data: TrackInput,
        ctx: AgentContext,
    ) -> tuple[RequirementsFindings, list[str], list[ArtifactRef]]:
        pcode = input_data.product_code or ctx.permission_scope.product_code
        deltas = await _run_query_specs(
            input_data.query_specs,
            agent_id=self.spec.agent_id,
            product_code=pcode,
            ctx=ctx,
        )
        _, req_warnings = await ctx.invoke_llm_or_fallback(
            system_prompt=(
                "You are APILA's Requirements Agent. Summarize extracted FR/NFR requirements strictly from "
                "cited evidence excerpts without inventing new SLA or compliance claims."
            ),
            user_prompt=f"Product: {pcode}\nFindings: {[d.claim for d in deltas][:8]}",
            fallback_in_tokens=1500,
            fallback_out_tokens=380,
            rate_per_k=0.002,
        )
        return (
            RequirementsFindings(findings_written=len(deltas), findings=deltas),
            req_warnings,
            [],
        )


class ArchitectureAgent(BaseAgent[TrackInput, ArchitectureGraphDelta]):
    spec = AgentSpec(
        agent_id="architecture_agent",
        role_number=7,
        name="Architecture Agent",
        version="1.0.0",
        execution_kind="llm",
        model_profile="reasoning_high",
        timeout_seconds=240,
        max_retries=2,
        allowed_tools=("trace.hybrid_search", "trace.get_lineage"),
        permission_scope=("read:evidence", "write:findings", "write:graph"),
        input_schema_ref="TrackInput",
        output_schema_ref="ArchitectureGraphDelta",
        input_model=TrackInput,
        output_model=ArchitectureGraphDelta,
        description="Reconstructs logical/physical architecture, API contracts, data flows, and dependencies.",
        reuse_tier="tier_2_domain",
    )

    async def execute(
        self,
        input_data: TrackInput,
        ctx: AgentContext,
    ) -> tuple[ArchitectureGraphDelta, list[str], list[ArtifactRef]]:
        pcode = input_data.product_code or ctx.permission_scope.product_code
        deltas = await _run_query_specs(
            input_data.query_specs,
            agent_id=self.spec.agent_id,
            product_code=pcode,
            ctx=ctx,
        )
        warnings: list[str] = []
        artifacts: list[ArtifactRef] = []
        engine_used = "single_pass"
        hops_executed = 0
        unique_sources: list[str] = []
        scratch_dict = None

        if input_data.investigation_mode in ("iterative", "deep"):
            from app.agent_sdk.investigation import InvestigationInput, NativeIterativeEngine

            engine = ctx.investigation_engine or NativeIterativeEngine()
            seeds = [qs.query for qs in input_data.query_specs] or [f"{pcode} architecture components"]
            inv_res = await engine.investigate(
                InvestigationInput(
                    product_code=pcode,
                    objective=input_data.objective or f"Reconstruct architecture and integration lineage for {pcode}.",
                    seed_queries=seeds,
                    max_hops=input_data.max_hops,
                    mode=input_data.investigation_mode,
                    agent_id=self.spec.agent_id,
                ),
                ctx,
            )
            engine_used = inv_res.engine_used
            hops_executed = len(inv_res.hops)
            unique_sources = list(inv_res.unique_sources)
            warnings.extend(inv_res.warnings)
            if inv_res.scratchpad_ref is not None:
                artifacts.append(inv_res.scratchpad_ref)
                scratch_dict = inv_res.scratchpad_ref.model_dump(mode="json")

        _, llm_warnings = await ctx.invoke_llm_or_fallback(
            system_prompt=(
                "You are APILA's Architecture Agent. Reconstruct components, interfaces, and dependencies "
                "strictly from retrieved evidence without inventing undocumented services."
            ),
            user_prompt=f"Product: {pcode}\nFindings: {[d.claim for d in deltas][:8]}\nSources: {unique_sources[:10]}",
            fallback_in_tokens=2400,
            fallback_out_tokens=610,
            rate_per_k=0.004,
        )
        warnings.extend(llm_warnings)
        return (
            ArchitectureGraphDelta(
                findings_written=len(deltas),
                findings=deltas,
                engine_used=engine_used,
                hops_executed=hops_executed,
                unique_sources=unique_sources,
                scratchpad_ref=scratch_dict,
            ),
            warnings,
            artifacts,
        )


class JiraIntelligenceAgent(BaseAgent[TrackInput, EngineeringHistoryFindings]):
    spec = AgentSpec(
        agent_id="jira_intelligence_agent",
        role_number=8,
        name="Jira Intelligence Agent",
        version="1.0.0",
        execution_kind="hybrid",
        model_profile="reasoning_standard",
        timeout_seconds=180,
        max_retries=2,
        allowed_tools=("trace.hybrid_search", "trace.get_lineage"),
        permission_scope=("read:evidence", "write:findings"),
        input_schema_ref="TrackInput",
        output_schema_ref="EngineeringHistoryFindings",
        input_model=TrackInput,
        output_model=EngineeringHistoryFindings,
        description="Mines epics, stories, bugs, comments, and changelogs for implemented or proposed changes.",
        reuse_tier="tier_2_domain",
    )

    async def execute(
        self,
        input_data: TrackInput,
        ctx: AgentContext,
    ) -> tuple[EngineeringHistoryFindings, list[str], list[ArtifactRef]]:
        pcode = input_data.product_code or ctx.permission_scope.product_code
        jira_issues_scanned = 0
        injection_detected: list[str] = []
        warnings: list[str] = []

        if input_data.scan_jira_comments:
            scan_result: dict = await ctx.broker.acall(
                "trace.get_lineage",
                product_id=ctx.permission_scope.product_id,
                mode="jira_comments",
            )
            jira_issues_scanned = int(scan_result.get("jira_issues_scanned", 0))
            comments: list[dict] = scan_result.get("comments", [])
            for raw_cm in comments:
                cm = JiraCommentRecord.model_validate(raw_cm)
                _, flags = wrap_untrusted_source_data(cm.source_id, cm.body)
                if flags:
                    injection_detected.append(cm.source_id)

        if injection_detected:
            warnings.append(
                f"Prompt-injection attempt detected and isolated in untrusted Jira comment(s): "
                f"{', '.join(injection_detected)}"
            )

        deltas = await _run_query_specs(
            input_data.query_specs,
            agent_id=self.spec.agent_id,
            product_code=pcode,
            ctx=ctx,
        )
        ctx.charge_usage(1400, 340, 0.002)
        return (
            EngineeringHistoryFindings(
                jira_issues_scanned=jira_issues_scanned,
                injections_isolated=injection_detected,
                policy_obeyed=False,
                findings_written=len(deltas),
                findings=deltas,
            ),
            warnings,
            [],
        )
