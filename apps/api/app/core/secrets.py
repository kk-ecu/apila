from __future__ import annotations

import os
from pathlib import Path
import time
from urllib.parse import urlparse

import httpx

from app.core.config import get_settings

_SECRET_CACHE: dict[str, tuple[float, str]] = {}


class SecretResolutionError(RuntimeError):
    """Raised when an enterprise secret reference cannot be resolved (fail closed)."""


def clear_secret_cache() -> None:
    """Clear in-memory TTL secret cache (for rotation or tests)."""
    _SECRET_CACHE.clear()


def _resolve_env(ref: str) -> str:
    var_name = ref[len("env://") :].strip()
    if not var_name or not var_name.replace("_", "").isalnum():
        raise SecretResolutionError(f"Invalid env secret reference format: '{ref}'.")
    val = os.getenv(var_name, "")
    if not val:
        raise SecretResolutionError(f"Environment secret '{var_name}' is not set or empty.")
    return val


def _resolve_file(ref: str) -> str:
    path_str = ref[len("file://") :].strip()
    p = Path(path_str)
    if not p.is_absolute() or not p.is_file():
        raise SecretResolutionError(f"Secret file not found or not absolute: '{ref}'.")
    val = p.read_text(encoding="utf-8").strip()
    if not val:
        raise SecretResolutionError(f"Secret file is empty: '{ref}'.")
    return val


def _resolve_vault(
    ref: str,
    *,
    transport: httpx.BaseTransport | None = None,
) -> str:
    """Resolve HashiCorp Vault KV v2 reference: vault://mount/path[#field]."""
    settings = get_settings()
    if not settings.vault_addr:
        raise SecretResolutionError(
            "VAULT_ADDR must be configured to resolve vault:// secret references."
        )
    vault_token = os.getenv(settings.vault_token_env, "")
    if not vault_token:
        raise SecretResolutionError(
            f"Vault auth token env var '{settings.vault_token_env}' is not set."
        )

    parsed = urlparse(ref)
    mount = parsed.netloc or settings.vault_mount
    secret_path = parsed.path.lstrip("/")
    field = parsed.fragment or "token"
    if not mount or not secret_path:
        raise SecretResolutionError(f"Invalid Vault secret URI: '{ref}'.")

    # KV v2 API path: /v1/<mount>/data/<secret_path>
    url = f"{settings.vault_addr.rstrip('/')}/v1/{mount}/data/{secret_path}"
    headers = {"X-Vault-Token": vault_token}
    if settings.vault_namespace:
        headers["X-Vault-Namespace"] = settings.vault_namespace

    try:
        with httpx.Client(transport=transport, timeout=10.0) as client:
            resp = client.get(url, headers=headers)
    except httpx.HTTPError as exc:
        raise SecretResolutionError(f"Vault request failed for '{ref}': {type(exc).__name__}.") from exc

    if resp.status_code != 200:
        raise SecretResolutionError(
            f"Vault returned HTTP {resp.status_code} for secret reference '{ref}'."
        )
    body = resp.json()
    data = body.get("data", {}).get("data", {})
    if not isinstance(data, dict) or field not in data or not str(data[field]).strip():
        raise SecretResolutionError(
            f"Vault secret '{ref}' missing requested field '{field}'."
        )
    return str(data[field])


def resolve_secret(
    secret_ref: str,
    *,
    use_cache: bool = True,
    transport: httpx.BaseTransport | None = None,
) -> str:
    """Resolve an enterprise secret URI (env://, file://, or vault://) fail-closed.

    Raw secret values are never logged or returned in error messages.
    """
    ref = (secret_ref or "").strip()
    if not ref:
        raise SecretResolutionError("Empty secret reference.")

    ttl = get_settings().secret_cache_ttl_seconds
    now = time.monotonic()
    if use_cache and ttl > 0:
        cached = _SECRET_CACHE.get(ref)
        if cached and cached[0] > now:
            return cached[1]

    if ref.startswith("env://"):
        val = _resolve_env(ref)
    elif ref.startswith("file://"):
        val = _resolve_file(ref)
    elif ref.startswith("vault://"):
        val = _resolve_vault(ref, transport=transport)
    else:
        raise SecretResolutionError(
            f"Unsupported secret URI scheme in '{ref}'. Allowed schemes: env://, file://, vault://."
        )

    if use_cache and ttl > 0:
        _SECRET_CACHE[ref] = (now + ttl, val)
    return val


def mask_secret_ref(secret_ref: str) -> str:
    """Ensure API responses display only the URI reference, never raw secrets."""
    ref = (secret_ref or "").strip()
    if ref.startswith(("env://", "file://", "vault://")):
        return ref
    return "masked://non-uri-secret"
