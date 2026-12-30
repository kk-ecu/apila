from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import AuthUser, get_current_user, require_roles
from app.models import (
    Diagram,
    Dossier,
    DossierSection,
    ExportArtifact,
    ResearchRun,
)
from app.modules.audit.router import record_audit
from app.modules.connectors.adapters.storage import get_artifact_store
from app.modules.studio.engine import (
    generate_dossier_for_run,
    regenerate_single_section,
    render_export_artifact,
)

router = APIRouter(tags=["studio"])

_MEDIA_TYPES = {
    "markdown": "text/markdown; charset=utf-8",
    "html": "text/html; charset=utf-8",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
    "diagram_bundle": "application/json",
}


@router.post("/dossiers/generate", status_code=status.HTTP_201_CREATED)
def generate_dossier(
    run_code: str = Query(...),
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("RESEARCHER")),
) -> dict[str, Any]:
    run = db.scalar(select(ResearchRun).where(ResearchRun.run_code == run_code))
    if not run:
        raise HTTPException(status_code=404, detail=f"Run '{run_code}' not found.")
    dossier = generate_dossier_for_run(db, run)
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="dossier.generated",
        resource_type="dossier",
        resource_id=str(dossier.id),
        run_id=run.id,
        metadata={"version_number": dossier.version_number, "is_mock": dossier.is_mock_data},
    )
    db.commit()
    return {
        "id": str(dossier.id),
        "title": dossier.title,
        "version_number": dossier.version_number,
        "status": dossier.status,
        "is_mock_data": dossier.is_mock_data,
        "evidence_manifest": dossier.evidence_manifest,
    }


@router.get("/dossiers")
def list_dossiers(
    product_code: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> list[dict[str, Any]]:
    stmt = select(Dossier).order_by(desc(Dossier.generated_at))
    if product_code:
        from app.models import Product
        prod = db.scalar(select(Product).where(Product.code == product_code.upper()))
        if not prod:
            return []
        stmt = stmt.where(Dossier.product_id == prod.id)
    rows = db.scalars(stmt.limit(limit)).all()
    from app.models import Product
    out = []
    for d in rows:
        prod = db.get(Product, d.product_id)
        run = db.get(ResearchRun, d.run_id)
        out.append(
            {
                "id": str(d.id),
                "run_id": str(d.run_id),
                "run_code": run.run_code if run else None,
                "product_code": prod.code if prod else None,
                "version_number": d.version_number,
                "title": d.title,
                "status": d.status,
                "is_mock_data": d.is_mock_data,
                "manifest_hash": (d.evidence_manifest or {}).get("manifest_hash"),
                "generated_at": d.generated_at.isoformat(),
            }
        )
    return out


@router.get("/dossiers/{dossier_id}")
def get_dossier(
    dossier_id: str,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    d = db.get(Dossier, uuid.UUID(dossier_id))
    if not d:
        raise HTTPException(status_code=404, detail="Dossier not found.")
    from app.models import Product
    prod = db.get(Product, d.product_id)
    run = db.get(ResearchRun, d.run_id)
    secs = db.scalars(
        select(DossierSection)
        .where(DossierSection.dossier_id == d.id)
        .order_by(DossierSection.section_number)
    ).all()
    return {
        "id": str(d.id),
        "title": d.title,
        "product_code": prod.code if prod else None,
        "run_code": run.run_code if run else None,
        "version_number": d.version_number,
        "status": d.status,
        "is_mock_data": d.is_mock_data,
        "evidence_manifest": d.evidence_manifest,
        "sections": [
            {
                "section_number": s.section_number,
                "title": s.title,
                "cited_finding_codes": s.cited_finding_codes,
                "regeneration_count": s.regeneration_count,
                "content_markdown": s.content_markdown,
            }
            for s in secs
        ],
    }


@router.get("/dossiers/{dossier_id}/sections/{section_number}")
def get_section(
    dossier_id: str,
    section_number: int,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    sec = db.scalar(
        select(DossierSection).where(
            DossierSection.dossier_id == uuid.UUID(dossier_id),
            DossierSection.section_number == section_number,
        )
    )
    if not sec:
        raise HTTPException(status_code=404, detail="Section not found.")
    return {
        "section_number": sec.section_number,
        "title": sec.title,
        "content_markdown": sec.content_markdown,
        "cited_finding_codes": sec.cited_finding_codes,
        "regeneration_count": sec.regeneration_count,
    }


@router.post("/dossiers/{dossier_id}/sections/{section_number}/regenerate")
def regenerate_section(
    dossier_id: str,
    section_number: int,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("RESEARCHER")),
) -> dict[str, Any]:
    d = db.get(Dossier, uuid.UUID(dossier_id))
    if not d:
        raise HTTPException(status_code=404, detail="Dossier not found.")
    sec = regenerate_single_section(db, d, section_number)
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="dossier.section_regenerated",
        resource_type="dossier_section",
        resource_id=f"{dossier_id}#s{section_number}",
        run_id=d.run_id,
        metadata={"regeneration_count": sec.regeneration_count},
    )
    db.commit()
    return {
        "section_number": sec.section_number,
        "title": sec.title,
        "regeneration_count": sec.regeneration_count,
        "content_markdown": sec.content_markdown,
    }


@router.get("/dossiers/{dossier_id}/diagrams")
def list_diagrams(
    dossier_id: str,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> list[dict[str, Any]]:
    rows = db.scalars(select(Diagram).where(Diagram.dossier_id == uuid.UUID(dossier_id))).all()
    return [
        {
            "key": r.diagram_key,
            "title": r.title,
            "diagram_type": r.diagram_type,
            "engine": r.engine,
            "validation_status": r.validation_status,
            "source_finding_codes": r.source_finding_codes,
            "source_code": r.source_code,
        }
        for r in rows
    ]


@router.post("/dossiers/{dossier_id}/exports", status_code=status.HTTP_201_CREATED)
def create_export(
    dossier_id: str,
    format: str = Query(..., description="html | pdf | docx | markdown | diagram_bundle"),
    db: Session = Depends(get_db),
    user: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    d = db.get(Dossier, uuid.UUID(dossier_id))
    if not d:
        raise HTTPException(status_code=404, detail="Dossier not found.")
    try:
        art = render_export_artifact(db, d, format)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="dossier.exported",
        resource_type="export_artifact",
        resource_id=str(art.id),
        run_id=d.run_id,
        metadata={"format": format, "byte_size": art.byte_size},
    )
    db.commit()
    return {
        "id": str(art.id),
        "format": art.format,
        "content_hash": art.content_hash,
        "byte_size": art.byte_size,
        "download_url": f"/api/v1/exports/{art.id}/download",
    }


@router.get("/exports/{export_id}/download")
def download_export(
    export_id: str,
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
):
    from pathlib import Path as _Path
    from fastapi.responses import Response as _Response

    art = db.get(ExportArtifact, uuid.UUID(export_id))
    if not art:
        raise HTTPException(status_code=404, detail="Export artifact not found.")
    store = get_artifact_store()
    if not store.exists(art.object_key):
        raise HTTPException(status_code=404, detail="Stored export file missing.")
    data = store.get_bytes(art.object_key)
    filename = _Path(art.object_key).name
    return _Response(
        content=data,
        media_type=_MEDIA_TYPES.get(art.format, "application/octet-stream"),
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
