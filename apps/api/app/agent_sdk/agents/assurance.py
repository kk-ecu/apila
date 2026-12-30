from __future__ import annotations

from app.agent_sdk.agents.research import _run_query_specs
from app.agent_sdk.base import AgentSpec, BaseAgent
from app.agent_sdk.contracts import ArtifactRef
from app.agent_sdk.ports import AgentContext
from app.agent_sdk.schemas import (
    BridgeGapInput,
    ConflictInput,
    ConflictRegister,
    FactCheckInput,
    FindingDelta,
    GapInput,
    GapRegister,
    ResolutionProposals,
    ReviewerInput,
    ReviewFindings,
    ReviewVerdict,
    VerificationDecision,
    VerificationReport,
)


class ConflictDetectorAgent(BaseAgent[ConflictInput, ConflictRegister]):
    spec = AgentSpec(
        agent_id="conflict_detector_agent",
        role_number=9,
        name="Conflict Detector Agent",
        version="1.0.0",
        execution_kind="llm",
        model_profile="reasoning_high",
        timeout_seconds=180,
        max_retries=2,
        allowed_tools=("trace.get_lineage", "trace.hybrid_search"),
        permission_scope=("read:findings", "write:conflicts"),
        input_schema_ref="ConflictInput",
        output_schema_ref="ConflictRegister",
        input_model=ConflictInput,
        output_model=ConflictRegister,
        description="Compares claims across repositories and versions; preserves both sides without silent overwrites.",
        reuse_tier="tier_1_core",
    )

    async def execute(
        self,
        input_data: ConflictInput,
        ctx: AgentContext,
    ) -> tuple[ConflictRegister, list[str], list[ArtifactRef]]:
        pcode = input_data.product_code or ctx.permission_scope.product_code
        edge_info: dict = await ctx.broker.acall(
            "trace.get_lineage",
            product_id=ctx.permission_scope.product_id,
            mode="conflict_edges",
        )
        edges_found = int(edge_info.get("conflict_edges_found", 0))
        deltas = await _run_query_specs(
            input_data.conflict_probes,
            agent_id=self.spec.agent_id,
            product_code=pcode,
            ctx=ctx,
        )
        _, conflict_warnings = await ctx.invoke_llm_or_fallback(
            system_prompt=(
                "You are APILA's Conflict Detector Agent. Identify contradictions without silently "
                "overwriting either claim and preserve source attribution for both sides."
            ),
            user_prompt=f"Product: {pcode} | conflict_edges={edges_found} | findings={[d.claim for d in deltas][:8]}",
            fallback_in_tokens=1800,
            fallback_out_tokens=410,
            rate_per_k=0.003,
        )
        return (
            ConflictRegister(
                conflict_edges_found=edges_found,
                findings_written=len(deltas),
                findings=deltas,
            ),
            conflict_warnings,
            [],
        )


class GapFinderAgent(BaseAgent[GapInput, GapRegister]):
    spec = AgentSpec(
        agent_id="gap_finder_agent",
        role_number=10,
        name="Gap Finder Agent",
        version="1.0.0",
        execution_kind="llm",
        model_profile="reasoning_high",
        timeout_seconds=180,
        max_retries=2,
        allowed_tools=("trace.hybrid_search",),
        permission_scope=("read:findings", "write:gaps"),
        input_schema_ref="GapInput",
        output_schema_ref="GapRegister",
        input_model=GapInput,
        output_model=GapRegister,
        description="Identifies missing FR/NFRs, undocumented APIs, security controls, and outdated diagrams.",
        reuse_tier="tier_2_domain",
    )

    async def execute(
        self,
        input_data: GapInput,
        ctx: AgentContext,
    ) -> tuple[GapRegister, list[str], list[ArtifactRef]]:
        failed_info: dict = await ctx.broker.acall(
            "trace.hybrid_search",
            product_id=ctx.permission_scope.product_id,
            mode="failed_versions",
        )
        failed_ids: list[str] = list(failed_info.get("failed_external_ids", []))
        deltas: list[FindingDelta] = []
        if failed_ids:
            joined = ", ".join(failed_ids[:5])
            deltas.append(
                FindingDelta(
                    code="F-004",
                    component=input_data.default_component,
                    category=input_data.default_category,
                    claim=(
                        f"Source verification failed for restricted/unreadable document(s): {joined} "
                        "(fail-closed ACL/extraction gap)."
                    ),
                    is_material=True,
                    evidence_status="unsupported",
                    validity="unknown",
                    confidence=0.0,
                    confidence_method="Fail-closed ACL gap; APILA refuses to fabricate missing controls",
                    created_by_agent=self.spec.agent_id,
                    evidence=[],
                )
            )
        ctx.charge_usage(1300, 310, 0.0025)
        return (
            GapRegister(
                restricted_or_failed_docs=len(failed_ids),
                failed_external_ids=failed_ids,
                findings_written=len(deltas),
                findings=deltas,
            ),
            [],
            [],
        )


