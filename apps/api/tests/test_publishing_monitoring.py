from fastapi.testclient import TestClient

from app.core.db import SessionLocal
from app.main import app
from app.models import QualityEvaluation, ResearchRun

client = TestClient(app)


def _token(roles: list[str] | None = None, email: str = "pub@example-corp.local") -> dict[str, str]:
    body: dict = {"email": email, "display_name": "Publisher Tester"}
    if roles is not None:
        body["roles"] = roles
    res = client.post("/api/v1/auth/dev-token", json=body)
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_governed_publisher_draft_vs_authoritative_gate_lock_and_rbac() -> None:
    admin = _token()
    researcher = _token(roles=["RESEARCHER"], email="res-pub@example-corp.local")
    approver = _token(roles=["PUBLICATION_APPROVER"], email="approver@example-corp.local")

    # Build a PAY-CORE run + dossier (has 2 failed critical quality gates)
    run_code = client.post(
        "/api/v1/runs",
        headers=admin,
        json={"product_code": "PAY-CORE", "operating_mode": "governed_autonomous_publishing"},
    ).json()["run_code"]
    client.post(f"/api/v1/runs/{run_code}/execute", headers=admin)
    dossier_id = client.post(f"/api/v1/dossiers/generate?run_code={run_code}", headers=admin).json()["id"]

    # 1. Draft space auto-publishes deterministically
    draft_pub = client.post(
        "/api/v1/publications",
        headers=researcher,
        json={
            "dossier_id": dossier_id,
            "target_space_key": "APILA-DRAFTS",
            "target_tier": "draft_space",
            "target_page_title": "[DRAFT] PAY-CORE vNext",
        },
    )
    assert draft_pub.status_code == 201, draft_pub.text
    assert draft_pub.json()["status"] == "published"
    assert "APILA-DRAFTS" in draft_pub.json()["published_url"]

    # 2. Authoritative space is BLOCKED deterministically when gates failed
    blocked = client.post(
        "/api/v1/publications",
        headers=researcher,
        json={
            "dossier_id": dossier_id,
            "target_space_key": "PAYARCH",
            "target_tier": "authoritative_space",
            "target_page_title": "PAY-CORE Architecture (Authoritative)",
        },
    )
    assert blocked.status_code == 201
    assert blocked.json()["status"] == "blocked_by_gate"
    blocked_id = blocked.json()["id"]

    # Even PUBLICATION_APPROVER CANNOT bypass failed critical gates (409 Conflict!)
    bypass = client.post(f"/api/v1/publications/{blocked_id}/approve", headers=approver, json={"comment": "Force it"})
    assert bypass.status_code == 409

    # Diff preview works
    diff = client.get(f"/api/v1/publications/{blocked_id}/diff", headers=admin)
    assert diff.status_code == 200
    assert "PAY-CORE" in diff.json()["proposed_excerpt"]

    # 3. Clean run passing all critical gates -> requires PUBLICATION_APPROVER
    clean_run_code = client.post(
        "/api/v1/runs",
        headers=admin,
        json={"product_code": "LEDGER-X", "operating_mode": "governed_autonomous_publishing"},
    ).json()["run_code"]
    clean_dossier_id = client.post(f"/api/v1/dossiers/generate?run_code={clean_run_code}", headers=admin).json()["id"]

    db = SessionLocal()
    try:
        from sqlalchemy import select

        r = db.scalar(select(ResearchRun).where(ResearchRun.run_code == clean_run_code))
        db.add(
            QualityEvaluation(
                run_id=r.id,
                profile_name="default",
                weights_snapshot={"evidence_traceability": 100},
                dimension_scores={"evidence_traceability": 94.0},
                weighted_score=94.0,
                gates_passed=True,
                critical_defects=0,
                limitations_note="Test clean evaluation",
            )
        )
        db.commit()
    finally:
        db.close()

    req_ok = client.post(
        "/api/v1/publications",
        headers=researcher,
        json={
            "dossier_id": clean_dossier_id,
            "target_space_key": "FINOPS",
            "target_tier": "authoritative_space",
            "target_page_title": "LEDGER-X Baseline",
        },
    )
    assert req_ok.status_code == 201
    assert req_ok.json()["status"] == "pending_approval"
    ok_id = req_ok.json()["id"]

    # RESEARCHER cannot self-approve (403)
    assert client.post(f"/api/v1/publications/{ok_id}/approve", headers=researcher, json={}).status_code == 403

    # PUBLICATION_APPROVER succeeds & publishes
    approved = client.post(f"/api/v1/publications/{ok_id}/approve", headers=approver, json={"comment": "Verified"})
    assert approved.status_code == 200
    assert approved.json()["status"] == "published"
    assert approved.json()["confluence_version"] == 1


def test_continuous_product_intelligence_drift_monitor() -> None:
    headers = _token(roles=["RESEARCHER"], email="mon@example-corp.local")

    # Trivial typo edit -> no-action
    trivial = client.post(
        "/api/v1/monitoring/events",
        headers=headers,
        json={"product_code": "PAY-CORE", "event_type": "page_updated", "summary": "Fixed minor typo and spelling in FAQ"},
    )
    assert trivial.status_code == 201
    assert trivial.json()["material_impact"] is False
    assert trivial.json()["triggered_run_code"] is None

    # Material drift event -> maps affected components & triggers delta run
    material = client.post(
        "/api/v1/monitoring/events",
        headers=headers,
        json={
            "product_code": "PAY-CORE",
            "event_type": "issue_changed",
            "summary": "PAY-999 changed Kafka idempotency retention timeout on settlement API",
        },
    )
    assert material.status_code == 201
    data = material.json()
    assert data["material_impact"] is True
    assert len(data["affected_components"]) >= 1
    assert data["triggered_run_code"].startswith("run-delta-")

    listing = client.get("/api/v1/monitoring/changes", headers=headers).json()
    assert len(listing) >= 2
