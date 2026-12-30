"""Sprint 2 generalization & live LLM agent tests:
- Generic entity/relationship extraction in trace/graph.py (non-PAY-CORE products)
- Dynamic ResearchQuerySpec generation in input_builder.py (zero empty tracks)
- Dynamic product-scoped Mermaid diagrams & Section 15/16 (zero PAY-CORE/PAY-482 leakage)
- Live BYOM LLM invocation inside TechnicalWriterAgent and EditorialAgent
"""

from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import select

from app.agent_sdk.agents.studio import EditorialAgent, TechnicalWriterAgent
from app.agent_sdk.contracts import BudgetSpec, PermissionScope, TraceContext
from app.agent_sdk.ports import AgentContext
from app.agent_sdk.schemas import EditorialInput, SectionDraftInput
from app.core.db import SessionLocal
from app.models import (
    Component,
    Connector,
    Diagram,
    Document,
    DocumentChunk,
    DocumentVersion,
    DossierSection,
    Entity,
    EntityRelationship,
    Product,
    ResearchRun,
)
from app.modules.agents.input_builder import _default_track_specs
from app.modules.studio.engine import generate_dossier_for_run
from app.modules.trace.graph import build_knowledge_graph


class _FakeToolBroker:
    async def acall(self, name: str, **kwargs):
        if name == "studio.validate_no_new_claims":
            return {"new_claims_introduced": 0}
        return {"ok": True}


class _FakeLiveLLM:
    provider = "ollama"

    def __init__(self) -> None:
        self.calls: list[dict] = []

    def record_usage(self, input_tokens: int, output_tokens: int, rate_per_k: float) -> tuple[int, int, float]:
        return input_tokens, output_tokens, round(((input_tokens + output_tokens) / 1000.0) * rate_per_k, 5)

    async def complete(self, *, system_prompt: str, user_prompt: str, **kwargs):
        self.calls.append({"system": system_prompt, "user": user_prompt})
        return {"content": "clean outline", "input_tokens": 210, "output_tokens": 95}


def test_dynamic_track_specs_never_empty_for_arbitrary_product() -> None:
    for track in ("requirements", "architecture", "jira", "conflicts"):
        specs = _default_track_specs("BILLING-NEW", track, "Billing Core")
        assert len(specs) >= 1, f"Track {track} returned empty specs for non-PAY-CORE product!"
        assert all("PAY-CORE" not in s.query and "PAY-482" not in s.query for s in specs)


def test_non_paycore_graph_and_dossier_are_dynamic_and_isolated() -> None:
    uid = uuid.uuid4().hex[:8].upper()
    code = f"BILL-{uid}"
    db = SessionLocal()
    conn_id = None
    prod_id = None
    try:
        conn = Connector(
            name=f"Bill Conf {uid}",
            connector_type="confluence",
            base_url="https://confluence.bill.local",
            is_mock=True,
            status="healthy",
        )
        db.add(conn)
        db.flush()
        conn_id = conn.id

        prod = Product(
            code=code,
            name="Invoice Billing Service",
            description="Automated invoicing platform.",
            owner_name="Billing Squad",
            business_unit="Finance",
            status="pilot",
            is_mock=True,
        )
        db.add(prod)
        db.flush()
        prod_id = prod.id

        db.add(Component(product_id=prod.id, code=f"INV-{uid}", name="Invoice Engine", component_type="service"))

        doc = Document(
            connector_id=conn.id,
            product_id=prod.id,
            external_id=f"BILLDOC-{uid}",
            source_type="confluence",
            canonical_title="Invoice Billing Architecture",
            canonical_url=f"https://confluence.bill.local/pages/{uid}",
            acl_principals=["dept-billing"],
            is_mock=True,
        )
        db.add(doc)
        db.flush()

        ver = DocumentVersion(
            document_id=doc.id,
            version_label="v1",
            content_hash=f"hash-{uid}",
            raw_object_key=f"raw/{uid}",
            approval_status="approved",
            authority_class="current_approved",
            extraction_status="extracted",
        )
        db.add(ver)
        db.flush()

        db.add(
            DocumentChunk(
                document_version_id=ver.id,
                chunk_index=0,
                content=(
                    "The Invoice Engine exposes POST /v1/invoices and GET /v1/invoices/{id}, "
                    "publishes events to billing.invoice.v1, adheres to NFR-01 and ADR-007, "
                    "and tracks rollout under BILL-42."
                ),
                token_count=32,
            )
        )
        db.flush()

        g_res = build_knowledge_graph(db, code)
        assert g_res["entities_created"] >= 5
        assert g_res["relationships_created"] >= 3

        ent_names = {e.name for e in db.scalars(select(Entity).where(Entity.product_id == prod.id)).all()}
        assert "Invoice Engine" in ent_names
        assert "POST /v1/invoices" in ent_names
        assert "ADR-007" in ent_names
        assert "NFR-01" in ent_names
        assert "BILL-42" in ent_names

        rels = db.scalars(select(EntityRelationship).where(EntityRelationship.product_id == prod.id)).all()
        assert len(rels) >= 3

        run = ResearchRun(
            run_code=f"RUN-BILL-{uid}",
            product_id=prod.id,
            status="completed",
            operating_mode="autonomous_research",
        )
        db.add(run)
        db.flush()

        dossier = generate_dossier_for_run(db, run)
        sections = db.scalars(select(DossierSection).where(DossierSection.dossier_id == dossier.id)).all()
        assert len(sections) == 22
        sec15 = next(s for s in sections if s.section_number == 15)
        assert "ADR-007" in sec15.content_markdown
        assert "PAY-482" not in sec15.content_markdown

        diags = db.scalars(select(Diagram).where(Diagram.dossier_id == dossier.id)).all()
        assert len(diags) == 4
        for d in diags:
            assert "PAY-482" not in d.source_code
            assert "Clearing Gateway" not in d.source_code
            assert "RabbitMQ" not in d.source_code
        c4 = next(d for d in diags if d.diagram_type == "c4_container")
        assert "Invoice Engine" in c4.source_code
        assert "POST /v1/invoices" in c4.source_code
    finally:
        db.rollback()
        if prod_id is not None:
            for d in db.scalars(select(Document).where(Document.product_id == prod_id)).all():
                db.delete(d)
            db.flush()
            p = db.get(Product, prod_id)
            if p:
                db.delete(p)
            db.flush()
        if conn_id is not None:
            c = db.get(Connector, conn_id)
            if c:
                db.delete(c)
        db.commit()
        db.close()


def test_studio_writer_and_editor_invoke_live_llm_and_meter_real_tokens() -> None:
    llm = _FakeLiveLLM()
    ctx = AgentContext(
        broker=_FakeToolBroker(),
        permission_scope=PermissionScope(product_id="p1", product_code="BILL-1", caller_acl_groups=["eng"]),
        budget=BudgetSpec(timeout_seconds=10, max_tokens=10000, max_cost_usd=1.0, max_tool_calls=10),
        trace=TraceContext(correlation_id="c1"),
        llm=llm,
    )

    async def _run() -> None:
        w = TechnicalWriterAgent()
        _, w_warn, _ = await w.execute(SectionDraftInput(product_code="BILL-1", sections_count=22), ctx)
        assert not w_warn

        e = EditorialAgent()
        rev, e_warn, _ = await e.execute(EditorialInput(product_code="BILL-1", draft_text="Clean billing summary."), ctx)
        assert not e_warn
        assert rev.status == "passed"

    asyncio.run(_run())
    assert len(llm.calls) == 2
    assert ctx.metrics.input_tokens == 420
    assert ctx.metrics.output_tokens == 190
