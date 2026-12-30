"""Comprehensive tests for GitHub connector, 1-to-many legacy bindings, persisted cursor resume,
shared document_product_links, era-aware retrieval, timeline API, and dynamic cross-source conflicts.
"""

from __future__ import annotations

import asyncio
import base64
from datetime import date
import json
import uuid

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.security import AuthUser
from app.main import app
from app.models import (
    Conflict,
    Connector,
    Document,
    DocumentProductLink,
    DocumentVersion,
    Product,
    ProductSourceBinding,
)
from app.modules.connectors.adapters.github import GitHubConnector, path_matches_filters
from app.modules.connectors.sync_service import resolve_adapter, run_connector_sync, sync_product_bindings
from app.modules.trace.retrieval import hybrid_search

client = TestClient(app)


def _admin_headers() -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/dev-token",
        json={
            "email": "legacy-admin@example-corp.local",
            "display_name": "Legacy Admin",
            "roles": ["PLATFORM_ADMIN", "CONNECTOR_ADMIN", "RESEARCHER", "ARCHITECT_REVIEWER"],
            "acl_groups": ["dept-payments-read", "arch-board"],
        },
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_github_glob_filter_includes_docs_and_excludes_noise() -> None:
    assert path_matches_filters("README.md") is True
    assert path_matches_filters("docs/architecture/overview.md") is True
    assert path_matches_filters("openapi/v4.yaml") is True
    assert path_matches_filters("infra/main.tf") is True
    assert path_matches_filters("node_modules/pkg/README.md") is False
    assert path_matches_filters("vendor/lib/docs/guide.md") is False
    assert path_matches_filters("assets/logo.png") is False
    assert path_matches_filters("src/index.ts") is False


def test_github_connector_live_discovery_acls_and_version_history(monkeypatch: pytest.MonkeyPatch) -> None:
    b64_doc = base64.b64encode(b"# Core Ledger API\nUses gRPC and Kafka.\n").decode("ascii")

    def _handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/user":
            return httpx.Response(200, json={"login": "apila-bot"})
        if path == "/repos/org/legacy-app":
            return httpx.Response(
                200,
                json={
                    "default_branch": "main",
                    "private": True,
                    "pushed_at": "2026-12-01T10:00:00Z",
                    "owner": {"login": "org"},
                },
            )
        if path == "/repos/org/legacy-app/teams":
            return httpx.Response(200, json=[{"slug": "core-ledger-team"}])
        if path == "/repos/org/legacy-app/git/trees/main":
            return httpx.Response(
                200,
                json={
                    "tree": [
                        {"type": "blob", "path": "docs/arch.md", "sha": "abc1234567890000"},
                        {"type": "blob", "path": "node_modules/x/README.md", "sha": "noise"},
                        {"type": "blob", "path": "openapi/spec.yaml", "sha": "def4567890120000"},
                    ]
                },
            )
        if path.startswith("/repos/org/legacy-app/contents/"):
            return httpx.Response(200, json={"encoding": "base64", "content": b64_doc})
        if path == "/repos/org/legacy-app/commits":
            return httpx.Response(
                200,
                json=[
                    {"sha": "111111111111", "commit": {"message": "Update arch", "author": {"name": "Alice", "date": "2026-12-01T00:00:00Z"}}},
                    {"sha": "222222222222", "commit": {"message": "Init arch", "author": {"name": "Bob", "date": "2020-01-01T00:00:00Z"}}},
                ],
            )
        return httpx.Response(404, text="not found")

    async def _run() -> None:
        transport = httpx.MockTransport(_handler)
        async with httpx.AsyncClient(transport=transport) as ac:
            gh = GitHubConnector(base_url="https://api.github.com", access_token="ghp_test", client=ac)
            health = await gh.test_connection()
            assert health.ok is True and health.source_mode == "live"

            page = await gh.discover("org/legacy-app", page_size=50)
            assert len(page.items) == 2
            ext_ids = {i.external_id for i in page.items}
            assert "GH:org/legacy-app:docs/arch.md" in ext_ids
            assert "GH:org/legacy-app:openapi/spec.yaml" in ext_ids
            assert all("github-team:core-ledger-team" in i.acl_principals for i in page.items)
            spec_item = next(i for i in page.items if i.external_id.endswith("openapi/spec.yaml"))
            assert spec_item.source_type == "api_spec"

            vers = await gh.list_versions("GH:org/legacy-app:docs/arch.md")
            assert len(vers) == 2
            assert vers[0].approval_status == "approved"
            assert vers[1].approval_status == "historical"

    asyncio.run(_run())

    # Verify resolve_adapter wires live github connector via env:// secret ref
    monkeypatch.setenv("APILA_TEST_GH_TOKEN", "ghp_secret_from_env")
    conn = Connector(
        name="gh-live-test",
        connector_type="github",
        base_url="https://api.github.com",
        secret_ref="env://APILA_TEST_GH_TOKEN",
        is_mock=False,
        rate_limit_rpm=120,
        config={},
    )
    adapter = resolve_adapter(conn)
    assert isinstance(adapter, GitHubConnector)


