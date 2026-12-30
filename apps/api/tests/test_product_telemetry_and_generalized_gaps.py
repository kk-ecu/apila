"""Tests for live /products telemetry, product-scoped quality gates, generalized gap detection,
and Confluence-first -> multi-source onboarding progression.
"""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.db import SessionLocal
from app.main import app
from app.models import (
    Component,
    Connector,
    Document,
    DocumentChunk,
    DocumentVersion,
    Product,
    ResearchRun,
)
from app.modules.plumbline.engine import (
    detect_and_persist_conflicts,
    detect_and_persist_gaps,
    evaluate_run_quality,
)

client = TestClient(app)


def _admin_headers() -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/dev-token",
        json={
            "email": "pilot-verify@example-corp.local",
            "display_name": "Pilot Verifier",
            "roles": ["PLATFORM_ADMIN", "CONNECTOR_ADMIN", "RESEARCHER", "ARCHITECT_REVIEWER"],
            "acl_groups": ["dept-pilot-read"],
        },
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_products_endpoint_returns_live_conflict_gap_and_doc_counts() -> None:
    headers = _admin_headers()
    res = client.get("/api/v1/products", headers=headers)
    assert res.status_code == 200
    by_code = {p["code"]: p for p in res.json()}
    assert "CORE-LEDGER" in by_code
    cl = by_code["CORE-LEDGER"]
    assert cl["indexed_docs"] >= 1
    assert cl["open_conflicts"] >= 1, f"Expected live conflict count >= 1 on CORE-LEDGER, got {cl}"
    assert "open_gaps" in cl
    assert "latest_quality_score" in cl
    assert "gates_passed" in cl


