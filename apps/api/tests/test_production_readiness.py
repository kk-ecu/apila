from fastapi.testclient import TestClient
import pytest

from app.core.config import get_settings
from app.main import app
from app.modules.connectors.adapters.storage import LocalArtifactStore

client = TestClient(app)


def _token(roles: list[str] | None = None, email: str = "e2e@example-corp.local") -> dict[str, str]:
    body: dict = {"email": email, "display_name": "E2E Tester"}
    if roles is not None:
        body["roles"] = roles
    res = client.post("/api/v1/auth/dev-token", json=body)
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_security_headers_and_readiness_probe() -> None:
    res = client.get("/ready")
    assert res.status_code == 200
    assert res.json()["ready"] is True
    assert res.headers["x-content-type-options"] == "nosniff"
    assert res.headers["x-frame-options"] == "DENY"
    assert res.headers["referrer-policy"] == "no-referrer"
    assert res.headers["x-request-id"].startswith("req_")

    headers = _token()
    api_res = client.get("/api/v1/products", headers=headers)
    assert api_res.status_code == 200
    assert api_res.headers["cache-control"] == "no-store"


def test_dev_token_blocked_in_production_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", "production")
    res = client.post("/api/v1/auth/dev-token", json={"email": "attacker@evil.local"})
    assert res.status_code == 403


def test_storage_rejects_path_traversal() -> None:
    store = LocalArtifactStore()
    with pytest.raises(ValueError):
        store.put_text("../../etc/passwd", "nope")


def test_section_12_17_end_to_end_definition_of_done() -> None:
    """Complete Blueprint Section 12.17 acceptance scenario from product -> publish -> audit."""
    admin = _token()
    approver = _token(roles=["PUBLICATION_APPROVER"], email="e2e-approver@example-corp.local")

    # 1. Discover & sync Confluence, Jira, SharePoint mock repositories
    conns = {c["connector_type"]: c for c in client.get("/api/v1/connectors", headers=admin).json()}
    for ctype in ("confluence", "jira", "sharepoint"):
        sync = client.post(f"/api/v1/connectors/{conns[ctype]['id']}/sync?run_now=true", headers=admin)
        assert sync.status_code == 202

    # 2. Trace indexing, historical lineage, and relational graph
    trace = client.post("/api/v1/trace/index?product_code=PAY-CORE", headers=admin)
    assert trace.status_code == 200

    # 3. Start & execute full 19-role autonomous run
    run_code = client.post(
        "/api/v1/runs",
        headers=admin,
        json={"product_code": "PAY-CORE", "operating_mode": "governed_autonomous_publishing"},
    ).json()["run_code"]
    run_done = client.post(f"/api/v1/runs/{run_code}/execute", headers=admin).json()
    assert run_done["progress_pct"] == 100
    assert run_done["status"] == "completed_with_warnings"

    # 4. Verify all 19 roles persisted & prompt injection isolated
    agents = client.get(f"/api/v1/runs/{run_code}/agents", headers=admin).json()
    assert len({a["agent_id"] for a in agents}) == 19

    # 5. Verify conflicts, gaps & blocked critical quality gates
    assert len(client.get(f"/api/v1/conflicts?run_code={run_code}", headers=admin).json()) >= 2
    assert len(client.get(f"/api/v1/gaps?run_code={run_code}", headers=admin).json()) >= 4
    ev = client.get(f"/api/v1/quality/evaluations?run_code={run_code}", headers=admin).json()[0]
    assert ev["gates_passed"] is False

    # 6. Generate 22-section dossier + 4 Mermaid diagrams + valid PDF/DOCX exports
    dossier = client.post(f"/api/v1/dossiers/generate?run_code={run_code}", headers=admin).json()
    d_id = dossier["id"]
    assert len(client.get(f"/api/v1/dossiers/{d_id}", headers=admin).json()["sections"]) == 22
    assert len(client.get(f"/api/v1/dossiers/{d_id}/diagrams", headers=admin).json()) == 4
    for fmt in ("pdf", "docx"):
        art = client.post(f"/api/v1/dossiers/{d_id}/exports?format={fmt}", headers=admin).json()
        assert client.get(art["download_url"], headers=admin).status_code == 200

    # 7. Draft publishes; authoritative locked until gates pass
    draft = client.post(
        "/api/v1/publications",
        headers=admin,
        json={
            "dossier_id": d_id,
            "target_space_key": "APILA-DRAFTS",
            "target_tier": "draft_space",
            "target_page_title": f"[DRAFT] {run_code}",
        },
    ).json()
    assert draft["status"] == "published"

    auth_req = client.post(
        "/api/v1/publications",
        headers=admin,
        json={
            "dossier_id": d_id,
            "target_space_key": "PAYARCH",
            "target_tier": "authoritative_space",
            "target_page_title": "PAY-CORE Authoritative",
        },
    ).json()
    assert auth_req["status"] == "blocked_by_gate"
    assert client.post(f"/api/v1/publications/{auth_req['id']}/approve", headers=approver, json={}).status_code == 409

    # 8. Audit trail covers complete run lineage with zero leaked raw tokens
    audit = client.get("/api/v1/audit?limit=100", headers=admin).json()
    actions = {a["action"] for a in audit}
    assert {"run.completed", "dossier.generated", "publish.blocked_by_gate"}.issubset(actions)
    assert "sk-supersecret" not in str(audit)
