"""Idempotent seed script for the 25-year Legacy Multi-Source Showcase (`CORE-LEDGER`) + GitHub Connector.

Populates:
- 1 GitHub Enterprise mock connector (alongside Confluence, Jira, SharePoint)
- `CORE-LEDGER` product (1998 -> 2026, 3 eras, 11 source bindings across 4 source types)
- 2 GitHub bindings added to `PAY-CORE` so both products showcase GitHub code truth
- 1 shared Enterprise Security policy (`GH:org/enterprise-security:policies/mtls-zero-trust.md`) linked across BOTH `PAY-CORE` and `CORE-LEDGER` without duplication
- Extracted + indexed versions & dynamic cross-source conflict detection (30s ESB vs 5s Cloud API)

Usage:
    cd apps/api && .venv/bin/python scripts/seed_legacy_showcase.py
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import (
    Connector,
    Document,
    DocumentProductLink,
    DocumentVersion,
    Product,
    ProductSourceBinding,
    ResearchRun,
)
from app.modules.connectors.sync_service import sync_product_bindings
from app.modules.plumbline.engine import detect_and_persist_conflicts
from app.modules.trace.indexing import index_product_versions


def _get_or_create_connector(db, name: str, ctype: str, base_url: str) -> Connector:
    c = db.scalar(select(Connector).where(Connector.connector_type == ctype).order_by(Connector.created_at.asc()).limit(1))
    if c is not None:
        return c
    c = Connector(
        name=name,
        connector_type=ctype,
        base_url=base_url,
        secret_ref="vault://apila/connectors/github-enterprise-token",
        is_mock=True,
        status="healthy",
        rate_limit_rpm=240,
        config={"is_mock": True, "orgs": ["org"]},
        last_health_at=datetime.now(timezone.utc),
    )
    db.add(c)
    db.flush()
    return c


def _ensure_binding(
    db,
    *,
    product: Product,
    connector: Connector,
    scope_type: str,
    scope_value: str,
    is_authoritative: bool,
    era_label: str,
    priority_weight: float = 1.0,
    since_date: date | None = None,
    until_date: date | None = None,
    max_revisions: int | None = None,
    include_patterns: list[str] | None = None,
    exclude_patterns: list[str] | None = None,
) -> ProductSourceBinding:
    existing = db.scalar(
        select(ProductSourceBinding).where(
            ProductSourceBinding.product_id == product.id,
            ProductSourceBinding.connector_id == connector.id,
            ProductSourceBinding.scope_type == scope_type,
            ProductSourceBinding.scope_value == scope_value,
        )
    )
    if existing is not None:
        return existing
    b = ProductSourceBinding(
        product_id=product.id,
        connector_id=connector.id,
        scope_type=scope_type,
        scope_value=scope_value,
        is_authoritative=is_authoritative,
        era_label=era_label,
        priority_weight=priority_weight,
        since_date=since_date,
        until_date=until_date,
        max_revisions=max_revisions,
        include_patterns=include_patterns or [],
        exclude_patterns=exclude_patterns or [],
        enabled=True,
    )
    db.add(b)
    db.flush()
    return b


async def seed() -> None:
    with SessionLocal() as db:
        gh = _get_or_create_connector(db, "GitHub Enterprise (Mock)", "github", "https://api.github.com")
        conf = _get_or_create_connector(db, "Confluence Enterprise Cloud", "confluence", "https://example-corp.atlassian.net/wiki")
        jira = _get_or_create_connector(db, "Jira Platform Cloud", "jira", "https://example-corp.atlassian.net")
        sp = _get_or_create_connector(db, "SharePoint (MS Graph)", "sharepoint", "https://graph.microsoft.com/v1.0")

        # 1. Create / update 25-year legacy showcase product CORE-LEDGER
        ledger = db.scalar(select(Product).where(Product.code == "CORE-LEDGER"))
        if ledger is None:
            ledger = Product(
                code="CORE-LEDGER",
                name="Core Banking Ledger (25-Yr Legacy)",
                description=(
                    "Enterprise financial ledger spanning 3 architectural eras (1998 Mainframe COBOL -> "
                    "2008 SOAP/ESB -> 2022+ Cloud Kafka/gRPC) across multiple Confluence spaces, Jira projects, "
                    "SharePoint libraries, and GitHub repositories."
                ),
                owner_name="Core Banking Architecture",
                business_unit="Institutional Banking",
                status="active",
                is_mock=True,
                meta={"profile": "legacy_30y", "born_year": 1998},
            )
            db.add(ledger)
            db.flush()

        # Bind 11 multi-era sources across all 4 source types
        _ensure_binding(db, product=ledger, connector=gh, scope_type="repo", scope_value="org/core-ledger-api", is_authoritative=True, era_label="2022-Present Cloud", priority_weight=1.5, include_patterns=["docs/**", "openapi*.yaml", "README*"])
        _ensure_binding(db, product=ledger, connector=gh, scope_type="repo", scope_value="org/core-ledger-infra", is_authoritative=True, era_label="2022-Present Cloud", priority_weight=1.3, include_patterns=["terraform/**", "*.tf"])
        _ensure_binding(db, product=ledger, connector=gh, scope_type="repo", scope_value="org/enterprise-security", is_authoritative=True, era_label="2022-Present Cloud", priority_weight=1.4, include_patterns=["policies/**"])
        _ensure_binding(db, product=ledger, connector=gh, scope_type="repo", scope_value="org/core-ledger-soap", is_authoritative=False, era_label="2008-2016 SOA / ESB", priority_weight=0.7, since_date=date(2008, 1, 1), until_date=date(2016, 12, 31), max_revisions=5)
        _ensure_binding(db, product=ledger, connector=gh, scope_type="repo", scope_value="org/core-ledger-cobol", is_authoritative=False, era_label="1998-2007 Mainframe", priority_weight=0.5, since_date=date(1998, 1, 1), until_date=date(2007, 12, 31), max_revisions=3)

        _ensure_binding(db, product=ledger, connector=conf, scope_type="space", scope_value="LEDGERARCH", is_authoritative=True, era_label="2022-Present Cloud", priority_weight=1.3)
        _ensure_binding(db, product=ledger, connector=conf, scope_type="space", scope_value="LEDGER-SOA-2010", is_authoritative=False, era_label="2008-2016 SOA / ESB", priority_weight=0.6, max_revisions=5)
        _ensure_binding(db, product=ledger, connector=jira, scope_type="project", scope_value="CLED", is_authoritative=False, era_label="2022-Present Cloud", priority_weight=1.0)
        _ensure_binding(db, product=ledger, connector=jira, scope_type="project", scope_value="MAINFRAME_MIG", is_authoritative=False, era_label="2008-2016 SOA / ESB", priority_weight=0.6)
        _ensure_binding(db, product=ledger, connector=sp, scope_type="library", scope_value="/sites/arch/LEDGER", is_authoritative=True, era_label="2022-Present Cloud", priority_weight=1.2)
        _ensure_binding(db, product=ledger, connector=sp, scope_type="library", scope_value="/sites/heritage/1998", is_authoritative=False, era_label="1998-2007 Mainframe", priority_weight=0.4, max_revisions=2)

        # 2. Also add GitHub bindings (incl. shared mTLS security policy!) to PAY-CORE
        pay = db.scalar(select(Product).where(Product.code == "PAY-CORE"))
        if pay is not None:
            _ensure_binding(db, product=pay, connector=gh, scope_type="repo", scope_value="org/pay-core-api", is_authoritative=True, era_label="2024-Present Cloud", priority_weight=1.5)
            _ensure_binding(db, product=pay, connector=gh, scope_type="repo", scope_value="org/pay-core-tf", is_authoritative=True, era_label="2024-Present Cloud", priority_weight=1.3)
            _ensure_binding(db, product=pay, connector=gh, scope_type="repo", scope_value="org/enterprise-security", is_authoritative=True, era_label="2022-Present Cloud", priority_weight=1.4)
        db.commit()

        # 3. Sync GitHub repos for CORE-LEDGER and PAY-CORE (creates shared DocumentProductLink cleanly!)
        res_ledger = await sync_product_bindings(db, ledger, actor_id="seed@apila.internal", connector_types=["github"])
        if pay is not None:
            res_pay = await sync_product_bindings(db, pay, actor_id="seed@apila.internal", connector_types=["github"])
            print("PAY-CORE GH SYNC:", res_pay["totals"])
        print("CORE-LEDGER GH SYNC:", res_ledger["totals"])

        # 4. Index CORE-LEDGER chunks so era timeline & dynamic conflict detection work live
        idx_stats = index_product_versions(db, "CORE-LEDGER")
        print("CORE-LEDGER INDEX:", idx_stats)

        # 5. Create showcase run for CORE-LEDGER and run dynamic cross-source conflict detection
        run = db.scalar(select(ResearchRun).where(ResearchRun.run_code == "run-legacy-ledger-01"))
        if run is None:
            run = ResearchRun(
                run_code="run-legacy-ledger-01",
                product_id=ledger.id,
                operating_mode="autonomous_research",
                status="completed",
                current_stage="complete",
                progress_pct=100,
                triggered_by="seed@apila.internal",
            )
            db.add(run)
            db.flush()
            db.commit()
        conflicts = detect_and_persist_conflicts(db, run)
        print(f"CORE-LEDGER DYNAMIC CONFLICTS: {len(conflicts)} -> {[c.summary for c in conflicts]}")


if __name__ == "__main__":
    asyncio.run(seed())
