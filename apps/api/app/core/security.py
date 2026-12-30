from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import re
import time
from typing import Any

import httpx
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel

from app.core.config import get_settings

ALL_ROLES = {
    "VIEWER",
    "RESEARCHER",
    "ARCHITECT_REVIEWER",
    "PUBLICATION_APPROVER",
    "CONNECTOR_ADMIN",
    "PLATFORM_ADMIN",
}

bearer_scheme = HTTPBearer(auto_error=False)

_SECRET_PATTERNS = [
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*"),
    re.compile(r"(?i)(api[_-]?key|token|secret|password)([\"']?\s*[:=]\s*[\"']?)([^\"'\s,}]+)"),
]

_JWKS_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_DISCOVERY_CACHE: dict[str, tuple[float, str]] = {}


def clear_oidc_caches() -> None:
    """Clear cached OIDC discovery metadata and JWKS keysets (used in tests/rotation)."""
    _JWKS_CACHE.clear()
    _DISCOVERY_CACHE.clear()


def redact_secrets(value: Any) -> Any:
    """Recursively redact likely credentials before writing logs or audit rows."""
    if isinstance(value, str):
        out = _SECRET_PATTERNS[0].sub(r"\1[REDACTED]", value)
        out = _SECRET_PATTERNS[1].sub(r"\1\2[REDACTED]", out)
        return out
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for k, v in value.items():
            if any(tok in k.lower() for tok in ("secret", "password", "token", "api_key", "authorization")):
                redacted[k] = "[REDACTED]"
            else:
                redacted[k] = redact_secrets(v)
        return redacted
    if isinstance(value, list):
        return [redact_secrets(item) for item in value]
    return value


class AuthUser(BaseModel):
    user_id: str
    email: str
    display_name: str
    roles: list[str]
    acl_groups: list[str]
    tenant_id: str = "default"
    auth_source: str = "dev_jwt"


def _parse_role_mapping(raw_json: str) -> dict[str, list[str]]:
    if not raw_json:
        return {}
    try:
        parsed = json.loads(raw_json)
    except json.JSONDecodeError:
        return {}
    out: dict[str, list[str]] = {}
    if isinstance(parsed, dict):
        for grp, role_val in parsed.items():
            if isinstance(role_val, str) and role_val in ALL_ROLES:
                out[str(grp)] = [role_val]
            elif isinstance(role_val, list):
                valid = [str(r) for r in role_val if str(r) in ALL_ROLES]
                if valid:
                    out[str(grp)] = valid
    return out


def map_oidc_roles(payload: dict[str, Any], groups: list[str], mapping_json: str) -> list[str]:
    """Derive APILA RBAC roles from explicit token roles and configured IdP group mappings."""
    roles: set[str] = set()
    for r in payload.get("roles", []) or []:
        if str(r) in ALL_ROLES:
            roles.add(str(r))
    mapping = _parse_role_mapping(mapping_json)
    for g in groups:
        for role in mapping.get(g, []):
            roles.add(role)
    if not roles:
        roles.add("VIEWER")
    return sorted(roles)


def _fetch_jwks_url(issuer: str, explicit_url: str, ttl: int, transport: httpx.BaseTransport | None = None) -> str:
    if explicit_url:
        return explicit_url
    now = time.monotonic()
    cached = _DISCOVERY_CACHE.get(issuer)
    if cached and cached[0] > now:
        return cached[1]
    well_known = f"{issuer.rstrip('/')}/.well-known/openid-configuration"
    with httpx.Client(transport=transport, timeout=10.0) as client:
        resp = client.get(well_known)
    if resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Failed to fetch OIDC discovery document ({resp.status_code}).",
        )
    jwks_uri = str(resp.json().get("jwks_uri", "")).strip()
    if not jwks_uri:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="OIDC discovery document missing jwks_uri.",
        )
    _DISCOVERY_CACHE[issuer] = (now + ttl, jwks_uri)
    return jwks_uri


def _fetch_jwks(jwks_url: str, ttl: int, force_refresh: bool = False, transport: httpx.BaseTransport | None = None) -> dict[str, Any]:
    now = time.monotonic()
    cached = _JWKS_CACHE.get(jwks_url)
    if not force_refresh and cached and cached[0] > now:
        return cached[1]
    with httpx.Client(transport=transport, timeout=10.0) as client:
        resp = client.get(jwks_url)
    if resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Failed to fetch OIDC JWKS ({resp.status_code}).",
        )
    jwks = resp.json()
    if not isinstance(jwks, dict) or not isinstance(jwks.get("keys"), list):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Invalid OIDC JWKS payload.",
        )
    _JWKS_CACHE[jwks_url] = (now + ttl, jwks)
    return jwks