def test_confluence_only_pilot_isolated_gaps_conflicts_and_progression() -> None:
    """A brand-new Confluence-only pilot must NOT inherit PAY-CORE failed HSM docs, must detect
    single-source/governance/topic/component gaps and intra-source conflicts, and drop the
    corroboration gap automatically once a second source (e.g., GitHub) is added.
    """
    uid = uuid.uuid4().hex[:8].upper()
    code = f"PILOT-{uid}"
    db = SessionLocal()
    created_conn_ids: list[uuid.UUID] = []
    prod_id: uuid.UUID | None = None
    try:
        conf_conn = Connector(
            name=f"Confluence Pilot {uid}",
            connector_type="confluence",
            base_url="https://confluence.pilot.local",
            is_mock=True,
            status="healthy",
        )
        gh_conn = Connector(
            name=f"GitHub Pilot {uid}",
            connector_type="github",
            base_url="https://github.pilot.local",
            is_mock=True,
            status="healthy",
        )
        db.add_all([conf_conn, gh_conn])
        db.flush()
        created_conn_ids.extend([conf_conn.id, gh_conn.id])

        prod = Product(
            code=code,
            name=f"Pilot Billing {uid}",
            description="Confluence-first onboarding verification product.",
            owner_name="Pilot Team",
            business_unit="Platform",
            status="pilot",
            is_mock=True,
        )
        db.add(prod)
        db.flush()
        prod_id = prod.id

        db.add(Component(product_id=prod.id, code=f"COMP-{uid}", name="Orphan Invoice Worker", component_type="service"))

        # Run 0: zero docs -> discovery gap
        run0 = ResearchRun(
            run_code=f"RUN-ZERO-{uid}",
            product_id=prod.id,
            status="running",
            operating_mode="autonomous_research",
        )
        db.add(run0)
        db.flush()
        zero_gaps = detect_and_persist_gaps(db, run0)
        assert any(g.category == "discovery" and g.severity == "critical" for g in zero_gaps)
        assert not any("HSM" in (g.description or "") for g in zero_gaps)

        # Add two Confluence pages (draft/unknown status) with an intra-source timeout contradiction
        d1 = Document(
            connector_id=conf_conn.id,
            product_id=prod.id,
            external_id=f"CONF-{uid}-1",
            source_type="confluence",
            canonical_title="Billing Architecture Draft",
            canonical_url=f"https://confluence.pilot.local/pages/{uid}-1",
            acl_principals=["dept-pilot-read"],
            is_mock=True,
        )
        d2 = Document(
            connector_id=conf_conn.id,
            product_id=prod.id,
            external_id=f"CONF-{uid}-2",
            source_type="confluence",
            canonical_title="Billing Retry Notes",
            canonical_url=f"https://confluence.pilot.local/pages/{uid}-2",
            acl_principals=["dept-pilot-read"],
            is_mock=True,
        )
        db.add_all([d1, d2])
        db.flush()

        v1 = DocumentVersion(
            document_id=d1.id,
            version_label="v1",
            content_hash=f"h1-{uid}",
            raw_object_key=f"raw/{uid}-1",
            approval_status="draft",
            authority_class="unresolved",
            extraction_status="extracted",
        )
        v2 = DocumentVersion(
            document_id=d2.id,
            version_label="v1",
            content_hash=f"h2-{uid}",
            raw_object_key=f"raw/{uid}-2",
            approval_status="draft",
            authority_class="unresolved",
            extraction_status="extracted",
        )
        db.add_all([v1, v2])
        db.flush()

        db.add_all(
            [
                DocumentChunk(
                    document_version_id=v1.id,
                    chunk_index=0,
                    content="The billing settlement gateway enforces a request timeout of 5s before fallback.",
                    token_count=12,
                ),
                DocumentChunk(
                    document_version_id=v2.id,
                    chunk_index=0,
                    content="The billing settlement gateway enforces a request timeout of 30s before fallback.",
                    token_count=12,
                ),
            ]
        )
        db.flush()

        # Run 1: Confluence-only
        run1 = ResearchRun(
            run_code=f"RUN-CONF-{uid}",
            product_id=prod.id,
            status="running",
            operating_mode="autonomous_research",
        )
        db.add(run1)
        db.flush()

        conflicts = detect_and_persist_conflicts(db, run1)
        assert len(conflicts) >= 1
        assert conflicts[0].summary.startswith("Intra-source contradiction:")

        gaps1 = detect_and_persist_gaps(db, run1)
        cats1 = {g.category for g in gaps1}
        assert "corroboration" in cats1
        assert "governance" in cats1
        assert "consistency" in cats1
        assert "security" in cats1
        assert "nfr" in cats1
        assert "api_spec" in cats1
        assert "operations" in cats1
        assert "architecture" in cats1  # Orphan Invoice Worker
        assert not any("SP-SEC-HSM-09" in (g.description or "") for g in gaps1)

        ev1, gates1 = evaluate_run_quality(db, run1)
        gate_map = {g.gate_key: g for g in gates1}
        # Must NOT fail citations_accessible due to PAY-CORE's restricted HSM doc!
        assert gate_map["citations_accessible"].passed is True
        assert ev1.gates_passed is True

        # Verify live /products API reflects the new pilot product counts immediately
        headers = _admin_headers()
        prods_res = client.get("/api/v1/products", headers=headers)
        assert prods_res.status_code == 200
        row = next(p for p in prods_res.json() if p["code"] == code)
        assert row["indexed_docs"] == 2
        assert row["open_conflicts"] >= 1
        assert row["open_gaps"] >= 5
        assert row["latest_run_code"] == run1.run_code
        assert row["gates_passed"] is True

        # Phase 2: Add GitHub repo + mark approved -> corroboration & governance gaps disappear!
        d3 = Document(
            connector_id=gh_conn.id,
            product_id=prod.id,
            external_id=f"GH-{uid}-README",
            source_type="github",
            canonical_title="billing-service/README.md",
            canonical_url=f"https://github.pilot.local/org/billing/README.md",
            acl_principals=["dept-pilot-read"],
            is_mock=True,
        )
        db.add(d3)
        db.flush()
        v3 = DocumentVersion(
            document_id=d3.id,
            version_label="main@abc123",
            content_hash=f"h3-{uid}",
            raw_object_key=f"raw/{uid}-3",
            approval_status="approved",
            authority_class="current_approved",
            extraction_status="extracted",
        )
        db.add(v3)
        db.flush()
        db.add(
            DocumentChunk(
                document_version_id=v3.id,
                chunk_index=0,
                content=(
                    "Orphan Invoice Worker exposes REST API endpoint GET /invoices with OAuth mTLS auth, "
                    "99.9% SLA availability, and incident runbook failover."
                ),
                token_count=20,
            )
        )
        db.flush()

        run2 = ResearchRun(
            run_code=f"RUN-MULTI-{uid}",
            product_id=prod.id,
            status="running",
            operating_mode="autonomous_research",
        )
        db.add(run2)
        db.flush()

        gaps2 = detect_and_persist_gaps(db, run2)
        cats2 = {g.category for g in gaps2}
        assert "corroboration" not in cats2
        assert "governance" not in cats2
        assert "security" not in cats2
        assert "nfr" not in cats2
        assert "api_spec" not in cats2
        assert "operations" not in cats2
        assert "architecture" not in cats2
    finally:
        db.rollback()
        if prod_id is not None:
            for doc in db.scalars(select(Document).where(Document.product_id == prod_id)).all():
                db.delete(doc)
            db.flush()
            p = db.get(Product, prod_id)
            if p:
                db.delete(p)
            db.flush()
        for cid in created_conn_ids:
            c = db.get(Connector, cid)
            if c:
                db.delete(c)
        db.commit()
        db.close()
