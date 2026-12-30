import uuid

from fastapi.testclient import TestClient

from app.core.security import redact_secrets
from app.main import app


client = TestClient(app)


def _token(roles: list[str] | None = None, email: str = "tester@example-corp.local") -> dict[str, str]:
    body = {"email": email, "display_name": "Test User"}
    if roles is not None:
        body["roles"] = roles
    res = client.post("/api/v1/auth/dev-token", json=body)
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_health_reports_postgres_and_redis_up() -> None:
    res = client.get("/health")
    assert res.status_code == 200
    data = res.json()
    assert data["service"] == "apila-api"
    assert data["dependencies"]["postgres"] == "up"
    assert data["dependencies"]["redis"] == "up"
    assert data["source_mode"] == "mock"


def test_unauthenticated_requests_rejected() -> None:
    assert client.get("/api/v1/products").status_code == 401
    assert client.get("/api/v1/dashboard/overview").status_code == 401
    assert client.get("/api/v1/agents").status_code == 401


def test_rbac_blocks_viewer_mutations() -> None:
    viewer_headers = _token(roles=["VIEWER"], email="viewer@example-corp.local")
    assert client.get("/api/v1/products", headers=viewer_headers).status_code == 200
    assert (
        client.post(
            "/api/v1/products",
            headers=viewer_headers,
            json={"code": "NO-ACCESS", "name": "Blocked Product"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/connectors",
            headers=viewer_headers,
            json={"name": "Blocked", "connector_type": "jira"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/runs",
            headers=viewer_headers,
            json={"product_code": "PAY-CORE"},
        ).status_code
        == 403
    )


def test_secret_redaction_and_raw_secret_rejection() -> None:
    cleaned = redact_secrets(
        {
            "authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.secret.sig",
            "note": "api_key=sk-supersecret12345 in logs",
            "nested": {"token": "abc", "safe": "ok"},
        }
    )
    assert cleaned["authorization"] == "[REDACTED]"
    assert "[REDACTED]" in cleaned["note"]
    assert "sk-supersecret12345" not in cleaned["note"]
    assert cleaned["nested"]["token"] == "[REDACTED]"
    assert cleaned["nested"]["safe"] == "ok"

    admin = _token()
    bad_conn = client.post(
        "/api/v1/connectors",
        headers=admin,
        json={
            "name": f"Bad Secret Conn {uuid.uuid4().hex[:6]}",
            "connector_type": "confluence",
            "secret_ref": "raw-plaintext-token-123",
            "is_mock": True,
        },
    )
    assert bad_conn.status_code == 400


def test_agents_registry_has_19_hybrid_roles() -> None:
    headers = _token()
    res = client.get("/api/v1/agents", headers=headers)
    assert res.status_code == 200
    agents = res.json()
    assert len(agents) == 19
    kinds = {a["execution_kind"] for a in agents}
    assert {"deterministic", "hybrid", "llm", "service"}.issubset(kinds)


def test_quality_profile_weight_validation() -> None:
    admin = _token()
    bad = client.put(
        "/api/v1/quality/profiles/default",
        headers=admin,
        json={"dimensions": {"a": {"label": "A", "weight": 60, "threshold": 80}}},
    )
    assert bad.status_code == 400
    assert "100%" in bad.json()["detail"]


def test_product_crud_and_run_lifecycle_with_sse() -> None:
    headers = _token()
    code = f"TST-{uuid.uuid4().hex[:5].upper()}"
    created = client.post(
        "/api/v1/products",
        headers=headers,
        json={"code": code, "name": "Test Settlement Service", "is_mock": True},
    )
    assert created.status_code == 201, created.text
    prod_id = created.json()["id"]

    fetched = client.get(f"/api/v1/products/{prod_id}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["code"] == code

    # Start run -> verify checkpoint -> pause -> resume -> cancel
    run_res = client.post(
        "/api/v1/runs",
        headers=headers,
        json={"product_code": code, "operating_mode": "autonomous_research"},
    )
    assert run_res.status_code == 201, run_res.text
    run_code = run_res.json()["run_code"]
    assert run_res.json()["status"] == "running"

    cps = client.get(f"/api/v1/runs/{run_code}/checkpoints", headers=headers)
    assert cps.status_code == 200
    assert len(cps.json()) == 1
    assert cps.json()[0]["stage_name"] == "init_run"

    paused = client.post(f"/api/v1/runs/{run_code}/pause", headers=headers)
    assert paused.status_code == 200
    assert paused.json()["status"] == "paused"

    resumed = client.post(
        f"/api/v1/runs/{run_code}/resume",
        headers=headers,
        json={"cost_usd_budget": 10.0},
    )
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "running"
    assert resumed.json()["cost_usd_budget"] == 10.0

    # Verify SSE stream emits run.status event cleanly
    with client.stream("GET", f"/api/v1/runs/{run_code}/events?max_events=1", headers=headers) as stream:
        assert stream.status_code == 200
        assert "text/event-stream" in stream.headers["content-type"]
        body = "".join(stream.iter_text())
        assert "event: run.status" in body
        assert run_code in body

    cancelled = client.post(f"/api/v1/runs/{run_code}/cancel", headers=headers)
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    # Verify append-only audit log captured lifecycle events
    audit = client.get("/api/v1/audit?limit=50", headers=headers)
    assert audit.status_code == 200
    actions = {a["action"] for a in audit.json()}
    assert {"product.created", "run.started", "run.paused", "run.resumed", "run.cancelled"}.issubset(actions)


def test_dashboard_overview_and_openapi_schema() -> None:
    headers = _token()
    ov = client.get("/api/v1/dashboard/overview", headers=headers)
    assert ov.status_code == 200
    data = ov.json()
    assert data["agents_enabled"] == 19
    assert data["total_products"] >= 4
    assert data["source_mode"] == "mock"

    spec = client.get("/openapi.json")
    assert spec.status_code == 200
    paths = spec.json()["paths"]
    assert "/api/v1/runs/{run_ref}/events" in paths
    assert "/api/v1/products" in paths
