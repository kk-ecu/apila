import json

from fastapi.testclient import TestClient
import httpx
import pytest

from app.main import app
from app.modules.connectors.adapters.base import ConnectorPermissionError
from app.modules.connectors.adapters.confluence import ConfluenceConnector
from app.modules.connectors.adapters.jira import JiraConnector
from app.modules.connectors.adapters.sharepoint import SharePointConnector

client = TestClient(app)


def _token(roles: list[str] | None = None, acl_groups: list[str] | None = None, email: str = "sync@example-corp.local") -> dict[str, str]:
    body: dict = {"email": email, "display_name": "Sync Tester"}
    if roles is not None:
        body["roles"] = roles
    if acl_groups is not None:
        body["acl_groups"] = acl_groups
    res = client.post("/api/v1/auth/dev-token", json=body)
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


async def test_confluence_v2_pagination_429_and_versions() -> None:
    calls = {"pages": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/v2/pages":
            calls["pages"] += 1
            if calls["pages"] == 1:
                return httpx.Response(429, headers={"Retry-After": "0.01"})
            if "cursor=p2" in str(req.url):
                return httpx.Response(
                    200,
                    json={
                        "results": [
                            {
                                "id": "2002",
                                "title": "Page Two",
                                "status": "current",
                                "version": {"number": 1, "createdAt": "2026-01-02T00:00:00Z"},
                                "body": {"storage": {"value": "<p>Second page</p>"}},
                                "_links": {"webui": "/spaces/PAY/pages/2002"},
                            }
                        ],
                        "_links": {},
                    },
                )
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "1001",
                            "title": "Page One",
                            "status": "current",
                            "version": {"number": 3, "createdAt": "2026-01-01T00:00:00Z"},
                            "body": {"storage": {"value": "<p>First page</p>"}},
                            "_links": {"webui": "/spaces/PAY/pages/1001"},
                        }
                    ],
                    "_links": {"next": "/api/v2/pages?cursor=p2"},
                },
            )
        if req.url.path == "/api/v2/pages/1001/versions":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {"number": 3, "message": "Approved V3", "author": {"displayName": "Priya"}, "createdAt": "2026-01-01T00:00:00Z"},
                        {"number": 2, "message": "Old V2", "author": {"displayName": "Priya"}, "createdAt": "2025-01-01T00:00:00Z"},
                    ]
                },
            )
        if req.url.path == "/api/v2/pages/1001/attachments":
            return httpx.Response(
                200,
                json={"results": [{"id": "att-1", "title": "spec.pdf", "mediaType": "application/pdf", "fileSize": 1024, "_links": {"download": "/dl/1"}}]},
            )
        return httpx.Response(404)

    conn = ConfluenceConnector(
        "https://mock-confluence.local",
        "fake-token",
        rate_limit_rpm=6000,
        transport=httpx.MockTransport(handler),
    )
    p1 = await conn.discover("PAY")
    assert len(p1.items) == 1 and p1.items[0].external_id == "1001"
    assert p1.next_cursor == "p2"
    assert p1.items[0].is_mock is False

    p2 = await conn.discover("PAY", cursor=p1.next_cursor)
    assert len(p2.items) == 1 and p2.items[0].external_id == "2002"
    assert p2.next_cursor is None

    vers = await conn.list_versions("1001")
    assert [v.version_label for v in vers] == ["v3", "v2"]
    atts = await conn.list_attachments("1001")
    assert atts[0].filename == "spec.pdf"


async def test_jira_v3_changelog_comments_and_links() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/rest/api/3/search":
            return httpx.Response(
                200,
                json={
                    "total": 1,
                    "issues": [
                        {
                            "key": "PAY-900",
                            "fields": {
                                "summary": "Add DLQ replay",
                                "description": "Moves retries to Kafka DLQ.",
                                "issuetype": {"name": "Story"},
                                "status": {"name": "Done"},
                                "labels": ["kafka"],
                                "updated": "2026-12-21T10:00:00Z",
                                "assignee": {"displayName": "Kiran"},
                                "reporter": {"displayName": "Priya"},
                                "issuelinks": [{"outwardIssue": {"key": "PAY-901"}}],
                                "comment": {"comments": [{"author": {"displayName": "Kiran"}, "body": "Shipped hotfix"}]},
                            },
                            "changelog": {
                                "histories": [
                                    {
                                        "created": "2026-12-21T09:00:00Z",
                                        "author": {"displayName": "Kiran"},
                                        "items": [{"field": "status", "fromString": "In Review", "toString": "Done"}],
                                    }
                                ]
                            },
                        }
                    ],
                },
            )
        return httpx.Response(404)

    conn = JiraConnector(
        "https://mock-jira.local",
        "fake-token",
        rate_limit_rpm=6000,
        transport=httpx.MockTransport(handler),
    )
    page = await conn.discover("PAY")
    assert len(page.items) == 1
    item = page.items[0]
    assert item.external_id == "PAY-900"
    assert "In Review -> Done" in item.content_text
    assert "Shipped hotfix" in item.content_text
    assert item.related_external_ids == ["PAY-901"]


async def test_sharepoint_delta_and_403_fail_closed() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if "forbidden" in str(req.url):
            return httpx.Response(403, json={"error": {"code": "accessDenied"}})
        if "permissions" in str(req.url):
            return httpx.Response(
                200,
                json={"value": [{"grantedToV2": {"group": {"displayName": "dept-payments-read"}}}]},
            )
        if "delta" in str(req.url):
            return httpx.Response(
                200,
                json={
                    "value": [
                        {
                            "id": "sp-1",
                            "name": "Spec.docx",
                            "webUrl": "https://sp.local/Spec.docx",
                            "eTag": "abc123456789",
                            "lastModifiedDateTime": "2026-12-23T00:00:00Z",
                            "extractedText": "Draft spec text",
                        }
                    ],
                    "@odata.deltaLink": "https://graph.local/drives/d1/root/delta?token=t2",
                },
            )
        return httpx.Response(404)

    conn = SharePointConnector(
        "https://graph.local",
        "fake-token",
        rate_limit_rpm=6000,
        transport=httpx.MockTransport(handler),
    )
    page = await conn.discover("d1")
    assert page.items[0].acl_principals == ["dept-payments-read"]
    assert page.next_cursor and "token=t2" in page.next_cursor

    with pytest.raises(ConnectorPermissionError):
        await conn.discover("forbidden")


def test_mock_sync_end_to_end_idempotency_and_acl_enforcement() -> None:
    admin = _token()
    conns = client.get("/api/v1/connectors", headers=admin).json()
    by_type = {c["connector_type"]: c for c in conns}

    # Test mock connection explicitly reports source_mode='mock'
    t_res = client.post(f"/api/v1/connectors/{by_type['confluence']['id']}/test", headers=admin)
    assert t_res.status_code == 200
    assert t_res.json()["source_mode"] == "mock"

    # Sync all 3 core repositories into live PostgreSQL
    for ctype in ("confluence", "jira", "sharepoint"):
        sync_res = client.post(
            f"/api/v1/connectors/{by_type[ctype]['id']}/sync?run_now=true",
            headers=admin,
        )
        assert sync_res.status_code == 202, sync_res.text
        data = sync_res.json()
        assert data["source_mode"] == "mock"
        assert data["items_scanned"] >= 3
        if ctype == "sharepoint":
            assert data["acl_denied"] == 1

    # Second incremental sync skips unchanged versions (idempotent!)
    re_sync = client.post(
        f"/api/v1/connectors/{by_type['confluence']['id']}/sync?run_now=true",
        headers=admin,
    )
    assert re_sync.status_code == 202
    assert re_sync.json()["items_changed"] == 0

    # Verify PAYARCH-4120 version history persisted (v3 + v4)
    ver_res = client.get("/api/v1/documents/PAYARCH-4120/versions", headers=admin)
    assert ver_res.status_code == 200
    labels = {v["version_label"] for v in ver_res.json()["versions"]}
    assert {"v3", "v4"}.issubset(labels)

    # Verify ACL enforcement: VIEWER without `treasury-sec-only` CANNOT see or open SP-SEC-HSM-09
    viewer = _token(roles=["VIEWER"], acl_groups=["dept-payments-read"], email="viewer-acl@example-corp.local")
    docs_res = client.get("/api/v1/documents", params={"product_code": "PAY-CORE"}, headers=viewer)
    assert docs_res.status_code == 200
    doc_ids = {d["external_id"] for d in docs_res.json()["items"]}
    assert "PAYARCH-4120" in doc_ids
    assert "SP-SEC-HSM-09" not in doc_ids
    assert docs_res.json()["acl_filtered_count"] >= 1

    denied_res = client.get("/api/v1/documents/SP-SEC-HSM-09/versions", headers=viewer)
    assert denied_res.status_code == 403
