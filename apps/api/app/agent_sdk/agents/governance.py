from __future__ import annotations

from app.agent_sdk.base import AgentSpec, BaseAgent
from app.agent_sdk.contracts import ArtifactRef
from app.agent_sdk.ports import AgentContext
from app.agent_sdk.schemas import (
    AuditInput,
    AuditReport,
    PublishedPage,
    PublishInput,
    QualityEvaluation,
    RaterInput,
)


class RaterAgent(BaseAgent[RaterInput, QualityEvaluation]):
    spec = AgentSpec(
        agent_id="rater_agent",
        role_number=12,
        name="Rater Agent",
        version="1.0.0",
        execution_kind="service",
        model_profile="extraction_fast",
        timeout_seconds=120,
        max_retries=2,
        allowed_tools=("plumbline.check_citations",),
        permission_scope=("read:dossier", "write:evaluations"),
        input_schema_ref="RaterInput",
        output_schema_ref="QualityEvaluation",
        input_model=RaterInput,
        output_model=QualityEvaluation,
        description="Computes 8-dimension quality scores and evaluates non-overridable mandatory quality gates.",
        reuse_tier="tier_2_domain",
    )

    async def execute(
        self,
        input_data: RaterInput,
        ctx: AgentContext,
    ) -> tuple[QualityEvaluation, list[str], list[ArtifactRef]]:
        ev: dict = await ctx.broker.acall(
            "plumbline.check_citations",
            run_id=input_data.run_id,
            mode="evaluate_quality",
        )
        ctx.charge_usage(200, 60, 0.0005)
        return (
            QualityEvaluation(
                evaluation_id=str(ev["evaluation_id"]),
                weighted_score=float(ev["weighted_score"]),
                gates_passed=bool(ev["gates_passed"]),
                critical_defects=int(ev["critical_defects"]),
            ),
            [],
            [],
        )


class PublisherAgent(BaseAgent[PublishInput, PublishedPage]):
    spec = AgentSpec(
        agent_id="publisher_agent",
        role_number=18,
        name="Publisher Agent",
        version="1.0.0",
        execution_kind="deterministic",
        model_profile=None,
        timeout_seconds=120,
        max_retries=3,
        allowed_tools=("publishing.write_confluence",),
        permission_scope=("read:approvals", "write:confluence_draft", "write:confluence_approved"),
        input_schema_ref="PublishInput",
        output_schema_ref="PublishedPage",
        input_model=PublishInput,
        output_model=PublishedPage,
        description="Deterministic publisher: draft spaces auto; authoritative pages strictly require approval.",
        reuse_tier="tier_3_host_bound",
    )

    async def execute(
        self,
        input_data: PublishInput,
        ctx: AgentContext,
    ) -> tuple[PublishedPage, list[str], list[ArtifactRef]]:
        # Policy invariant: authoritative external writes ALWAYS require explicit approval + scope.
        if input_data.target_tier == "authoritative_space" and not input_data.approved:
            return (
                PublishedPage(
                    external_publish_executed=False,
                    reason="Authoritative space locked pending Phase 7 gates & Phase 9 approval",
                ),
                [],
                [],
            )
        if not ctx.permission_scope.can_write_external:
            return (
                PublishedPage(
                    external_publish_executed=False,
                    reason="PermissionScope.can_write_external is False",
                ),
                [],
                [],
            )
        res: dict = await ctx.broker.acall(
            "publishing.write_confluence",
            target_tier=input_data.target_tier,
            product_code=input_data.product_code or ctx.permission_scope.product_code,
        )
        return (
            PublishedPage(
                external_publish_executed=bool(res.get("external_publish_executed", False)),
                reason=str(res.get("reason", "Executed via controlled publisher adapter")),
            ),
            [],
            [],
        )


class AuditorAgent(BaseAgent[AuditInput, AuditReport]):
    spec = AgentSpec(
        agent_id="auditor_agent",
        role_number=19,
        name="Auditor Agent",
        version="1.0.0",
        execution_kind="deterministic",
        model_profile=None,
        timeout_seconds=90,
        max_retries=2,
        allowed_tools=("plumbline.check_citations", "audit.write_manifest"),
        permission_scope=("read:all", "write:audit"),
        input_schema_ref="AuditInput",
        output_schema_ref="AuditReport",
        input_model=AuditInput,
        output_model=AuditReport,
        description="Verifies traceability completeness, publishing lineage, and immutable audit history.",
        reuse_tier="tier_3_host_bound",
    )

    async def execute(
        self,
        input_data: AuditInput,
        ctx: AgentContext,
    ) -> tuple[AuditReport, list[str], list[ArtifactRef]]:
        counts: dict = await ctx.broker.acall(
            "audit.write_manifest",
            run_id=input_data.run_id,
        )
        return (
            AuditReport(
                findings_recorded=int(counts.get("findings_recorded", 0)),
                evidence_links_recorded=int(counts.get("evidence_links_recorded", 0)),
            ),
            [],
            [],
        )
