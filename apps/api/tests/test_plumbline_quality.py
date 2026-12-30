from fastapi.testclient import TestClient

from app.core.db import SessionLocal
from app.main import app
from app.models import Finding, ResearchRun
from app.modules.plumbline.engine import evaluate_run_quality

client = TestClient(app)


def _token(roles: list[str] | None = None, email: str = "plumb@example-corp.local") -> dict[str, str]:
    body: dict = {"email": email, "display_name": "Plumbline Tester"}
    if roles is not None:
        body["roles"] = roles
    res = client.post("/api/v1/auth/dev-token", json=body)
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_plumbline_run_conflicts_gaps_scoring_and_decision_rbac() -> None:
    admin = _token()
    run_code = client.post(
        "/api/v1/runs",
        headers=admin,
        json={"product_code": "PAY-CORE", "operating_mode": "governed_autonomous_publishing"},
    ).json()["run_code"]
    client.post(f"/api/v1/runs/{run_code}/execute", headers=admin)

    # Conflicts preserved without silent overwrite
    conflicts = client.get(f"/api/v1/conflicts?run_code={run_code}", headers=admin).json()
    assert len(conflicts) >= 2
    assert any(c["severity"] == "critical" for c in conflicts)

    # Gaps persisted with typed Bridge Gap proposals (evidence-backed vs recommendation)
    gaps = client.get(f"/api/v1/gaps?run_code={run_code}", headers=admin).json()
    assert len(gaps) >= 4
    kinds = {p["kind"] for g in gaps for p in g["proposals"]}
    assert {"evidence_backed_conclusion", "recommendation"}.issubset(kinds)

    # Quality evaluation: high weighted score must NOT override failed critical gates
    evals = client.get(f"/api/v1/quality/evaluations?run_code={run_code}", headers=admin).json()
    assert len(evals) >= 1
    ev = evals[0]
    assert ev["weighted_score"] >= 70.0
    assert ev["gates_passed"] is False
    assert ev["critical_defects"] >= 2
    assert "does not certify 100%" in ev["limitations_note"]
    failed_keys = {g["gate_key"] for g in ev["gates"] if not g["passed"]}
    assert "no_unsupported_critical_claims" in failed_keys
    assert "citations_accessible" in failed_keys

    # RBAC check: VIEWER blocked from resolving conflicts or updating gap status
    viewer = _token(roles=["VIEWER"], email="viewer-plumb@example-corp.local")
    assert (
        client.post(
            f"/api/v1/conflicts/{conflicts[0]['id']}/decision",
            headers=viewer,
            json={"status": "acknowledged"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/v1/gaps/{gaps[0]['id']}/status",
            headers=viewer,
            json={"status": "accepted"},
        ).status_code
        == 403
    )

    # ARCHITECT_REVIEWER can acknowledge conflict & accept gap proposal (audited)
    arch = _token(roles=["ARCHITECT_REVIEWER"], email="arch-plumb@example-corp.local")
    c_dec = client.post(
        f"/api/v1/conflicts/{conflicts[0]['id']}/decision",
        headers=arch,
        json={"status": "acknowledged", "resolution_note": "Reviewing in Architecture Board"},
    )
    assert c_dec.status_code == 200 and c_dec.json()["status"] == "acknowledged"
    g_dec = client.post(
        f"/api/v1/gaps/{gaps[0]['id']}/status",
        headers=arch,
        json={"status": "accepted"},
    )
    assert g_dec.status_code == 200 and g_dec.json()["status"] == "accepted"


def test_plumbline_failure_simulations_broken_link_invented_entity_leak_and_unlabelled_inference() -> None:
    admin = _token()
    run_code = client.post(
        "/api/v1/runs",
        headers=admin,
        json={"product_code": "PAY-CORE", "operating_mode": "autonomous_research"},
    ).json()["run_code"]
    client.post(f"/api/v1/runs/{run_code}/execute", headers=admin)

    db = SessionLocal()
    try:
        from sqlalchemy import select

        run = db.scalar(select(ResearchRun).where(ResearchRun.run_code == run_code))
        assert run is not None

        # Inject an unlabelled inference finding to verify gate catches it
        db.add(
            Finding(
                finding_code="F-999",
                run_id=run.id,
                product_id=run.product_id,
                component_name="Test Probe",
                category="ops",
                claim="Service probably restarts nightly without explicit tag.",
                is_material=False,
                evidence_status="inferred",
                validity="unknown",
                confidence=0.3,
                created_by_agent="researcher_agent",
            )
        )
        db.commit()

        _, gates = evaluate_run_quality(
            db,
            run,
            broken_citation_urls=["https://example-corp.atlassian.net/wiki/broken-404"],
            invented_entities=["POST /v9/ghost-endpoint"],
            restricted_leak_tokens=["Kafka"],  # simulates leaked token check matching claim text
        )
        by_key = {g.gate_key: g for g in gates}
        assert by_key["citations_accessible"].passed is False
        assert by_key["no_invented_entities"].passed is False
        assert by_key["no_restricted_leakage"].passed is False
        assert by_key["explicit_inference_labels"].passed is False
    finally:
        db.close()
