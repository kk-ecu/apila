from datetime import datetime, timezone
from typing import Any
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import AuthUser, get_current_user, require_roles
from app.models import Connector, SyncJob
from app.modules.audit.router import record_audit

router = APIRouter(tags=["connectors"])


class ConnectorCreate(BaseModel):
    name: str
    connector_type: str
    base_url: str | None = None
    secret_ref: str | None = Field(default=None, description="Secret manager URI only (never raw tokens)")
    is_mock: bool = True
    rate_limit_rpm: int = 120
    config: dict[str, Any] = Field(default_factory=dict)


class ConnectorOut(BaseModel):
    id: str
    name: str
    connector_type: str
    base_url: str | None
    secret_ref_masked: str | None
    is_mock: bool
    status: str
    rate_limit_rpm: int
    config: dict[str, Any]
    last_health_at: datetime | None
    last_error: str | None


def _mask_ref(ref: str | None) -> str | None:
    if not ref:
        return None
    if ref.startswith(("vault://", "arn:", "secret://", "env://", "file://")):
        return ref
    return "vault://[masked-reference]"


def _out(c: Connector) -> ConnectorOut:
    return ConnectorOut(
        id=str(c.id),
        name=c.name,
        connector_type=c.connector_type,
        base_url=c.base_url,
        secret_ref_masked=_mask_ref(c.secret_ref),
        is_mock=c.is_mock,
        status=c.status,
        rate_limit_rpm=c.rate_limit_rpm,
        config=c.config or {},
        last_health_at=c.last_health_at,
        last_error=c.last_error,
    )


@router.get("/connectors", response_model=list[ConnectorOut])
def list_connectors(
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> list[ConnectorOut]:
    rows = db.scalars(select(Connector).order_by(Connector.name)).all()
    return [_out(c) for c in rows]


@router.post("/connectors", response_model=ConnectorOut, status_code=status.HTTP_201_CREATED)
def create_connector(
    payload: ConnectorCreate,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("CONNECTOR_ADMIN")),
) -> ConnectorOut:
    if payload.secret_ref and not payload.secret_ref.startswith(("vault://", "arn:", "secret://", "env://", "file://")):
        raise HTTPException(
            status_code=400,
            detail="Raw secrets are forbidden. Supply a secret reference URI (vault://, arn:, secret://, env://, file://).",
        )
    c = Connector(
        name=payload.name,
        connector_type=payload.connector_type,
        base_url=payload.base_url,
        secret_ref=payload.secret_ref,
        is_mock=payload.is_mock,
        status="healthy" if payload.is_mock else "configured",
        rate_limit_rpm=payload.rate_limit_rpm,
        config=payload.config,
        last_health_at=datetime.now(timezone.utc) if payload.is_mock else None,
    )
    db.add(c)
    db.flush()
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="connector.created",
        resource_type="connector",
        resource_id=str(c.id),
        metadata={"name": c.name, "type": c.connector_type, "is_mock": c.is_mock},
    )
    db.commit()
    db.refresh(c)
    return _out(c)


from app.modules.connectors.sync_service import resolve_adapter, run_connector_sync


@router.post("/connectors/{connector_id}/test")
async def test_connector(
    connector_id: str,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("CONNECTOR_ADMIN")),
) -> dict[str, Any]:
    c = db.get(Connector, uuid.UUID(connector_id))
    if not c:
        raise HTTPException(status_code=404, detail="Connector not found.")
    adapter = resolve_adapter(c)
    result = await adapter.test_connection()
    c.last_health_at = result.checked_at
    c.status = result.status
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="connector.tested",
        resource_type="connector",
        resource_id=str(c.id),
        metadata={"is_mock": c.is_mock, "status": result.status},
    )
    db.commit()
    return {
        "connector_id": str(c.id),
        "ok": result.ok,
        "source_mode": result.source_mode,
        "status": result.status,
        "message": result.message,
    }


@router.post("/connectors/{connector_id}/sync", status_code=status.HTTP_202_ACCEPTED)
async def trigger_sync(
    connector_id: str,
    sync_mode: str = "incremental",
    run_now: bool = True,
    product_code: str | None = "PAY-CORE",
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("RESEARCHER")),
) -> dict[str, Any]:
    c = db.get(Connector, uuid.UUID(connector_id))
    if not c:
        raise HTTPException(status_code=404, detail="Connector not found.")
    if run_now:
        return await run_connector_sync(
            db,
            c,
            actor_id=user.email,
            sync_mode=sync_mode,
            product_code=product_code,
        )
    job = SyncJob(connector_id=c.id, sync_mode=sync_mode, status="queued")
    db.add(job)
    db.flush()
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="connector.sync_queued",
        resource_type="sync_job",
        resource_id=str(job.id),
        metadata={"connector": c.name, "sync_mode": sync_mode, "is_mock": c.is_mock},
    )
    db.commit()
    return {"job_id": str(job.id), "status": job.status, "source_mode": "mock" if c.is_mock else "live"}


@router.get("/sync-jobs")
def list_sync_jobs(
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> list[dict[str, Any]]:
    rows = db.scalars(select(SyncJob).order_by(desc(SyncJob.created_at)).limit(50)).all()
    return [
        {
            "id": str(j.id),
            "connector_id": str(j.connector_id),
            "sync_mode": j.sync_mode,
            "status": j.status,
            "items_scanned": j.items_scanned,
            "items_changed": j.items_changed,
            "error_summary": j.error_summary,
            "created_at": j.created_at.isoformat(),
        }
        for j in rows
    ]
