import json

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def _token(email: str = "studio@example-corp.local") -> dict[str, str]:
    res = client.post("/api/v1/auth/dev-token", json={"email": email, "display_name": "Studio Tester"})
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_22_section_dossier_diagrams_regen_and_all_exports() -> None:
    headers = _token()
    run_code = client.post(
        "/api/v1/runs",
        headers=headers,
        json={"product_code": "PAY-CORE", "operating_mode": "governed_autonomous_publishing"},
    ).json()["run_code"]
    client.post(f"/api/v1/runs/{run_code}/execute", headers=headers)

    gen = client.post(f"/api/v1/dossiers/generate?run_code={run_code}", headers=headers)
    assert gen.status_code == 201, gen.text
    dossier_id = gen.json()["id"]
    manifest = gen.json()["evidence_manifest"]
    assert manifest["source_mode"] == "mock"
    assert manifest["manifest_hash"].startswith("sha256:")
    assert manifest["gates_passed"] is False

    # Verify all 22 sections persisted
    detail = client.get(f"/api/v1/dossiers/{dossier_id}", headers=headers)
    assert detail.status_code == 200
    sections = detail.json()["sections"]
    assert len(sections) == 22
    assert "BLOCKED" in sections[0]["content_markdown"]
    assert "F-001" in sections[0]["cited_finding_codes"]

    # Verify 4 validated Mermaid diagrams
    diags = client.get(f"/api/v1/dossiers/{dossier_id}/diagrams", headers=headers).json()
    assert len(diags) == 4
    assert all(d["validation_status"] == "valid" for d in diags)

    # Verify targeted single-section regeneration increments ONLY §10
    regen = client.post(f"/api/v1/dossiers/{dossier_id}/sections/10/regenerate", headers=headers)
    assert regen.status_code == 200
    assert regen.json()["regeneration_count"] == 1
    sec1 = client.get(f"/api/v1/dossiers/{dossier_id}/sections/1", headers=headers).json()
    assert sec1["regeneration_count"] == 0

    # Verify all 5 export formats generate real valid files and download cleanly
    expected_checks = {
        "markdown": lambda b: b"# PAY-CORE" in b and b"```mermaid" in b,
        "html": lambda b: b.startswith(b"<!DOCTYPE html>") and b"PAY-CORE" in b,
        "docx": lambda b: b.startswith(b"PK\x03\x04"),
        "pdf": lambda b: b.startswith(b"%PDF-"),
        "diagram_bundle": lambda b: len(json.loads(b.decode("utf-8"))["diagrams"]) == 4,
    }
    for fmt, check in expected_checks.items():
        exp = client.post(f"/api/v1/dossiers/{dossier_id}/exports?format={fmt}", headers=headers)
        assert exp.status_code == 201, exp.text
        meta = exp.json()
        assert meta["content_hash"].startswith("sha256:")
        assert meta["byte_size"] > 100
        dl = client.get(meta["download_url"], headers=headers)
        assert dl.status_code == 200
        assert check(dl.content), f"Export validation failed for {fmt}"
