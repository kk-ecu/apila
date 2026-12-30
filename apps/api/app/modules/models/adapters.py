from __future__ import annotations

import importlib
import logging
import os
import time
from typing import Any

import httpx

from app.modules.models.schemas import ModelEntry, ProviderConfig, ProviderTestResult

logger = logging.getLogger("apila.models.adapters")


class ModelPolicyViolation(PermissionError):
    """Raised when data classification or admin policy forbids calling a provider."""


class ProviderUnavailableError(RuntimeError):
    """Raised when a provider is disabled, missing credentials, SDK not installed, or unreachable."""


def resolve_secret_ref(secret_ref: str) -> str:
    """Resolve non-secret URI references safely without ever storing plaintext keys in config."""
    ref = (secret_ref or "").strip()
    if not ref:
        return ""
    if ref.startswith("env://"):
        var_name = ref[len("env://") :].strip()
        return os.environ.get(var_name, "")
    # Vault/ARN/secret:// hooks resolve through enterprise secret manager sidecar in production.
    # Support optional deterministic env alias: vault://apila/llm/foo -> APILA_SECRET_FOO
    if ref.startswith(("vault://", "secret://", "arn:")):
        slug = ref.rstrip("/").split("/")[-1].split(":")[-1].upper().replace("-", "_")
        return os.environ.get(f"APILA_SECRET_{slug}", "")
    return ""


def build_auth_headers(provider: ProviderConfig, secret: str) -> dict[str, str]:
    """Construct provider-specific auth & extra headers (keyless Ollama, Azure api-key, Bearer, OpenRouter)."""
    headers: dict[str, str] = {"Content-Type": "application/json", **provider.extra_headers}
    if provider.auth_type == "none":
        return headers
    if not secret:
        raise ProviderUnavailableError(
            f"Provider '{provider.id}' requires credentials ({provider.secret_ref or provider.auth_type}), "
            "but resolved secret is empty."
        )
    if provider.auth_type in ("bearer", "entra_id", "env_token"):
        headers["Authorization"] = f"Bearer {secret}"
    elif provider.auth_type == "api_key":
        hdr = provider.api_key_header or "api-key"
        headers[hdr] = secret
    return headers


def build_chat_completions_url(provider: ProviderConfig, model: str) -> str:
    """Build correct chat completions endpoint URL for every supported provider family."""
    base = (provider.base_url or "").strip().rstrip("/")
    if not base:
        raise ProviderUnavailableError(f"Provider '{provider.id}' is missing base_url.")

    if provider.provider_type == "azure_openai":
        api_ver = provider.api_version or "2024-10-21"
        return f"{base}/openai/deployments/{model}/chat/completions?api-version={api_ver}"

    if base.endswith("/chat/completions"):
        return base
    return f"{base}/chat/completions"


def build_models_discovery_url(provider: ProviderConfig) -> str:
    base = (provider.base_url or "").strip().rstrip("/")
    if not base:
        raise ProviderUnavailableError(f"Provider '{provider.id}' is missing base_url.")
    if provider.provider_type == "ollama":
        root = base[:-3] if base.endswith("/v1") else base
        return f"{root}/api/tags"
    if provider.provider_type == "azure_openai":
        api_ver = provider.api_version or "2024-10-21"
        return f"{base}/openai/models?api-version={api_ver}"
    return f"{base}/models"


def compute_model_cost(provider: ProviderConfig, model: str, input_tokens: int, output_tokens: int) -> float:
    entry = next((m for m in provider.models if m.id == model), None)
    if entry:
        in_rate = entry.input_cost_per_1k
        out_rate = entry.output_cost_per_1k
    elif provider.provider_type == "ollama":
        # Local/self-hosted Ollama models have zero per-token API cost even when dynamically discovered.
        in_rate = 0.0
        out_rate = 0.0
    else:
        in_rate = 0.001
        out_rate = 0.003
    return round((input_tokens / 1000.0) * in_rate + (output_tokens / 1000.0) * out_rate, 6)


