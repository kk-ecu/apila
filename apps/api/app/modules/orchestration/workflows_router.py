from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from app.core.security import AuthUser, get_current_user
from app.modules.orchestration.workflow_loader import list_workflows, load_workflow

router = APIRouter(prefix="/workflows", tags=["workflows"])


@router.get("")
def get_workflows(_: AuthUser = Depends(get_current_user)) -> list[dict[str, Any]]:
    """List all declarative YAML workflows with pinned SemVer agent references."""
    return [wf.model_dump(mode="json") for wf in list_workflows()]


@router.get("/{workflow_id}")
def get_workflow(workflow_id: str, _: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    """Return a single declarative YAML workflow specification."""
    try:
        wf = load_workflow(workflow_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return wf.model_dump(mode="json")