def verify_oidc_token(
    token: str,
    *,
    transport: httpx.BaseTransport | None = None,
) -> AuthUser:
    """Validate an enterprise OIDC/SSO JWT (iss, aud, exp, nbf, sig, groups -> RBAC/ACL)."""
    settings = get_settings()
    if not settings.oidc_issuer or not settings.oidc_audience:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="OIDC mode requires both OIDC_ISSUER and OIDC_AUDIENCE to be configured.",
        )

    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed authentication token header.",
        ) from exc

    alg = str(header.get("alg", ""))
    allowed_algs = settings.oidc_algorithm_list
    if not alg or alg == "none" or alg not in allowed_algs:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Disallowed JWT signing algorithm: {alg or 'missing'}.",
        )

    payload: dict[str, Any]
    if alg.startswith("HS"):
        if not settings.oidc_hs_secret_ref:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="HMAC OIDC tokens require OIDC_HS_SECRET_REF to be configured.",
            )
        from app.core.secrets import SecretResolutionError, resolve_secret

        try:
            hs_secret = resolve_secret(settings.oidc_hs_secret_ref)
        except SecretResolutionError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Unable to resolve OIDC signing secret.",
            ) from exc
        try:
            payload = jwt.decode(
                token,
                hs_secret,
                algorithms=[alg],
                issuer=settings.oidc_issuer,
                audience=settings.oidc_audience,
                options={"require": ["exp", "sub", "iss", "aud"]},
            )
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired OIDC token.",
            ) from exc
    else:
        kid = header.get("kid")
        jwks_url = _fetch_jwks_url(
            settings.oidc_issuer,
            settings.oidc_jwks_url,
            settings.oidc_jwks_cache_ttl_seconds,
            transport=transport,
        )
        jwks = _fetch_jwks(jwks_url, settings.oidc_jwks_cache_ttl_seconds, transport=transport)
        jwk_data = next((k for k in jwks["keys"] if not kid or k.get("kid") == kid), None)
        if jwk_data is None and kid:
            jwks = _fetch_jwks(jwks_url, settings.oidc_jwks_cache_ttl_seconds, force_refresh=True, transport=transport)
            jwk_data = next((k for k in jwks["keys"] if k.get("kid") == kid), None)
        if jwk_data is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="No matching JWKS key found for token kid.",
            )
        try:
            signing_key = jwt.PyJWK.from_dict(jwk_data).key
            payload = jwt.decode(
                token,
                signing_key,
                algorithms=[alg],
                issuer=settings.oidc_issuer,
                audience=settings.oidc_audience,
                options={"require": ["exp", "sub", "iss", "aud"]},
            )
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired OIDC token.",
            ) from exc

    raw_groups = payload.get(settings.oidc_groups_claim, [])
    if isinstance(raw_groups, str):
        groups = [g.strip() for g in raw_groups.split(",") if g.strip()]
    elif isinstance(raw_groups, list):
        groups = [str(g) for g in raw_groups if g]
    else:
        groups = []

    roles = map_oidc_roles(payload, groups, settings.oidc_role_mapping_json)
    tenant_id = str(payload.get("tenant_id") or payload.get("tid") or settings.default_tenant_id)
    return AuthUser(
        user_id=str(payload["sub"]),
        email=str(payload.get("email") or payload.get("preferred_username") or ""),
        display_name=str(payload.get("name") or payload.get("preferred_username") or payload["sub"]),
        roles=roles,
        acl_groups=groups,
        tenant_id=tenant_id,
        auth_source="oidc",
    )


def create_access_token(user: AuthUser, expires_minutes: int | None = None) -> str:
    settings = get_settings()
    ttl = expires_minutes or settings.jwt_expire_minutes
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user.user_id,
        "email": user.email,
        "name": user.display_name,
        "roles": user.roles,
        "acl_groups": user.acl_groups,
        "tenant_id": user.tenant_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ttl)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> AuthUser:
    settings = get_settings()
    if settings.auth_mode == "oidc":
        return verify_oidc_token(token)
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        ) from exc

    return AuthUser(
        user_id=str(payload["sub"]),
        email=str(payload.get("email", "")),
        display_name=str(payload.get("name", "")),
        roles=list(payload.get("roles", [])),
        acl_groups=list(payload.get("acl_groups", [])),
        tenant_id=str(payload.get("tenant_id") or settings.default_tenant_id),
        auth_source="dev_jwt",
    )


def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthUser:
    if creds is None or not creds.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token required.",
        )
    return decode_access_token(creds.credentials)


def require_roles(*allowed_roles: str):
    allowed = set(allowed_roles)

    def _dependency(user: AuthUser = Depends(get_current_user)) -> AuthUser:
        user_roles = set(user.roles)
        if "PLATFORM_ADMIN" in user_roles or user_roles.intersection(allowed):
            return user
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Insufficient role. Required one of: {sorted(allowed)}",
        )

    return _dependency
