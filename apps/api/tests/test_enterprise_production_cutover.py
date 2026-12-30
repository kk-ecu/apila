from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi import HTTPException
import httpx
import jwt
import pytest

from app.core import config as config_mod
from app.core.db import SessionLocal, apply_tenant_rls_context
from app.core.secrets import (
    SecretResolutionError,
    clear_secret_cache,
    mask_secret_ref,
    resolve_secret,
)
from app.core.security import (
    clear_oidc_caches,
    map_oidc_roles,
    verify_oidc_token,
)
from app.modules.connectors.adapters.confluence import ConfluenceConnector
from app.modules.connectors.adapters.jira import JiraConnector
from app.modules.connectors.adapters.mock.mock_connectors import MockEnterpriseConnector
from app.modules.connectors.adapters.sharepoint import SharePointConnector
from app.modules.connectors.adapters.storage import (
    LocalArtifactStore,
    S3ArtifactStore,
    get_artifact_store,
)
from app.modules.connectors.sync_service import resolve_adapter
from app.modules.trace.indexing import _gateway_embed, embed_text


def _reset_settings(monkeypatch, **env_vars):
    for k, v in env_vars.items():
        if v is None:
            monkeypatch.delenv(k, raising=False)
        else:
            monkeypatch.setenv(k, str(v))
    config_mod.get_settings.cache_clear()
    clear_secret_cache()
    clear_oidc_caches()


def test_secret_resolver_env_file_vault_and_fail_closed(monkeypatch, tmp_path: Path):
    secret_val = "unit-test-secret-value-9876"
    monkeypatch.setenv("APILA_TEST_TOKEN", secret_val)
    monkeypatch.setenv("VAULT_TOKEN", "vault-dev-token")
    _reset_settings(
        monkeypatch,
        VAULT_ADDR="https://vault.internal:8200",
        SECRET_CACHE_TTL_SECONDS="60",
    )

    # env://
    assert resolve_secret("env://APILA_TEST_TOKEN") == secret_val
    assert mask_secret_ref("env://APILA_TEST_TOKEN") == "env://APILA_TEST_TOKEN"
    assert mask_secret_ref("raw-secret-never-return") == "masked://non-uri-secret"

    # file://
    secret_file = tmp_path / "tok.txt"
    secret_file.write_text(f"{secret_val}\n", encoding="utf-8")
    assert resolve_secret(f"file://{secret_file}") == secret_val

    # vault:// KV v2 via mocked transport
    seen = {}

    def vault_handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["token"] = request.headers.get("X-Vault-Token")
        return httpx.Response(200, json={"data": {"data": {"api_token": "vault-resolved-tok"}}})

    transport = httpx.MockTransport(vault_handler)
    resolved = resolve_secret(
        "vault://apila/prod/confluence#api_token",
        use_cache=False,
        transport=transport,
    )
    assert resolved == "vault-resolved-tok"
    assert seen["url"] == "https://vault.internal:8200/v1/apila/data/prod/confluence"
    assert seen["token"] == "vault-dev-token"

    # Fail-closed checks (missing env, unsupported scheme, Vault 404 without secret leak)
    with pytest.raises(SecretResolutionError):
        resolve_secret("env://NON_EXISTENT_APILA_VAR")
    with pytest.raises(SecretResolutionError):
        resolve_secret("raw://unsupported")
    with pytest.raises(SecretResolutionError, match="HTTP 404"):
        resolve_secret(
            "vault://apila/prod/missing#token",
            use_cache=False,
            transport=httpx.MockTransport(lambda _: httpx.Response(404, text="not found")),
        )

    config_mod.get_settings.cache_clear()


