"""DB-persisted global governance & EscalationPolicy settings (closes the final /settings gap)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import AuthUser, get_current_user, require_roles
from app.models import PlatformConfig
from app.modules.audit.router import record_audit

GOVERNANCE_CONFIG_KEY = "governance_policies"

router = APIRouter(prefix="/settings", tags=["settings"])


class GovernancePolicies(BaseModel):
    retention_days: int = Field(default=365, ge=30, le=3650)
    max_rework_loops: int = Field(default=2, ge=0, le=10)
    fail_closed_acl: bool = True
    isolate_untrusted_data: bool = True
    escalate_on_conflicts: int = Field(default=2, ge=1, le=20)
    escalate_on_gaps: int = Field(default=2, ge=1, le=20)
    escalate_below_coverage_pct: float = Field(default=75.0, ge=0.0, le=100.0)
    parallel_stage_steps: bool = False


def load_governance_policies(db: Session) -> GovernancePolicies:
    row = db.get(PlatformConfig, GOVERNANCE_CONFIG_KEY)
    if row is None or not isinstance(row.value, dict):
        return GovernancePolicies()
    try:
        return GovernancePolicies.model_validate(row.value)
    except Exception:
        return GovernancePolicies()


@router.get("/governance")
def get_governance_policies(
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    row = db.get(PlatformConfig, GOVERNANCE_CONFIG_KEY)
    pol = load_governance_policies(db)
    return {
        **pol.model_dump(mode="json"),
        "updated_by": row.updated_by if row else None,
        "updated_at": row.updated_at.isoformat() if row and row.updated_at else None,
    }


@router.put("/governance")
def update_governance_policies(
    payload: GovernancePolicies,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("PLATFORM_ADMIN")),
) -> dict[str, Any]:
    row = db.get(PlatformConfig, GOVERNANCE_CONFIG_KEY)
    now = datetime.now(timezone.utc)
    if row is None:
        row = PlatformConfig(
            config_key=GOVERNANCE_CONFIG_KEY,
            value=payload.model_dump(mode="json"),
            updated_by=user.email,
            updated_at=now,
        )
        db.add(row)
    else:
        row.value = payload.model_dump(mode="json")
        row.updated_by = user.email
        row.updated_at = now
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="settings.governance_updated",
        resource_type="platform_config",
        resource_id=GOVERNANCE_CONFIG_KEY,
        metadata=payload.model_dump(mode="json"),
    )
    db.commit()
    return {
        **payload.model_dump(mode="json"),
        "updated_by": row.updated_by,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }
