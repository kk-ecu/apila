from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _token(roles: list[str] | None = None, acl_groups: list[str] | None = None, email: str = "trace@example-corp.local") -> dict[str, str]:
    body: dict = {"email": email, "display_name": "Trace Tester"}
    if roles is not None:
        body["roles"] = roles
    if acl_groups is not None:
        body["acl_groups"] = acl_groups
    res = client.post("/api/v1/auth/dev-token", json=body)
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_trace_pipeline_lineage_graph_and_hybrid_retrieval() -> None:
    admin = _token()

    # Run APILA Trace indexing + lineage + graph build twice to confirm idempotency
    res1 = client.post("/api/v1/trace/index?product_code=PAY-CORE", headers=admin)
    assert res1.status_code == 200, res1.text
    stats1 = res1.json()
    assert stats1["indexing"]["versions_scanned"] >= 9
    assert stats1["indexing"]["skipped_failed"] >= 1  # SP-SEC-HSM-09 must stay skipped
    assert stats1["lineage"]["versions_classified"] >= 9

    res2 = client.post("/api/v1/trace/index?product_code=PAY-CORE", headers=admin)
    assert res2.status_code == 200
    assert res2.json()["indexing"]["chunks_created"] == 0
    assert res2.json()["lineage"]["edges_created"] == 0

    # Verify PAYARCH-4120 lineage preserves history and flags PAY-482 conflict without override
    lin = client.get("/api/v1/documents/PAYARCH-4120/lineage", headers=admin)
    assert lin.status_code == 200
    ldata = lin.json()
    v4 = next(v for v in ldata["versions"] if v["version_label"] == "v4")
    assert v4["authority_class"] == "current_approved"
    edge_types = {e["relation_type"] for e in ldata["edges"]}
    assert {"supersedes", "conflicts_with", "implements", "revision_of"}.issubset(edge_types)

    # Verify Jira PAY-482 is classified implemented_undocumented (NOT current_approved!)
    jlin = client.get("/api/v1/documents/PAY-482/lineage", headers=admin)
    assert jlin.status_code == 200
    assert jlin.json()["versions"][0]["authority_class"] == "implemented_undocumented"

    # Verify Draft SP-INT-2026-02 is flagged unresolved_contradiction
    slin = client.get("/api/v1/documents/SP-INT-2026-02/lineage", headers=admin)
    assert slin.status_code == 200
    assert slin.json()["versions"][0]["authority_class"] == "unresolved_contradiction"

    # Verify version compare diff endpoint (V3 SharePoint vs V4 Confluence)
    v3_id = client.get("/api/v1/documents/SP-ARCH-2023/versions", headers=admin).json()["versions"][0]["id"]
    diff = client.get(f"/api/v1/versions/compare?left={v3_id}&right={v4['id']}", headers=admin)
    assert diff.status_code == 200
    diff_text = "\n".join(diff.json()["unified_diff"])
    assert "RabbitMQ" in diff_text and "Kafka" in diff_text

    # Verify relational knowledge graph populated
    graph = client.get("/api/v1/products/PAY-CORE/graph", headers=admin)
    assert graph.status_code == 200
    gdata = graph.json()
    keys = {e["canonical_key"] for e in gdata["entities"]}
    assert {"clearing-gateway", "kafka-clearing-tx", "idempotency-ledger", "post-v2-settle-sync", "nfr-04", "adr-014"}.issubset(keys)
    assert len(gdata["relationships"]) >= 8

    # Verify hybrid retrieval ranks current_approved Kafka V4 above historical docs
    search = client.get(
        "/api/v1/evidence/search?q=Kafka+idempotency+48+hours&product_code=PAY-CORE&include_historical=false",
        headers=admin,
    )
    assert search.status_code == 200
    items = search.json()["items"]
    assert len(items) > 0
    assert all(it["authority_class"] != "historical" for it in items)
    assert items[0]["external_id"] == "PAYARCH-4120"
    assert items[0]["version_label"] == "v4"

    # Verify conflicting claims appear together when querying /v2/settle/sync
    sync_search = client.get(
        "/api/v1/evidence/search?q=settle+sync+decommissioned&product_code=PAY-CORE",
        headers=admin,
    )
    assert sync_search.status_code == 200
    ext_ids = {it["external_id"] for it in sync_search.json()["items"]}
    assert "SP-INT-2026-02" in ext_ids

    # Verify ACL isolation: VIEWER without `treasury-sec-only` gets ZERO restricted docs
    viewer = _token(roles=["VIEWER"], acl_groups=["dept-payments-read"], email="viewer-trace@example-corp.local")
    sec_search = client.get("/api/v1/evidence/search?q=HSM+key+rotation&product_code=PAY-CORE", headers=viewer)
    assert sec_search.status_code == 200
    assert all(it["external_id"] != "SP-SEC-HSM-09" for it in sec_search.json()["items"])
    # Also verify viewer cannot read restricted document lineage directly
    assert client.get("/api/v1/documents/SP-SEC-HSM-09/lineage", headers=viewer).status_code == 403