def test_resolve_adapter_returns_real_connectors_and_mock(monkeypatch):
    monkeypatch.setenv("APILA_CONF_TOK", "conf-tok")
    monkeypatch.setenv("APILA_JIRA_TOK", "jira-tok")
    monkeypatch.setenv("APILA_SP_TOK", "sp-tok")
    _reset_settings(monkeypatch)

    mock_conn = SimpleNamespace(is_mock=True, connector_type="confluence", secret_ref="", base_url="", rate_limit_rpm=60, config={})
    assert isinstance(resolve_adapter(mock_conn), MockEnterpriseConnector)

    conf = SimpleNamespace(
        is_mock=False,
        connector_type="confluence",
        secret_ref="env://APILA_CONF_TOK",
        base_url="https://corp.atlassian.net/wiki",
        rate_limit_rpm=120,
        config={"email": "svc@corp.local"},
    )
    assert isinstance(resolve_adapter(conf), ConfluenceConnector)

    jira = SimpleNamespace(
        is_mock=False,
        connector_type="jira",
        secret_ref="env://APILA_JIRA_TOK",
        base_url="https://corp.atlassian.net",
        rate_limit_rpm=180,
        config={"email": "svc@corp.local"},
    )
    assert isinstance(resolve_adapter(jira), JiraConnector)

    sp = SimpleNamespace(
        is_mock=False,
        connector_type="sharepoint",
        secret_ref="env://APILA_SP_TOK",
        base_url="https://graph.microsoft.com/v1.0",
        rate_limit_rpm=90,
        config={},
    )
    assert isinstance(resolve_adapter(sp), SharePointConnector)

    bad = SimpleNamespace(
        is_mock=False,
        connector_type="unknown_source",
        secret_ref="env://APILA_CONF_TOK",
        base_url="https://example.invalid",
        rate_limit_rpm=60,
        config={},
    )
    with pytest.raises(ValueError, match="Unsupported live connector type"):
        resolve_adapter(bad)

    config_mod.get_settings.cache_clear()


def test_oidc_token_verification_and_group_role_mapping(monkeypatch):
    hs_secret = "super-strong-oidc-test-signing-key-32bytes"
    issuer = "https://idp.example-corp.local"
    audience = "apila-api"
    mapping = {
        "apila-architects": ["ARCHITECT_REVIEWER", "RESEARCHER"],
        "apila-approvers": "PUBLICATION_APPROVER",
    }
    monkeypatch.setenv("APILA_OIDC_HS_TEST", hs_secret)
    _reset_settings(
        monkeypatch,
        AUTH_MODE="oidc",
        OIDC_ISSUER=issuer,
        OIDC_AUDIENCE=audience,
        OIDC_ALGORITHMS="RS256,HS256",
        OIDC_HS_SECRET_REF="env://APILA_OIDC_HS_TEST",
        OIDC_GROUPS_CLAIM="groups",
        OIDC_ROLE_MAPPING_JSON=json.dumps(mapping),
    )

    now = datetime.now(timezone.utc)
    good_token = jwt.encode(
        {
            "sub": "u-123",
            "email": "arch@example-corp.local",
            "name": "Priya Nair",
            "iss": issuer,
            "aud": audience,
            "tid": "acme-corp",
            "groups": ["apila-architects", "apila-approvers", "payments-eng"],
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=30)).timestamp()),
        },
        hs_secret,
        algorithm="HS256",
    )
    user = verify_oidc_token(good_token)
    assert user.auth_source == "oidc"
    assert user.tenant_id == "acme-corp"
    assert user.roles == ["ARCHITECT_REVIEWER", "PUBLICATION_APPROVER", "RESEARCHER"]
    assert "payments-eng" in user.acl_groups

    # Fallback VIEWER when no group maps
    assert map_oidc_roles({}, ["random-group"], json.dumps(mapping)) == ["VIEWER"]

    # Wrong issuer -> 401
    bad_iss = jwt.encode(
        {
            "sub": "u-123",
            "iss": "https://evil.example",
            "aud": audience,
            "exp": int((now + timedelta(minutes=30)).timestamp()),
        },
        hs_secret,
        algorithm="HS256",
    )
    with pytest.raises(HTTPException) as exc:
        verify_oidc_token(bad_iss)
    assert exc.value.status_code == 401

    # Expired token -> 401
    expired = jwt.encode(
        {
            "sub": "u-123",
            "iss": issuer,
            "aud": audience,
            "exp": int((now - timedelta(minutes=5)).timestamp()),
        },
        hs_secret,
        algorithm="HS256",
    )
    with pytest.raises(HTTPException) as exc2:
        verify_oidc_token(expired)
    assert exc2.value.status_code == 401

    # Disallowed 'none' algorithm -> 401
    unsigned = jwt.encode({"sub": "u-1", "iss": issuer, "aud": audience, "exp": int((now + timedelta(minutes=5)).timestamp())}, "", algorithm="none")
    with pytest.raises(HTTPException) as exc3:
        verify_oidc_token(unsigned)
    assert exc3.value.status_code == 401

    config_mod.get_settings.cache_clear()