def test_bulk_bindings_fanout_sync_cursor_resume_and_shared_docs() -> None:
    hdrs = _admin_headers()
    suffix = uuid.uuid4().hex[:6]

    # Create connector via REST (env:// allowed!)
    c_res = client.post(
        "/api/v1/connectors",
        headers=hdrs,
        json={
            "name": f"GH Bulk {suffix}",
            "connector_type": "github",
            "base_url": "https://api.github.com",
            "secret_ref": "env://GITHUB_TOKEN",
            "is_mock": True,
        },
    )
    assert c_res.status_code == 201, c_res.text
    conn_id = c_res.json()["id"]

    # Create 2 products sharing org/enterprise-security
    p1 = client.post("/api/v1/products", headers=hdrs, json={"code": f"LEG1-{suffix}", "name": "Legacy One"}).json()
    p2 = client.post("/api/v1/products", headers=hdrs, json={"code": f"LEG2-{suffix}", "name": "Legacy Two"}).json()

    # Bulk bind 3 repos (with dedup) to LEG1
    b1 = client.post(
        f"/api/v1/products/{p1['code']}/bindings/bulk",
        headers=hdrs,
        json={
            "connector_id": conn_id,
            "scope_type": "repo",
            "scope_values": ["org/core-ledger-api", "org/core-ledger-cobol", "org/enterprise-security", "org/core-ledger-api"],
            "is_authoritative": True,
            "era_label": "2022-Present Cloud",
            "priority_weight": 1.4,
        },
    )
    assert b1.status_code == 201, b1.text
    assert b1.json()["created_count"] == 3

    # Bind shared security repo to LEG2
    b2 = client.post(
        f"/api/v1/products/{p2['code']}/bindings/bulk",
        headers=hdrs,
        json={
            "connector_id": conn_id,
            "scope_type": "repo",
            "scope_values": ["org/enterprise-security"],
            "is_authoritative": True,
            "era_label": "2022-Present Cloud",
        },
    )
    assert b2.status_code == 201

    # Dry-run plan preview
    dry = client.post(
        f"/api/v1/products/{p1['code']}/bindings/sync",
        headers=hdrs,
        json={"only_authoritative": True, "dry_run": True},
    )
    assert dry.status_code == 200
    assert dry.json()["bindings_planned"] == 3

    # Fan-out sync LEG1 then LEG2 -> zero duplicate Document row; linked as shared!
    s1 = client.post(f"/api/v1/products/{p1['code']}/bindings/sync", headers=hdrs, json={"resume_cursors": True})
    assert s1.status_code == 200
    assert s1.json()["bindings_synced"] == 3

    s2 = client.post(f"/api/v1/products/{p2['code']}/bindings/sync", headers=hdrs, json={"resume_cursors": True})
    assert s2.status_code == 200
    assert s2.json()["totals"]["shared_linked"] >= 1

    # Check shared-documents endpoint for both products
    sh1 = client.get(f"/api/v1/products/{p1['code']}/shared-documents", headers=hdrs)
    sh2 = client.get(f"/api/v1/products/{p2['code']}/shared-documents", headers=hdrs)
    assert sh1.status_code == 200 and len(sh1.json()) >= 1
    assert sh2.status_code == 200 and len(sh2.json()) >= 1
    assert p1["code"] in sh2.json()[0]["linked_products"]
    assert p2["code"] in sh2.json()[0]["linked_products"]

    # Check cursor resume (1 page at a time on connector with multiple items)
    with SessionLocal() as db:
        conn_obj = db.get(Connector, uuid.UUID(conn_id))
        p1_obj = db.scalar(select(Product).where(Product.code == p1["code"]))
        b_all = ProductSourceBinding(
            product_id=p1_obj.id,
            connector_id=conn_obj.id,
            scope_type="repo",
            scope_value="all",
            is_authoritative=False,
            era_label="Resume Test",
            enabled=True,
        )
        db.add(b_all)
        db.commit()
        db.refresh(b_all)

        r_p1 = asyncio.run(
            run_connector_sync(db, conn_obj, actor_id="test", binding=b_all, resume_cursor=True, page_size=2, max_pages=1)
        )
        assert r_p1["status"] == "paused"
        assert r_p1["next_cursor"] == "2"

        r_p2 = asyncio.run(
            run_connector_sync(db, conn_obj, actor_id="test", binding=b_all, resume_cursor=True, page_size=2, max_pages=10)
        )
        assert r_p2["status"] == "completed"
        assert r_p2["next_cursor"] is None


