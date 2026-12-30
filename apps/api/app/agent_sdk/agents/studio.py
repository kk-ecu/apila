from __future__ import annotations

import logging

from app.agent_sdk.base import AgentSpec, BaseAgent
from app.agent_sdk.contracts import ArtifactRef
from app.agent_sdk.ports import AgentContext
from app.agent_sdk.schemas import (
    DiagramCatalogue,
    DiagramInput,
    DossierSection,
    EditorialInput,
    EditorialRevision,
    SectionDraftInput,
)

logger = logging.getLogger("apila.agents.studio")


class DiagramAgent(BaseAgent[DiagramInput, DiagramCatalogue]):
    spec = AgentSpec(
        agent_id="diagram_agent",
        role_number=15,
        name="Diagram Agent",
        version="1.0.0",
        execution_kind="hybrid",
        model_profile="reasoning_standard",
        timeout_seconds=180,
        max_retries=2,
        allowed_tools=("studio.render_diagram",),
        permission_scope=("read:graph", "write:diagrams"),
        input_schema_ref="DiagramInput",
        output_schema_ref="DiagramCatalogue",
        input_model=DiagramInput,
        output_model=DiagramCatalogue,
        description="Generates evidence-backed C4, sequence, deployment, and data-flow diagrams (Mermaid/PlantUML).",
        reuse_tier="tier_2_domain",
    )

    async def execute(
        self,
        input_data: DiagramInput,
        ctx: AgentContext,
    ) -> tuple[DiagramCatalogue, list[str], list[ArtifactRef]]:
        counts: dict = await ctx.broker.acall(
            "studio.render_diagram",
            product_id=ctx.permission_scope.product_id,
        )
        ctx.charge_usage(650, 180, 0.0015)
        return (
            DiagramCatalogue(
                entities_mapped=int(counts.get("entities_mapped", 0)),
                relationships_mapped=int(counts.get("relationships_mapped", 0)),
            ),
            [],
            [],
        )


class TechnicalWriterAgent(BaseAgent[SectionDraftInput, DossierSection]):
    spec = AgentSpec(
        agent_id="technical_writer_agent",
        role_number=16,
        name="Technical Writer Agent",
        version="1.0.0",
        execution_kind="llm",
        model_profile="reasoning_high",
        timeout_seconds=240,
        max_retries=2,
        allowed_tools=("studio.write_section",),
        permission_scope=("read:findings", "write:sections"),
        input_schema_ref="SectionDraftInput",
        output_schema_ref="DossierSection",
        input_model=SectionDraftInput,
        output_model=DossierSection,
        description="Writes structured, citation-linked technical dossier sections with explicit inference labels.",
        reuse_tier="tier_2_domain",
    )

    async def execute(
        self,
        input_data: SectionDraftInput,
        ctx: AgentContext,
    ) -> tuple[DossierSection, list[str], list[ArtifactRef]]:
        warnings: list[str] = []
        await ctx.broker.acall("studio.write_section", sections_count=input_data.sections_count)

        # Invoke configured live BYOM LLM when non-deterministic; otherwise preserve deterministic metering.
        complete_fn = getattr(ctx.llm, "complete", None)
        if callable(complete_fn) and getattr(ctx.llm, "provider", "deterministic") != "deterministic":
            try:
                res = await complete_fn(
                    system_prompt=(
                        "You are APILA's Technical Writer Agent. Produce concise, evidence-grounded "
                        "enterprise dossier prose structure. Never invent components, APIs, or citations."
                    ),
                    user_prompt=(
                        f"Plan an executive outline across {input_data.sections_count} technical dossier sections "
                        f"for product {ctx.permission_scope.product_code or 'PRODUCT'} preserving citation placeholders."
                    ),
                )
                in_tok = int(res.get("input_tokens", 0) or 0)
                out_tok = int(res.get("output_tokens", 0) or 0)
                ctx.charge_usage(in_tok or 400, out_tok or 180, 0.003)
                return (DossierSection(sections_planned=input_data.sections_count), warnings, [])
            except Exception as exc:
                logger.warning("TechnicalWriterAgent live LLM fallback: %s", exc)
                warnings.append(f"Live LLM drafting fell back to deterministic template: {exc}")

        ctx.charge_usage(1200, 520, 0.003)
        return (DossierSection(sections_planned=input_data.sections_count), warnings, [])


class EditorialAgent(BaseAgent[EditorialInput, EditorialRevision]):
    spec = AgentSpec(
        agent_id="editorial_agent",
        role_number=17,
        name="Editorial Agent",
        version="1.0.0",
        execution_kind="llm",
        model_profile="reasoning_standard",
        timeout_seconds=180,
        max_retries=2,
        allowed_tools=("studio.validate_no_new_claims",),
        permission_scope=("read:sections", "write:sections"),
        input_schema_ref="EditorialInput",
        output_schema_ref="EditorialRevision",
        input_model=EditorialInput,
        output_model=EditorialRevision,
        description="Refines language, consistency, and layout without introducing unverified claims.",
        reuse_tier="tier_2_domain",
    )

    async def execute(
        self,
        input_data: EditorialInput,
        ctx: AgentContext,
    ) -> tuple[EditorialRevision, list[str], list[ArtifactRef]]:
        warnings: list[str] = []
        res: dict = await ctx.broker.acall("studio.validate_no_new_claims", draft_text=input_data.draft_text)
        new_claims = int(res.get("new_claims_introduced", 0))

        # Invoke configured live BYOM LLM for editorial consistency pass when non-deterministic.
        complete_fn = getattr(ctx.llm, "complete", None)
        if callable(complete_fn) and getattr(ctx.llm, "provider", "deterministic") != "deterministic" and input_data.draft_text:
            try:
                llm_res = await complete_fn(
                    system_prompt=(
                        "You are APILA's Editorial Agent. Review the draft strictly for clarity, consistency, "
                        "and tone without adding any new architectural claims or facts."
                    ),
                    user_prompt=input_data.draft_text[:3000],
                )
                in_tok = int(llm_res.get("input_tokens", 0) or 0)
                out_tok = int(llm_res.get("output_tokens", 0) or 0)
                ctx.charge_usage(in_tok or 300, out_tok or 120, 0.0015)
                return (
                    EditorialRevision(
                        new_claims_introduced=new_claims,
                        status="passed" if new_claims == 0 else "flagged",
                    ),
                    warnings,
                    [],
                )
            except Exception as exc:
                logger.warning("EditorialAgent live LLM fallback: %s", exc)
                warnings.append(f"Live LLM editorial pass fell back to deterministic check: {exc}")

        ctx.charge_usage(700, 190, 0.0015)
        return (
            EditorialRevision(
                new_claims_introduced=new_claims,
                status="passed" if new_claims == 0 else "flagged",
            ),
            warnings,
            [],
        )