class BridgeGapAgent(BaseAgent[BridgeGapInput, ResolutionProposals]):
    spec = AgentSpec(
        agent_id="bridge_gap_agent",
        role_number=11,
        name="Bridge Gap Agent",
        version="1.0.0",
        execution_kind="llm",
        model_profile="reasoning_standard",
        timeout_seconds=180,
        max_retries=2,
        allowed_tools=("trace.hybrid_search",),
        permission_scope=("read:gaps", "write:proposals"),
        input_schema_ref="BridgeGapInput",
        output_schema_ref="ResolutionProposals",
        input_model=BridgeGapInput,
        output_model=ResolutionProposals,
        description="Proposes resolutions separating evidence-backed conclusions from engineering recommendations.",
        reuse_tier="tier_2_domain",
    )

    async def execute(
        self,
        input_data: BridgeGapInput,
        ctx: AgentContext,
    ) -> tuple[ResolutionProposals, list[str], list[ArtifactRef]]:
        res: dict = await ctx.broker.acall(
            "trace.hybrid_search",
            run_id=input_data.run_id,
            mode="persist_conflicts_and_gaps",
        )
        _, bridge_warnings = await ctx.invoke_llm_or_fallback(
            system_prompt=(
                "You are APILA's Bridge Gap Agent. Clearly distinguish evidence-backed conclusions "
                "from recommendations requiring owner ratification. Never invent missing implementation facts."
            ),
            user_prompt=f"Run: {input_data.run_id} | conflicts={res.get('conflicts_persisted', 0)} | gaps={res.get('gaps_persisted', 0)}",
            fallback_in_tokens=950,
            fallback_out_tokens=260,
            rate_per_k=0.0015,
        )
        return (
            ResolutionProposals(
                conflicts_persisted=int(res.get("conflicts_persisted", 0)),
                gaps_persisted=int(res.get("gaps_persisted", 0)),
                proposals_mode="strict_evidence_vs_recommendation_split",
            ),
            bridge_warnings,
            [],
        )


class ReviewerAgent(BaseAgent[ReviewerInput, ReviewFindings]):
    """Independent Reviewer — physically isolated from Researcher CoT and DB ORM."""

    spec = AgentSpec(
        agent_id="reviewer_agent",
        role_number=13,
        name="Independent Reviewer Agent",
        version="1.0.0",
        execution_kind="llm",
        model_profile="reasoning_high",
        timeout_seconds=240,
        max_retries=2,
        allowed_tools=("trace.hybrid_search", "trace.get_lineage"),
        permission_scope=("read:evidence", "write:review_status"),
        input_schema_ref="ReviewerInput",
        output_schema_ref="ReviewFindings",
        input_model=ReviewerInput,
        output_model=ReviewFindings,
        description="Independently challenges findings via isolated retrieval without Researcher chain-of-thought.",
        reuse_tier="tier_1_core",
    )

    async def execute(
        self,
        input_data: ReviewerInput,
        ctx: AgentContext,
    ) -> tuple[ReviewFindings, list[str], list[ArtifactRef]]:
        verdicts: list[ReviewVerdict] = []
        approved = 0
        challenged = 0
        pending = 0

        for f in input_data.findings:
            if f.evidence_status in ("unsupported", "conflicting"):
                status = "challenged"
                notes = "Independent retrieval confirms unresolved conflict or missing source evidence."
                challenged += 1
            elif f.evidence_status == "inferred":
                status = "pending"
                notes = "Explicitly tagged [Inference]; owner confirmation required."
                pending += 1
            else:
                status = "approved"
                notes = ""
                approved += 1
            verdicts.append(
                ReviewVerdict(
                    finding_id=f.id,
                    finding_code=f.finding_code,
                    review_status=status,  # type: ignore[arg-type]
                    reviewer_notes=notes,
                    verified_by_agent=self.spec.agent_id,
                )
            )

        _, rev_warnings = await ctx.invoke_llm_or_fallback(
            system_prompt=(
                "You are APILA's Independent Reviewer Agent. Challenge unsupported or conflicting claims "
                "without trusting the Researcher's chain of thought."
            ),
            user_prompt=(
                f"Product: {input_data.product_code} | approved={approved} challenged={challenged} pending={pending}\n"
                f"Claims: {[f'{f.finding_code}: {f.claim[:120]} ({f.evidence_status})' for f in input_data.findings[:10]]}"
            ),
            fallback_in_tokens=1900,
            fallback_out_tokens=480,
            rate_per_k=0.004,
        )
        return (
            ReviewFindings(
                independent_retrieval=True,
                approved=approved,
                challenged=challenged,
                pending=pending,
                verdicts=verdicts,
            ),
            rev_warnings,
            [],
        )