async def _invoke_copilot_sdk(
    provider: ProviderConfig,
    model: str,
    system_prompt: str,
    user_prompt: str,
) -> dict[str, Any]:
    """Optional bridge to microsoft-copilot-sdk (lazy-imported so it stays zero-dependency)."""
    try:
        mod = importlib.import_module("copilot")
    except ModuleNotFoundError as exc:
        raise ProviderUnavailableError(
            "Provider 'github-copilot-sdk' requires optional package 'microsoft-copilot-sdk' "
            "(pip install microsoft-copilot-sdk)."
        ) from exc

    client_cls = getattr(mod, "CopilotClient", None)
    if client_cls is None:
        raise ProviderUnavailableError("Installed 'copilot' package does not expose CopilotClient.")

    client = client_cls()
    await client.start()
    try:
        session = await client.create_session({"model": model or "auto"})
        combined = f"{system_prompt}\n\n{user_prompt}" if system_prompt else user_prompt
        resp = await session.send_and_wait({"prompt": combined})
        content = str(getattr(resp, "data", resp))
    finally:
        stop_fn = getattr(client, "stop", None)
        if stop_fn:
            await stop_fn()

    est_in = max(1, (len(system_prompt) + len(user_prompt)) // 4)
    est_out = max(1, len(content) // 4)
    return {
        "provider_id": provider.id,
        "provider_type": provider.provider_type,
        "model": model or "auto",
        "content": content,
        "input_tokens": est_in,
        "output_tokens": est_out,
        "cost_usd": compute_model_cost(provider, model or "auto", est_in, est_out),
        "is_simulated": False,
    }


async def invoke_provider_completion(
    provider: ProviderConfig,
    *,
    model: str,
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.0,
    max_tokens: int = 2048,
) -> dict[str, Any]:
    """Execute one completion request against any configured provider adapter."""
    if not provider.enabled:
        raise ProviderUnavailableError(f"Provider '{provider.id}' is disabled.")

    t0 = time.perf_counter()

    if provider.provider_type == "deterministic":
        est_in = max(1, (len(system_prompt) + len(user_prompt)) // 4)
        est_out = 64
        cost = compute_model_cost(provider, model, est_in, est_out)
        return {
            "provider_id": provider.id,
            "provider_type": provider.provider_type,
            "model": model,
            "content": "",
            "input_tokens": est_in,
            "output_tokens": est_out,
            "cost_usd": cost,
            "latency_ms": max(1, int((time.perf_counter() - t0) * 1000)),
            "is_simulated": True,
        }

    if provider.provider_type == "copilot_sdk":
        res = await _invoke_copilot_sdk(provider, model, system_prompt, user_prompt)
        res["latency_ms"] = max(1, int((time.perf_counter() - t0) * 1000))
        return res

    secret = resolve_secret_ref(provider.secret_ref)
    headers = build_auth_headers(provider, secret)
    url = build_chat_completions_url(provider, model)
    body: dict[str, Any] = {
        "model": model,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }

    async with httpx.AsyncClient(timeout=provider.timeout_seconds) as client:
        res = await client.post(url, headers=headers, json=body)
        res.raise_for_status()
        data = res.json()

    usage = data.get("usage") or {}
    in_tok = int(usage.get("prompt_tokens", 0))
    out_tok = int(usage.get("completion_tokens", 0))
    content = ""
    choices = data.get("choices") or []
    if choices:
        content = str((choices[0].get("message") or {}).get("content", ""))

    cost = compute_model_cost(provider, model, in_tok, out_tok)
    latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
    logger.info(
        "llm.provider_completion",
        extra={"extra": {"provider_id": provider.id, "model": model, "tokens": in_tok + out_tok, "cost_usd": cost, "latency_ms": latency_ms}},
    )
    return {
        "provider_id": provider.id,
        "provider_type": provider.provider_type,
        "model": model,
        "content": content,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "cost_usd": cost,
        "latency_ms": latency_ms,
        "is_simulated": False,
    }


async def discover_provider_models(provider: ProviderConfig) -> tuple[list[ModelEntry], str]:
    """Query live provider model catalog (Ollama /api/tags, OpenRouter/Foundry/LiteLLM /models)."""
    if provider.provider_type == "deterministic":
        return list(provider.models), "static_deterministic_catalog"
    if provider.provider_type == "copilot_sdk":
        return list(provider.models), "configured_copilot_catalog"

    url = build_models_discovery_url(provider)
    secret = resolve_secret_ref(provider.secret_ref)
    headers = build_auth_headers(provider, secret)

    async with httpx.AsyncClient(timeout=min(provider.timeout_seconds, 15)) as client:
        res = await client.get(url, headers=headers)
        res.raise_for_status()
        data = res.json()

    entries: list[ModelEntry] = []
    if provider.provider_type == "ollama" and isinstance(data.get("models"), list):
        for m in data["models"]:
            mid = str(m.get("name") or m.get("model") or "").strip()
            if mid:
                entries.append(ModelEntry(id=mid, display_name=mid, tags=["local", "discovered"]))
    else:
        raw_list = data.get("data") or data.get("models") or []
        for m in raw_list:
            mid = str(m.get("id") or m.get("name") or "").strip()
            if mid:
                entries.append(
                    ModelEntry(
                        id=mid,
                        display_name=str(m.get("name") or mid),
                        context_window=max(256, int(m.get("context_length") or 128000)),
                        tags=[provider.provider_type, "discovered"],
                    )
                )
    return entries or list(provider.models), "live_discovery"


async def test_provider_connection(provider: ProviderConfig) -> ProviderTestResult:
    """Non-destructive connectivity test returning structured health telemetry."""
    t0 = time.perf_counter()
    if not provider.enabled:
        return ProviderTestResult(
            provider_id=provider.id,
            provider_type=provider.provider_type,
            ok=False,
            status="unavailable",
            latency_ms=0,
            message=f"Provider '{provider.id}' is disabled.",
        )
    if provider.provider_type == "deterministic":
        return ProviderTestResult(
            provider_id=provider.id,
            provider_type=provider.provider_type,
            ok=True,
            status="healthy",
            latency_ms=1,
            discovered_models=[m.id for m in provider.models],
            message="Deterministic local metering active (zero external egress).",
        )
    if provider.provider_type == "copilot_sdk":
        try:
            importlib.import_module("copilot")
            return ProviderTestResult(
                provider_id=provider.id,
                provider_type=provider.provider_type,
                ok=True,
                status="healthy",
                latency_ms=max(1, int((time.perf_counter() - t0) * 1000)),
                discovered_models=[m.id for m in provider.models],
                message="microsoft-copilot-sdk detected.",
            )
        except ModuleNotFoundError:
            return ProviderTestResult(
                provider_id=provider.id,
                provider_type=provider.provider_type,
                ok=False,
                status="unavailable",
                latency_ms=max(1, int((time.perf_counter() - t0) * 1000)),
                discovered_models=[m.id for m in provider.models],
                message="Optional package 'microsoft-copilot-sdk' is not installed in this environment.",
            )
    try:
        entries, source = await discover_provider_models(provider)
        return ProviderTestResult(
            provider_id=provider.id,
            provider_type=provider.provider_type,
            ok=True,
            status="healthy",
            latency_ms=max(1, int((time.perf_counter() - t0) * 1000)),
            discovered_models=[e.id for e in entries[:50]],
            message=f"Connected ({source}): {len(entries)} model(s) available.",
        )
    except ProviderUnavailableError as exc:
        return ProviderTestResult(
            provider_id=provider.id,
            provider_type=provider.provider_type,
            ok=False,
            status="unavailable",
            latency_ms=max(1, int((time.perf_counter() - t0) * 1000)),
            message=str(exc),
        )
    except Exception as exc:
        return ProviderTestResult(
            provider_id=provider.id,
            provider_type=provider.provider_type,
            ok=False,
            status="error",
            latency_ms=max(1, int((time.perf_counter() - t0) * 1000)),
            message=f"{type(exc).__name__}: {exc}",
        )
