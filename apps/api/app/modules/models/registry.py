from __future__ import annotations

import json
import logging
from pathlib import Path
import threading
from typing import Any

import yaml

from app.core.config import get_settings
from app.modules.models.adapters import (
    ModelPolicyViolation,
    ProviderUnavailableError,
    invoke_provider_completion,
)
from app.modules.models.schemas import (
    DataClassification,
    FallbackTarget,
    ModelRoutingConfig,
    ModelSelectionOverride,
    ProviderConfig,
    ProviderPatch,
    ResolvedModelTarget,
)

logger = logging.getLogger("apila.models.registry")


class ModelProviderRegistry:
    """Thread-safe declarative + live-editable multi-provider LLM registry.

    Baseline comes from ``config/models.yaml``. Runtime API updates persist safely to
    ``{storage_local_dir}/models_registry_overrides.json`` without mutating git config.
    """

    def __init__(self, yaml_path: Path | None = None, override_path: Path | None = None) -> None:
        settings = get_settings()
        self._yaml_path = yaml_path or (settings.config_dir / "models.yaml")
        self._use_db = override_path is None
        self._override_path = override_path or (Path(settings.storage_local_dir) / "models_registry_overrides.json")
        self._lock = threading.RLock()
        self._providers: dict[str, ProviderConfig] = {}
        self._routing = ModelRoutingConfig()
        self.reload()

    def _read_db_overrides(self) -> dict[str, Any] | None:
        if not self._use_db:
            return None
        try:
            from app.core.db import SessionLocal
            from app.models import PlatformConfig

            with SessionLocal() as db:
                row = db.get(PlatformConfig, "models_registry_overrides")
                if row is not None and isinstance(row.value, dict):
                    return row.value
        except Exception:
            return None
        return None

    def _write_db_overrides(self, payload: dict[str, Any]) -> None:
        if not self._use_db:
            return
        try:
            from datetime import datetime, timezone

            from app.core.db import SessionLocal
            from app.models import PlatformConfig

            with SessionLocal() as db:
                row = db.get(PlatformConfig, "models_registry_overrides")
                now = datetime.now(timezone.utc)
                if row is None:
                    db.add(
                        PlatformConfig(
                            config_key="models_registry_overrides",
                            value=payload,
                            updated_by="model_registry",
                            updated_at=now,
                        )
                    )
                else:
                    row.value = payload
                    row.updated_at = now
                db.commit()
        except Exception as exc:
            logger.debug(f"DB override sync skipped: {type(exc).__name__}")

    def reload(self) -> None:
        with self._lock:
            raw = yaml.safe_load(self._yaml_path.read_text(encoding="utf-8")) or {}
            providers: dict[str, ProviderConfig] = {}
            for item in raw.get("providers", []):
                cfg = ProviderConfig.model_validate(item)
                providers[cfg.id] = cfg
            routing = ModelRoutingConfig.model_validate(raw.get("routing") or {})

            # Overlay persisted runtime overrides (DB first for multi-replica prod, JSON fallback)
            ov = self._read_db_overrides()
            if ov is None and self._override_path.exists():
                ov = json.loads(self._override_path.read_text(encoding="utf-8"))
            if ov:
                for pid in ov.get("deleted_providers", []):
                    providers.pop(pid, None)
                for pdata in ov.get("providers", {}).values():
                    cfg = ProviderConfig.model_validate(pdata)
                    providers[cfg.id] = cfg
                if ov.get("routing"):
                    routing = ModelRoutingConfig.model_validate(ov["routing"])

            self._providers = providers
            self._routing = routing
            self._validate_routing(routing, providers)

    def _validate_routing(self, routing: ModelRoutingConfig, providers: dict[str, ProviderConfig]) -> None:
        refs = [routing.default_provider]
        for r in routing.profile_routes.values():
            refs.append(r.provider_id)
            refs.extend(fb.provider_id for fb in r.fallback_chain)
        for r in routing.agent_overrides.values():
            refs.append(r.provider_id)
            refs.extend(fb.provider_id for fb in r.fallback_chain)
        refs.extend(fb.provider_id for fb in routing.fallback_chain)

        missing = sorted({pid for pid in refs if pid not in providers})
        if missing:
            raise ValueError(f"Routing references unknown model provider(s): {missing}")

    def _save_overrides(self) -> None:
        self._override_path.parent.mkdir(parents=True, exist_ok=True)
        raw = yaml.safe_load(self._yaml_path.read_text(encoding="utf-8")) or {}
        base_ids = {item["id"] for item in raw.get("providers", [])}
        deleted = sorted(pid for pid in base_ids if pid not in self._providers)
        payload = {
            "providers": {pid: cfg.model_dump(mode="json") for pid, cfg in self._providers.items()},
            "deleted_providers": deleted,
            "routing": self._routing.model_dump(mode="json"),
        }
        self._override_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        self._write_db_overrides(payload)

    # ------------------------------------------------------------------
    # Provider CRUD
    # ------------------------------------------------------------------

    def list_providers(self, *, enabled_only: bool = False) -> list[ProviderConfig]:
        with self._lock:
            items = list(self._providers.values())
            if enabled_only:
                items = [p for p in items if p.enabled]
            return items

    def get_provider(self, provider_id: str) -> ProviderConfig:
        with self._lock:
            cfg = self._providers.get(provider_id)
            if cfg is None:
                raise KeyError(f"Model provider '{provider_id}' not found.")
            return cfg

    def upsert_provider(self, cfg: ProviderConfig, *, create_only: bool = False) -> ProviderConfig:
        with self._lock:
            if create_only and cfg.id in self._providers:
                raise ValueError(f"Model provider '{cfg.id}' already exists.")
            self._providers[cfg.id] = cfg
            self._save_overrides()
            return cfg

    def patch_provider(self, provider_id: str, patch: ProviderPatch) -> ProviderConfig:
        with self._lock:
            cur = self.get_provider(provider_id)
            updates = patch.model_dump(exclude_unset=True)
            merged = ProviderConfig.model_validate({**cur.model_dump(), **updates})
            self._providers[provider_id] = merged
            self._save_overrides()
            return merged

    def delete_provider(self, provider_id: str) -> None:
        with self._lock:
            if provider_id not in self._providers:
                raise KeyError(f"Model provider '{provider_id}' not found.")
            if provider_id == self._routing.default_provider:
                raise ValueError(f"Cannot delete active default_provider '{provider_id}'.")
            del self._providers[provider_id]
            self._save_overrides()

    # ------------------------------------------------------------------
    # Routing & 4-Level Resolution Hierarchy
    # ------------------------------------------------------------------

    def get_routing(self) -> ModelRoutingConfig:
        with self._lock:
            return self._routing.model_copy(deep=True)

    def update_routing(self, routing: ModelRoutingConfig) -> ModelRoutingConfig:
        with self._lock:
            self._validate_routing(routing, self._providers)
            self._routing = routing
            self._save_overrides()
            return routing.model_copy(deep=True)

    def _assert_classification_allowed(
        self,
        provider: ProviderConfig,
        data_classification: DataClassification,
    ) -> None:
        if self._routing.enforce_classification_policy and data_classification not in provider.allowed_classifications:
            raise ModelPolicyViolation(
                f"Data classification '{data_classification}' is NOT allowed on provider '{provider.id}'. "
                f"Allowed classifications: {provider.allowed_classifications}"
            )

    def resolve(
        self,
        *,
        agent_id: str | None = None,
        model_profile: str | None = None,
        data_classification: DataClassification = "internal",
        override: ModelSelectionOverride | None = None,
        enforce_policy: bool = True,
    ) -> ResolvedModelTarget:
        """4-level resolution: User Override -> Agent Override -> Profile Route -> Global Default."""
        with self._lock:
            routing = self._routing
            source: str = "global_default"
            provider_id = routing.default_provider
            model = routing.default_model
            temp = 0.0
            max_tokens = 2048
            fallbacks: list[FallbackTarget] = list(routing.fallback_chain)

            # Level 3: profile route
            if model_profile and model_profile in routing.profile_routes:
                pr = routing.profile_routes[model_profile]
                provider_id = pr.provider_id
                model = pr.model or ""
                temp = pr.temperature
                max_tokens = pr.max_tokens
                fallbacks = list(pr.fallback_chain) or list(routing.fallback_chain)
                source = "profile_route"

            # Level 2: per-agent override
            if agent_id and agent_id in routing.agent_overrides:
                ao = routing.agent_overrides[agent_id]
                provider_id = ao.provider_id
                model = ao.model or ""
                temp = ao.temperature
                max_tokens = ao.max_tokens
                fallbacks = list(ao.fallback_chain) or fallbacks
                source = "agent_override"

            # Level 1: explicit run/user preference override
            if override is not None:
                if override.provider_id:
                    provider_id = override.provider_id
                    source = "user_override"
                if override.model:
                    model = override.model
                    source = "user_override"
                if override.temperature is not None:
                    temp = override.temperature
                if override.max_tokens is not None:
                    max_tokens = override.max_tokens
                if override.fallback_chain is not None:
                    fallbacks = list(override.fallback_chain)

            provider = self.get_provider(provider_id)
            chosen_model = model or provider.default_model or (provider.models[0].id if provider.models else "")
            if enforce_policy:
                self._assert_classification_allowed(provider, data_classification)

            return ResolvedModelTarget(
                provider_id=provider.id,
                provider_type=provider.provider_type,
                model=chosen_model,
                temperature=temp,
                max_tokens=max_tokens,
                resolution_source=source,  # type: ignore[arg-type]
                data_classification=data_classification,
                fallback_chain=fallbacks,
            )

    def list_catalog(
        self,
        *,
        data_classification: DataClassification | None = None,
        provider_type: str | None = None,
        enabled_only: bool = True,
    ) -> list[dict[str, Any]]:
        with self._lock:
            items: list[dict[str, Any]] = []
            for p in self._providers.values():
                if enabled_only and not p.enabled:
                    continue
                if provider_type and p.provider_type != provider_type:
                    continue
                if data_classification and self._routing.enforce_classification_policy:
                    if data_classification not in p.allowed_classifications:
                        continue
                for m in p.models:
                    items.append(
                        {
                            "provider_id": p.id,
                            "provider_name": p.name,
                            "provider_type": p.provider_type,
                            "model_id": m.id,
                            "display_name": m.display_name or m.id,
                            "context_window": m.context_window,
                            "input_cost_per_1k": m.input_cost_per_1k,
                            "output_cost_per_1k": m.output_cost_per_1k,
                            "supports_json_mode": m.supports_json_mode,
                            "supports_tools": m.supports_tools,
                            "allowed_classifications": p.allowed_classifications,
                            "tags": m.tags,
                        }
                    )
            return items

    async def complete_with_fallback(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        agent_id: str | None = None,
        model_profile: str | None = None,
        data_classification: DataClassification = "internal",
        override: ModelSelectionOverride | None = None,
    ) -> dict[str, Any]:
        """Resolve primary target, enforce classification policy, and walk fallback chain on failure."""
        target = self.resolve(
            agent_id=agent_id,
            model_profile=model_profile,
            data_classification=data_classification,
            override=override,
            enforce_policy=True,
        )
        candidates: list[tuple[str, str]] = [(target.provider_id, target.model)]
        for fb in target.fallback_chain:
            p = self._providers.get(fb.provider_id)
            if p is None:
                continue
            m = fb.model or p.default_model or (p.models[0].id if p.models else "")
            if (p.id, m) not in candidates:
                candidates.append((p.id, m))

        errors: list[str] = []
        for idx, (pid, model) in enumerate(candidates):
            provider = self.get_provider(pid)
            try:
                self._assert_classification_allowed(provider, data_classification)
                res = await invoke_provider_completion(
                    provider,
                    model=model,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    temperature=target.temperature,
                    max_tokens=target.max_tokens,
                )
                return {
                    **res,
                    "resolution_source": target.resolution_source,
                    "data_classification": data_classification,
                    "fallback_used": idx > 0,
                    "attempted_errors": errors,
                }
            except ModelPolicyViolation as exc:
                # Never silently downgrade/bypass classification policy on the primary user target
                if idx == 0:
                    raise
                errors.append(f"{pid}/{model}: {exc}")
            except Exception as exc:
                logger.warning(f"LLM target {pid}/{model} failed ({type(exc).__name__}): {exc}")
                errors.append(f"{pid}/{model}: {type(exc).__name__}: {exc}")

        raise ProviderUnavailableError(
            "All configured model targets failed: " + " | ".join(errors)
        )


_REGISTRY_SINGLETON: ModelProviderRegistry | None = None


def get_model_registry() -> ModelProviderRegistry:
    global _REGISTRY_SINGLETON
    if _REGISTRY_SINGLETON is None:
        _REGISTRY_SINGLETON = ModelProviderRegistry()
    return _REGISTRY_SINGLETON


def reset_model_registry_singleton() -> None:
    global _REGISTRY_SINGLETON
    _REGISTRY_SINGLETON = None