def test_core_ledger_showcase_timeline_shared_docs_eras_and_dynamic_conflict() -> None:
    hdrs = _admin_headers()

    # Verify CORE-LEDGER timeline spans 3 distinct eras and shows open dynamic conflict
    tl = client.get("/api/v1/products/CORE-LEDGER/timeline", headers=hdrs)
    assert tl.status_code == 200, tl.text
    data = tl.json()
    era_labels = {e["era_label"] for e in data["eras"]}
    assert "1998-2007 Mainframe" in era_labels
    assert "2008-2016 SOA / ESB" in era_labels
    assert "2022-Present Cloud" in era_labels
    assert data["shared_documents"] >= 1
    assert data["open_conflicts"] >= 1

    # Verify era-filtered hybrid search returns only requested era
    srch = client.get(
        "/api/v1/evidence/search",
        headers=hdrs,
        params={"q": "COBOL mainframe DB2", "product_code": "CORE-LEDGER", "era_label": "1998-2007 Mainframe"},
    )
    assert srch.status_code == 200
    items = srch.json()["items"]
    assert len(items) >= 1
    assert all(i["era_label"] == "1998-2007 Mainframe" for i in items)

    # Verify shared enterprise security policy is searchable under BOTH products without duplication
    sh_pay = client.get(
        "/api/v1/evidence/search",
        headers=hdrs,
        params={"q": "mutual TLS 90-day certificate rotation", "product_code": "PAY-CORE"},
    )
    assert sh_pay.status_code == 200
    # Shared policy doc is linked to PAY-CORE via DocumentProductLink
    sh_list = client.get("/api/v1/products/PAY-CORE/shared-documents", headers=hdrs)
    assert sh_list.status_code == 200
    assert any("mtls-zero-trust" in d["external_id"] for d in sh_list.json())

    # Verify dynamic cross-source conflict exists on CORE-LEDGER (5s vs 30s)
    with SessionLocal() as db:
        ledger = db.scalar(select(Product).where(Product.code == "CORE-LEDGER"))
        confs = db.scalars(select(Conflict).where(Conflict.product_id == ledger.id)).all()
        assert any("ledger-v4.yaml" in c.summary and "esb-spec-2012.md" in c.summary for c in confs)
