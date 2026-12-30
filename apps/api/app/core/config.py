from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


REPO_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "APILA — Autonomous Product Intelligence & Living Architecture"
    api_prefix: str = "/api/v1"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"

    # Database + tunable pool (Wave A/C)
    database_url: str = "postgresql+psycopg://apila:apila_dev_only@localhost:5432/apila"
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_recycle_seconds: int = 1800
    db_pool_timeout_seconds: int = 30

    # Redis + pool (Wave A/B)
    redis_url: str = "redis://localhost:6379/0"
    redis_max_connections: int = 50

    auth_mode: Literal["dev_jwt", "oidc"] = "dev_jwt"
    jwt_secret_key: str = "replace-with-strong-secret-in-production-dev-only"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480
    oidc_issuer: str = ""
    oidc_audience: str = ""
    oidc_jwks_url: str = ""
    oidc_algorithms: str = "RS256,ES256,HS256"
    oidc_groups_claim: str = "groups"
    oidc_role_mapping_json: str = "{}"
    oidc_jwks_cache_ttl_seconds: int = 3600
    oidc_hs_secret_ref: str = ""  # Optional env:// or vault:// ref for HS256 OIDC tokens

    # Enterprise secrets resolver (env | file | vault)
    vault_addr: str = ""
    vault_token_env: str = "VAULT_TOKEN"
    vault_mount: str = "secret"
    vault_namespace: str = ""
    secret_cache_ttl_seconds: int = 300

    source_mode: Literal["mock", "live", "mixed"] = "mock"
    embedding_provider: Literal["hash", "openai_compatible"] = "hash"
    embedding_base_url: str = ""
    embedding_model: str = "text-embedding-3-small"
    embedding_api_key_ref: str = ""
    embedding_dim: int = 1536
    embedding_dim_strategy: Literal["strict", "pad_normalize"] = "strict"
    log_level: str = "INFO"

    storage_backend: Literal["local", "s3"] = "local"
    storage_local_dir: str = str(REPO_ROOT / ".apila_storage")
    s3_endpoint_url: str = ""
    s3_bucket: str = ""
    s3_region: str = "us-east-1"
    s3_access_key_ref: str = ""
    s3_secret_key_ref: str = ""

    # Pluggable LLM gateway
    llm_provider: Literal["deterministic", "openai_compatible", "registry"] = "deterministic"
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model_default: str = "gpt-4o-mini"
    llm_timeout_seconds: int = 60

    # Observability (Wave A/B)
    metrics_enabled: bool = True
    otel_exporter_otlp_endpoint: str = ""
    otel_service_name: str = "apila-api"

    # Caching, batching & concurrency (Wave A/B/C)
    embedding_cache_ttl_seconds: int = 3600
    search_cache_ttl_seconds: int = 60
    dashboard_cache_ttl_seconds: int = 15
    index_batch_docs: int = 100
    index_chunk_max_chars: int = 1200
    index_chunk_overlap_chars: int = 150
    enable_parallel_stages: bool = False  # Enable for PostgreSQL prod multi-step fan-out

    # Governance & tamper-evident audit (Wave C)
    audit_hash_chain_enabled: bool = True
    worker_max_job_retries: int = 2
    default_tenant_id: str = "default"
    rls_enforce_tenant: bool = False

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def oidc_algorithm_list(self) -> list[str]:
        return [a.strip() for a in self.oidc_algorithms.split(",") if a.strip()]

    @property
    def config_dir(self) -> Path:
        return REPO_ROOT / "config"


@lru_cache
def get_settings() -> Settings:
    return Settings()
