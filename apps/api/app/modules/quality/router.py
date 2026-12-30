from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
import yaml

from app.core.config import get_settings
from app.core.db import get_db
from app.core.security import AuthUser, get_current_user, require_roles
from app.models import QualityProfile
from app.modules.audit.router import record_audit

router = APIRouter(prefix="/quality", tags=["quality"])


class ProfileUpdate(BaseModel):
    description: str | None = None
    dimensions: dict[str, dict[str, Any]]
    mandatory_gates: list[dict[str, Any]] | None = None


def sync_quality_profiles_from_yaml(db: Session, path: Path | None = None) -> int:
    cfg_path = path or (get_settings().config_dir / "quality_weights.yaml")
    data = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    count = 0
    for name, prof in data.get("profiles", {}).items():
        if db.get(QualityProfile, name) is None:
            db.add(
                QualityProfile(
                    name=name,
                    description=prof.get("description", ""),
                    dimensions=prof["dimensions"],
                    mandatory_gates=prof.get("mandatory_gates", []),
                )
            )
            count += 1
    db.commit()
    return count


@router.get("/profiles")
def list_profiles(
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> list[dict[str, Any]]:
    rows = db.scalars(select(QualityProfile).order_by(QualityProfile.name)).all()
    return [
        {
            "name": p.name,
            "description": p.description,
            "dimensions": p.dimensions,
            "mandatory_gates": p.mandatory_gates,
            "updated_at": p.updated_at.isoformat() if p.updated_at else None,
        }
        for p in rows
    ]


@router.put("/profiles/{name}")
def update_profile(
    name: str,
    payload: ProfileUpdate,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("PLATFORM_ADMIN")),
) -> dict[str, Any]:
    total_weight = sum(int(d.get("weight", 0)) for d in payload.dimensions.values())
    if total_weight != 100:
        raise HTTPException(
            status_code=400,
            detail=f"Dimension weights must sum to exactly 100% (got {total_weight}%).",
        )
    prof = db.get(QualityProfile, name)
    if prof is None:
        prof = QualityProfile(
            name=name,
            description=payload.description or "",
            dimensions=payload.dimensions,
            mandatory_gates=payload.mandatory_gates or [],
        )
        db.add(prof)
    else:
        if payload.description is not None:
            prof.description = payload.description
        prof.dimensions = payload.dimensions
        if payload.mandatory_gates is not None:
            prof.mandatory_gates = payload.mandatory_gates
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="quality_profile.updated",
        resource_type="quality_profile",
        resource_id=name,
        metadata={"total_weight": total_weight},
    )
    db.commit()
    db.refresh(prof)
    return {"name": prof.name, "total_weight": total_weight, "status": "saved"}