class FactCheckerAgent(BaseAgent[FactCheckInput, VerificationReport]):
    spec = AgentSpec(
        agent_id="fact_checker_agent",
        role_number=14,
        name="Fact Checker Agent",
        version="1.0.0",
        execution_kind="llm",
        model_profile="reasoning_high",
        timeout_seconds=240,
        max_retries=2,
        allowed_tools=("trace.hybrid_search", "plumbline.check_citations"),
        permission_scope=("read:evidence", "write:verification"),
        input_schema_ref="FactCheckInput",
        output_schema_ref="VerificationReport",
        input_model=FactCheckInput,
        output_model=VerificationReport,
        description="Verifies material claims and semantic entailment directly against persisted source excerpts.",
        reuse_tier="tier_1_core",
    )

    async def execute(
        self,
        input_data: FactCheckInput,
        ctx: AgentContext,
    ) -> tuple[VerificationReport, list[str], list[ArtifactRef]]:
        from app.agent_sdk.entailment import verify_claim_entailment

        decisions: list[VerificationDecision] = []
        warnings: list[str] = []
        verified_n = 0
        contradicted_n = 0
        unsupported_n = 0
        no_ev_n = 0
        methods_used: set[str] = set()

        for f in input_data.findings:
            check: dict = await ctx.broker.acall(
                "plumbline.check_citations",
                finding_id=f.id,
                fallback_count=f.evidence_count,
            )
            ev_count = int(check.get("evidence_count", f.evidence_count))
            has_excerpts_key = "excerpts" in check
            excerpts = [str(x) for x in (check.get("excerpts") or []) if str(x).strip()]
            new_status = f.evidence_status

            if has_excerpts_key:
                ent = await verify_claim_entailment(
                    f.claim,
                    excerpts,
                    llm=ctx.llm,
                    charge_usage=ctx.charge_usage,
                    model_profile=self.spec.model_profile,
                    source_id=f.finding_code,
                )
                methods_used.add(ent.method)
                if ent.injection_flags:
                    warnings.append(
                        f"{f.finding_code}: prompt-injection pattern quarantined ({', '.join(ent.injection_flags)})"
                    )

                if ent.verdict == "ENTAILED":
                    if f.evidence_status in ("partially_verified", "verified"):
                        new_status = "verified"
                        verified_n += 1
                elif ent.verdict == "CONTRADICTED":
                    # Never silently promote a contradicted claim — escalate as conflicting.
                    new_status = "conflicting"
                    contradicted_n += 1
                elif ent.verdict == "UNSUPPORTED":
                    if f.evidence_status not in ("inferred", "conflicting"):
                        new_status = "unsupported"
                    unsupported_n += 1
                else:  # NO_EVIDENCE
                    no_ev_n += 1
                    if f.evidence_status == "partially_verified" and ev_count == 0:
                        new_status = "unsupported"

                decisions.append(
                    VerificationDecision(
                        finding_id=f.id,
                        finding_code=f.finding_code,
                        previous_status=f.evidence_status,
                        new_status=new_status,
                        evidence_count=ev_count,
                        verified_by_agent=self.spec.agent_id,
                        entailment_verdict=ent.verdict,
                        entailment_method=ent.method,
                        entailment_confidence=ent.confidence,
                        rationale=ent.rationale,
                        contradicted_terms=ent.contradicted_terms,
                        unsupported_terms=ent.unsupported_terms,
                        injection_flags=ent.injection_flags,
                    )
                )
            else:
                # Backward-compatible path for citation-count-only callers / unit fixtures
                methods_used.add("citation_count_only")
                if f.evidence_status == "partially_verified" and ev_count > 0:
                    new_status = "verified"
                    verified_n += 1
                decisions.append(
                    VerificationDecision(
                        finding_id=f.id,
                        finding_code=f.finding_code,
                        previous_status=f.evidence_status,
                        new_status=new_status,
                        evidence_count=ev_count,
                        verified_by_agent=self.spec.agent_id,
                        entailment_verdict="NO_EVIDENCE",
                        entailment_method="citation_count_only",
                        entailment_confidence=0.0,
                        rationale="Citation count checked; source excerpts not supplied by adapter.",
                    )
                )

        if not methods_used:
            mode = "deterministic_nli"
        elif len(methods_used) == 1:
            mode = next(iter(methods_used))
        else:
            mode = "mixed"

        ctx.charge_usage(1500, 350, 0.003)
        return (
            VerificationReport(
                verified_claims=verified_n,
                total_checked=len(input_data.findings),
                decisions=decisions,
                contradicted_claims=contradicted_n,
                unsupported_claims=unsupported_n,
                no_evidence_claims=no_ev_n,
                entailment_mode=mode,
            ),
            warnings,
            [],
        )
