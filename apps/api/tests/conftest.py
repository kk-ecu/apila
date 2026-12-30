"""Shared pytest session bootstrap so tests run deterministically on a fresh CI database
regardless of collection or execution order."""
from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path

import pytest
from sqlalchemy import select

from app.core.db import SessionLocal
from app.models import Connector, Document, Product
from app.modules.connectors.sync_service import run_connector_sync
from app.modules.trace.indexing import index_product_versions
from app.seed import seed as seed_core


@pytest.fixture(scope="session", autouse=True)
def _bootstrap_seeded_database() -> None:
    """Idempotently ensure core products, synced PAY-CORE docs, and CORE-LEDGER showcase exist."""
    seed_core()

    with SessionLocal() as db:
        has_core_ledger = db.scalar(select(Product.id).where(Product.code == "CORE-LEDGER")) is not None
        pay_core = db.scalar(select(Product).where(Product.code == "PAY-CORE"))
        pay_docs = (
            db.scalars(select(Document.id).where(Document.product_id == pay_core.id)).all()
            if pay_core is not None
            else []
        )
        need_pay_sync = len(pay_docs) < 4
        conns = (
            db.scalars(select(Connector).where(Connector.connector_type.in_(["confluence", "jira", "sharepoint"]))).all()
            if need_pay_sync
            else []
        )
        if need_pay_sync:
            for c in conns:
                asyncio.run(run_connector_sync(db, c, actor_email="pytest-bootstrap@example-corp.local"))
            index_product_versions(db, "PAY-CORE")

    if not has_core_ledger:
        script_path = Path(__file__).resolve().parents[1] / "scripts" / "seed_legacy_showcase.py"
        spec = importlib.util.spec_from_file_location("seed_legacy_showcase", script_path)
        if spec and spec.loader:
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            asyncio.run(mod.seed())
