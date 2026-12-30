"""Idempotent Phase 3 seed script for APILA core database.

Populates:
- All 19 hybrid agent definitions from config/agents.yaml
- Default 8-dimension quality profile from config/quality_weights.yaml
- Clearly labelled MOCK demo products, connectors, PAY-CORE run, checkpoints, and audit log
"""
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import (
    Component,
    Connector,
    Document,
    Product,
    ProductSourceBinding,
    ResearchRun,
    WorkflowCheckpoint,
)
from app.modules.agents.router import sync_agents_from_yaml
from app.modules.audit.router import record_audit
from app.modules.quality.router import sync_quality_profiles_from_yaml


def seed() -> None:
    db = SessionLocal()
    try:
        agents_n = sync_agents_from_yaml(db)
        profiles_n = sync_quality_profiles_from_yaml(db)

        # Seed products
        products_spec = [
            ("PAY-CORE", "Payment Settlement Core", "Core Payments & Treasury", "Priya Nair", "pilot"),
            ("IAM-EDGE", "Identity Federation Gateway", "Platform Security", "Daniel Brooks", "active"),
            ("LEDGER-X", "Immutable Audit Ledger", "Finance Engineering", "Meera Subramanian", "active"),
            ("NOTIFY-HUB", "Omnichannel Dispatch Hub", "Customer Platform", "Arjun Mehta", "active"),
        ]
        product_map: dict[str, Product] = {}
        for code, name, bu, owner, st in products_spec:
            p = db.scalar(select(Product).where(Product.code == code))
            if p is None:
                p = Product(
                    code=code,
                    name=name,
                    business_unit=bu,
                    owner_name=owner,
                    status=st,
                    is_mock=True,
                    description=f"Illustrative demo record for {name}.",
                )
                db.add(p)
                db.flush()
            product_map[code] = p

        # Seed key PAY-CORE components
        pay_core = product_map["PAY-CORE"]
        for c_code, c_name, c_type in [
            ("GW", "Clearing Gateway", "api"),
            ("IDEM", "Idempotency Ledger", "database"),
            ("SETTLE", "Settlement Engine", "service"),
            ("RECON", "Reconciliation Engine", "pipeline"),
            ("HSM", "Signing HSM Adapter", "external_system"),
        ]:
            exists = db.scalar(
                select(Component).where(Component.product_id == pay_core.id, Component.code == c_code)
            )
            if exists is None:
                db.add(Component(product_id=pay_core.id, code=c_code, name=c_name, component_type=c_type))

        # Seed mock connectors
        conn_specs = [
            ("Confluence Enterprise Cloud", "confluence", "https://example-corp.atlassian.net/wiki", "vault://apila/prod/confluence-api-token", "healthy", None, {"allowlisted_scopes": ["PAYARCH", "APILA-DRAFTS"]}),
            ("Jira Platform Cloud", "jira", "https://example-corp.atlassian.net", "vault://apila/prod/jira-api-token", "healthy", None, {"allowlisted_scopes": ["PAY", "IAM", "LDGR"]}),
            ("SharePoint (MS Graph · Sites.Selected)", "sharepoint", "https://graph.microsoft.com/v1.0/sites/core-arch", "vault://apila/prod/msgraph-client-secret", "degraded", "1 restricted folder returned 403 Forbidden (failed closed).", {"allowlisted_scopes": ["Architecture-Specs"]}),
            ("Approved Uploads & OpenAPI Registry", "api", "s3://apila-approved-uploads/internal", "vault://apila/prod/s3-uploads-role", "healthy", None, {"allowlisted_scopes": ["openapi-specs"]}),
        ]
        conn_map: dict[str, Connector] = {}
        for name, ctype, url, ref, st, err, cfg in conn_specs:
            c = db.scalar(select(Connector).where(Connector.name == name))
            if c is None:
                c = Connector(
                    name=name,
                    connector_type=ctype,
                    base_url=url,
                    secret_ref=ref,
                    is_mock=True,
                    status=st,
                    last_error=err,
                    config=cfg,
                    last_health_at=datetime.now(timezone.utc),
                )
                db.add(c)
                db.flush()
            conn_map[ctype] = c

        # Seed PAY-CORE bindings & sample doc
        if db.scalar(select(ProductSourceBinding).where(ProductSourceBinding.product_id == pay_core.id)) is None:
            db.add(ProductSourceBinding(product_id=pay_core.id, connector_id=conn_map["confluence"].id, scope_type="space", scope_value="PAYARCH", is_authoritative=True))
            db.add(ProductSourceBinding(product_id=pay_core.id, connector_id=conn_map["jira"].id, scope_type="project", scope_value="PAY", is_authoritative=False))
            db.add(ProductSourceBinding(product_id=pay_core.id, connector_id=conn_map["sharepoint"].id, scope_type="site", scope_value="core-arch", is_authoritative=False))

        if db.scalar(select(Document).where(Document.external_id == "PAYARCH-4120")) is None:
            db.add(
                Document(
                    connector_id=conn_map["confluence"].id,
                    product_id=pay_core.id,
                    external_id="PAYARCH-4120",
                    source_type="confluence_page",
                    canonical_title="PAY-CORE Product Architecture V4",
                    canonical_url="https://example-corp.atlassian.net/wiki/spaces/PAYARCH/pages/4120",
                    owner_name="Priya Nair",
                    acl_principals=["dept-payments-read", "arch-board"],
                    is_mock=True,
                )
            )

        # Seed PAY-CORE run & initial checkpoint
        run = db.scalar(select(ResearchRun).where(ResearchRun.run_code == "run-2026-041"))
        if run is None:
            run = ResearchRun(
                run_code="run-2026-041",
                product_id=pay_core.id,
                triggered_by="monitoring.delta_trigger",
                trigger_type="change_event",
                operating_mode="governed_autonomous_publishing",
                status="running",
                current_stage="fact_check_and_score",
                progress_pct=78,
                rework_count=1,
                tokens_used=148200,
                token_budget=250000,
                cost_usd_actual=2.84,
                cost_usd_budget=6.00,
                is_mock_data=True,
                started_at=datetime.now(timezone.utc),
            )
            db.add(run)
            db.flush()
            db.add(
                WorkflowCheckpoint(
                    run_id=run.id,
                    stage_name="fact_check_and_score",
                    checkpoint_seq=1,
                    state_snapshot={"stage": "fact_check_and_score", "rework_count": 1},
                )
            )
            record_audit(
                db,
                actor_type="system",
                actor_id="seed.phase3",
                action="run.seeded",
                resource_type="research_run",
                resource_id=run.run_code,
                run_id=run.id,
                metadata={"is_mock": True},
            )

        db.commit()
        print(f"Seed complete: {agents_n} agents synced, {profiles_n} quality profiles added, 4 mock products ready.")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
