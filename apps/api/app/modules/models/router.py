from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import AuthUser, get_current_user, require_roles
from app.modules.audit.router import record_audit
from app.modules.models.adapters import (
    ModelPolicyViolation,
    ProviderUnavailableError,
    discover_provider_models,
    test_provider_connection,
)
from app.modules.models.registry import get_model_registry
from app.modules.models.schemas import (
    CompletionRequest,
    DataClassification,
    ModelRoutingConfig,
    ProviderConfig,
    ProviderPatch,
    ResolveRequest,
)

router = APIRouter(prefix="/models", tags=["models"])


def _public_provider(p: ProviderConfig) -> dict[str, Any]:
    data = p.model_dump(mode="json")
    # Never echo credentials (even though ProviderConfig forbids raw secrets, mask ref defensively)
    data["has_secret_ref"] = bool(p.secret_ref)
    return data


@router.get("/providers")
def list_providers(
    enabled_only: bool = Query(default=False),
    _: AuthUser = Depends(get_current_user),
) -> list[dict[str, Any]]:
    """List all configured LLM providers (Ollama, OpenRouter, Azure AI Foundry, Copilot SDK, LiteLLM, etc.)."""
    return [_public_provider(p) for p in get_model_registry().list_providers(enabled_only=enabled_only)]


@router.get("/providers/{provider_id}")
def get_provider(
    provider_id: str,
    _: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        return _public_provider(get_model_registry().get_provider(provider_id))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/providers", status_code=201)
def create_provider(
    payload: ProviderConfig,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("PLATFORM_ADMIN")),
) -> dict[str, Any]:
    try:
        created = get_model_registry().upsert_provider(payload, create_only=True)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="model_provider.created",
        resource_type="model_provider",
        resource_id=created.id,
        metadata={
            "provider_type": created.provider_type,
            "auth_type": created.auth_type,
            "allowed_classifications": created.allowed_classifications,
        },
    )
    db.commit()
    return _public_provider(created)


@router.patch("/providers/{provider_id}")
def update_provider(
    provider_id: str,
    payload: ProviderPatch,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("PLATFORM_ADMIN")),
) -> dict[str, Any]:
    try:
        updated = get_model_registry().patch_provider(provider_id, payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="model_provider.updated",
        resource_type="model_provider",
        resource_id=provider_id,
        metadata=payload.model_dump(exclude_unset=True),
    )
    db.commit()
    return _public_provider(updated)


@router.delete("/providers/{provider_id}", status_code=204)
def delete_provider(
    provider_id: str,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("PLATFORM_ADMIN")),
) -> None:
    try:
        get_model_registry().delete_provider(provider_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="model_provider.deleted",
        resource_type="model_provider",
        resource_id=provider_id,
    )
    db.commit()


@router.post("/providers/{provider_id}/test")
async def test_provider(
    provider_id: str,
    _: AuthUser = Depends(require_roles("RESEARCHER", "PLATFORM_ADMIN")),
) -> dict[str, Any]:
    try:
        provider = get_model_registry().get_provider(provider_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return (await test_provider_connection(provider)).model_dump(mode="json")


@router.get("/providers/{provider_id}/discover")
async def discover_models(
    provider_id: str,
    _: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    try:
        provider = get_model_registry().get_provider(provider_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        entries, source = await discover_provider_models(provider)
        return {
            "provider_id": provider.id,
            "source": source,
            "count": len(entries),
            "models": [e.model_dump(mode="json") for e in entries],
        }
    except Exception as exc:
        return {
            "provider_id": provider.id,
            "source": "configured_fallback",
            "count": len(provider.models),
            "warning": f"{type(exc).__name__}: {exc}",
            "models": [m.model_dump(mode="json") for m in provider.models],
        }


@router.get("/catalog")
def get_model_catalog(
    classification: DataClassification | None = Query(default=None),
    provider_type: str | None = Query(default=None),
    enabled_only: bool = Query(default=True),
    _: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Flattened model picker catalog filtered by data classification and provider type."""
    items = get_model_registry().list_catalog(
        data_classification=classification,
        provider_type=provider_type,
        enabled_only=enabled_only,
    )
    return {"count": len(items), "models": items}


@router.get("/routing")
def get_routing_config(_: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    return get_model_registry().get_routing().model_dump(mode="json")


@router.put("/routing")
def update_routing_config(
    payload: ModelRoutingConfig,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("PLATFORM_ADMIN")),
) -> dict[str, Any]:
    try:
        updated = get_model_registry().update_routing(payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="model_routing.updated",
        resource_type="model_routing",
        resource_id="default",
        metadata=updated.model_dump(mode="json"),
    )
    db.commit()
    return updated.model_dump(mode="json")


@router.post("/resolve")
def resolve_model_target(
    payload: ResolveRequest,
    _: AuthUser = Depends(get_current_user),
) -> dict[str, Any]:
    """Preview the 4-level model resolution decision (User -> Agent -> Profile -> Global)."""
    try:
        target = get_model_registry().resolve(
            agent_id=payload.agent_id,
            model_profile=payload.model_profile,
            data_classification=payload.data_classification,
            override=payload.override,
        )
        return target.model_dump(mode="json")
    except ModelPolicyViolation as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/complete")
async def complete_with_model(
    payload: CompletionRequest,
    db: Session = Depends(get_db),
    user: AuthUser = Depends(require_roles("RESEARCHER", "PLATFORM_ADMIN")),
) -> dict[str, Any]:
    """Invoke resolved provider/model with classification enforcement and fallback chain."""
    try:
        result = await get_model_registry().complete_with_fallback(
            system_prompt=payload.system_prompt,
            user_prompt=payload.user_prompt,
            agent_id=payload.agent_id,
            model_profile=payload.model_profile,
            data_classification=payload.data_classification,
            override=payload.override,
        )
    except ModelPolicyViolation as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ProviderUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    record_audit(
        db,
        actor_type="user",
        actor_id=user.email,
        action="model.completed",
        resource_type="model_provider",
        resource_id=f"{result['provider_id']}/{result['model']}",
        metadata={
            "classification": payload.data_classification,
            "resolution_source": result["resolution_source"],
            "fallback_used": result["fallback_used"],
            "cost_usd": result["cost_usd"],
        },
    )
    db.commit()
    return result
