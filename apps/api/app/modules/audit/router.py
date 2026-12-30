from datetime import datetime, timezone
import hashlib
import json
from typing import Any
import uuid

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import asc, desc, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import get_db
from app.core.security import AuthUser, get_current_user, redact_secrets
from app.core.telemetry import trace_id_var
from app.models import AuditLog


def _canonical_audit_hash(
    prev_hash: str,
    *,
    actor_type: str,
    actor_id: str,
    action: str,
    resource_type: str,
    resource_id: str,
    severity: str,
    metadata: dict[str, Any],
) -> str:
    payload = {
        "prev_hash": prev_hash,
        "actor_type": actor_type,
        "actor_id": actor_id,
        "action": action,
        "resource_type": resource_type,
        "resource_id": resource_id,
        "severity": severity,
        "metadata": metadata,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


def record_audit(
    db: Session,
    *,
    actor_type: str,
    actor_id: str,
    action: str,
    resource_type: str,
    resource_id: str,
    severity: str = "info",
    run_id: uuid.UUID | None = None,
    metadata: dict[str, Any] | None = None,
) -> AuditLog:
    settings = get_settings()
    clean_meta = redact_secrets(metadata or {})
    tid = trace_id_var.get()
    if tid and "trace_id" not in clean_meta:
        clean_meta["trace_id"] = tid

    prev_hash: str | None = None
    record_hash: str | None = None
    if settings.audit_hash_chain_enabled:
        # Serialize chain-tip reads on PostgreSQL so concurrent writers never fork
        try:
            if db.bind is not None and db.bind.dialect.name == "postgresql":
                db.execute(text("SELECT pg_advisory_xact_lock(7429101)"))
        except Exception as exc:
            import logging
            logging.getLogger("apila.audit").warning("Audit advisory lock unavailable: %s", exc)

        # Chain off any uncommitted AuditLog added earlier in this same session first
        pending_hashes = [
            obj.record_hash
            for obj in db.new
            if isinstance(obj, AuditLog) and obj.record_hash
        ]
        if pending_hashes:
            prev_hash = pending_hashes[-1]
        else:
            last_hash = db.scalar(
                select(AuditLog.record_hash)
                .where(AuditLog.record_hash.is_not(None))
                .order_by(desc(AuditLog.created_at), desc(AuditLog.id))
                .limit(1)
            )
            prev_hash = last_hash or "GENESIS"

        record_hash = _canonical_audit_hash(
            prev_hash,
            actor_type=actor_type,
            actor_id=actor_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            severity=severity,
            metadata=clean_meta,
        )

    row = AuditLog(
        actor_type=actor_type,
        actor_id=actor_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        severity=severity,
        run_id=run_id,
        meta=clean_meta,
        prev_hash=prev_hash,
        record_hash=record_hash,
        tenant_id=settings.default_tenant_id,
        created_at=datetime.now(timezone.utc),
    )
    db.add(row)
    return row


class AuditOut(BaseModel):
    id: str
    actor_type: str
    actor_id: str
    action: str
    resource_type: str
    resource_id: str
    severity: str
    run_id: str | None
    metadata: dict[str, Any]
    prev_hash: str | None = None
    record_hash: str | None = None
    created_at: datetime


router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("/verify")
def verify_audit_chain(
    limit: int = Query(default=1000, ge=1, le=5000),
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Verify cryptographic hash-chain integrity across chained audit log entries."""
    rows = db.scalars(
        select(AuditLog)
        .where(AuditLog.record_hash.is_not(None))
        .order_by(asc(AuditLog.created_at), asc(AuditLog.id))
        .limit(limit)
    ).all()
    if not rows:
        return {"valid": True, "checked": 0, "broken_at": None, "reason": "no_chained_rows_yet"}

    expected_prev: str | None = rows[0].prev_hash
    for idx, row in enumerate(rows):
        if expected_prev is not None and row.prev_hash != expected_prev:
            return {
                "valid": False,
                "checked": idx + 1,
                "broken_at": str(row.id),
                "reason": "prev_hash_mismatch",
            }
        recomputed = _canonical_audit_hash(
            row.prev_hash or "GENESIS",
            actor_type=row.actor_type,
            actor_id=row.actor_id,
            action=row.action,
            resource_type=row.resource_type,
            resource_id=row.resource_id,
            severity=row.severity,
            metadata=row.meta or {},
        )
        if recomputed != row.record_hash:
            return {
                "valid": False,
                "checked": idx + 1,
                "broken_at": str(row.id),
                "reason": "record_hash_tampered",
            }
        expected_prev = row.record_hash
    return {
        "valid": True,
        "checked": len(rows),
        "broken_at": None,
        "head_hash": rows[-1].record_hash,
        "verified_at": datetime.now(timezone.utc).isoformat(),
    }


@router.get("", response_model=list[AuditOut])
def list_audit_logs(
    severity: str | None = Query(default=None),
    action: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    _: AuthUser = Depends(get_current_user),
) -> list[AuditOut]:
    stmt = select(AuditLog).order_by(desc(AuditLog.created_at)).limit(limit)
    if severity:
        stmt = stmt.where(AuditLog.severity == severity)
    if action:
        stmt = stmt.where(AuditLog.action.ilike(f"%{action}%"))
    rows = db.scalars(stmt).all()
    return [
        AuditOut(
            id=str(r.id),
            actor_type=r.actor_type,
            actor_id=r.actor_id,
            action=r.action,
            resource_type=r.resource_type,
            resource_id=r.resource_id,
            severity=r.severity,
            run_id=str(r.run_id) if r.run_id else None,
            metadata=r.meta or {},
            prev_hash=r.prev_hash,
            record_hash=r.record_hash,
            created_at=r.created_at,
        )
        for r in rows
    ]