def test_gateway_embedding_provider_and_dim_guard(monkeypatch):
    def embed_ok(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("Authorization") == "Bearer embed-key"
        return httpx.Response(200, json={"data": [{"embedding": [0.1, 0.2, 0.3, 0.4]}]})

    vec = _gateway_embed(
        "hello world",
        4,
        base_url="https://embed.internal/v1",
        model="text-embedding-3-small",
        api_key="embed-key",
        transport=httpx.MockTransport(embed_ok),
    )
    assert vec == [0.1, 0.2, 0.3, 0.4]

    with pytest.raises(ValueError, match="dimension mismatch"):
        _gateway_embed(
            "hello world",
            8,
            base_url="https://embed.internal/v1",
            model="text-embedding-3-small",
            api_key="embed-key",
            transport=httpx.MockTransport(embed_ok),
        )

    # Full embed_text() wrapper via config
    monkeypatch.setenv("APILA_EMBED_KEY", "embed-key")
    _reset_settings(
        monkeypatch,
        EMBEDDING_PROVIDER="openai_compatible",
        EMBEDDING_BASE_URL="https://embed.internal/v1",
        EMBEDDING_API_KEY_REF="env://APILA_EMBED_KEY",
        EMBEDDING_DIM="4",
        EMBEDDING_CACHE_TTL_SECONDS="0",
    )
    assert embed_text("hello", use_cache=False, transport=httpx.MockTransport(embed_ok)) == [0.1, 0.2, 0.3, 0.4]
    config_mod.get_settings.cache_clear()


def test_artifact_stores_local_and_s3_with_traversal_guards(tmp_path: Path):
    # Local store
    local = LocalArtifactStore(str(tmp_path))
    key, digest = local.put_text("confluence/PAY-1/v1.txt", "architecture body")
    assert digest.startswith("sha256:")
    assert local.exists(key)
    assert local.get_text(key) == "architecture body"
    with pytest.raises(ValueError):
        local.put_text("../../escape.txt", "nope")
    assert not local.exists("../../escape.txt")

    # In-memory S3 mock client
    objects: dict[str, bytes] = {}

    class FakeBody:
        def __init__(self, data: bytes):
            self._data = data

        def read(self) -> bytes:
            return self._data

    class FakeS3:
        def put_object(self, Bucket, Key, Body, ContentType, Metadata):
            objects[f"{Bucket}/{Key}"] = Body

        def get_object(self, Bucket, Key):
            return {"Body": FakeBody(objects[f"{Bucket}/{Key}"])}

        def head_object(self, Bucket, Key):
            if f"{Bucket}/{Key}" not in objects:
                raise FileNotFoundError(Key)

    s3 = S3ArtifactStore(bucket="apila-prod", client=FakeS3())
    k2, d2 = s3.put_text("exports/dos-1/report.md", "# APILA Dossier")
    assert d2.startswith("sha256:")
    assert s3.exists(k2)
    assert s3.get_text(k2) == "# APILA Dossier"
    assert not s3.exists("exports/missing.md")
    with pytest.raises(ValueError):
        s3.put_text("../bad.md", "nope")

    # Factory default returns LocalArtifactStore
    assert isinstance(get_artifact_store(), LocalArtifactStore)


def test_rls_tenant_context_helper_on_postgres():
    from sqlalchemy import text

    with SessionLocal() as db:
        tid = apply_tenant_rls_context(db, "tenant-acme")
        assert tid == "tenant-acme"
        val = db.scalar(text("SELECT current_setting('app.tenant_id', true)"))
        assert val == "tenant-acme"
        db.rollback()
