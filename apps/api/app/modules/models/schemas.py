from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ProviderType = Literal[
    "deterministic",
    "openai_compatible",
    "ollama",
    "openrouter",
    "azure_foundry",
    "azure_openai",
    "copilot_sdk",
    "litellm",
]

AuthType = Literal["none", "bearer", "api_key", "entra_id", "env_token"]

DataClassification = Literal["public", "internal", "confidential", "restricted"]

ALLOWED_SECRET_PREFIXES = ("env://", "vault://", "arn:", "secret://")


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ModelEntry(StrictModel):
    id: str = Field(..., min_length=1)
    display_name: str = ""
    context_window: int = Field(default=128000, ge=256)
    input_cost_per_1k: float = Field(default=0.0, ge=0.0)
    output_cost_per_1k: float = Field(default=0.0, ge=0.0)
    supports_json_mode: bool = True
    supports_tools: bool = True
    tags: list[str] = Field(default_factory=list)


class ProviderConfig(StrictModel):
    id: str = Field(..., min_length=1, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    name: str = Field(..., min_length=1)
    provider_type: ProviderType
    base_url: str = ""
    auth_type: AuthType = "none"
    api_key_header: str = "api-key"
    api_version: str = ""
    secret_ref: str = ""
    extra_headers: dict[str, str] = Field(default_factory=dict)
    timeout_seconds: int = Field(default=60, ge=1, le=600)
    enabled: bool = True
    allowed_classifications: list[DataClassification] = Field(
        default_factory=lambda: ["public", "internal"]
    )
    default_model: str = ""
    models: list[ModelEntry] = Field(default_factory=list)
    notes: str = ""

    @field_validator("secret_ref")
    @classmethod
    def _reject_plaintext_secret(cls, value: str) -> str:
        val = (value or "").strip()
        if not val:
            return ""
        if not val.startswith(ALLOWED_SECRET_PREFIXES):
            raise ValueError(
                "Raw secrets are forbidden. Use a secret reference URI: "
                f"{', '.join(ALLOWED_SECRET_PREFIXES)}"
            )
        return val


class ProviderPatch(StrictModel):
    name: str | None = None
    base_url: str | None = None
    auth_type: AuthType | None = None
    api_key_header: str | None = None
    api_version: str | None = None
    secret_ref: str | None = None
    extra_headers: dict[str, str] | None = None
    timeout_seconds: int | None = Field(default=None, ge=1, le=600)
    enabled: bool | None = None
    allowed_classifications: list[DataClassification] | None = None
    default_model: str | None = None
    models: list[ModelEntry] | None = None
    notes: str | None = None

    @field_validator("secret_ref")
    @classmethod
    def _reject_plaintext_secret(cls, value: str | None) -> str | None:
        if value is None:
            return None
        val = value.strip()
        if not val:
            return ""
        if not val.startswith(ALLOWED_SECRET_PREFIXES):
            raise ValueError(
                "Raw secrets are forbidden. Use a secret reference URI: "
                f"{', '.join(ALLOWED_SECRET_PREFIXES)}"
            )
        return val


class FallbackTarget(StrictModel):
    provider_id: str
    model: str | None = None


class ProfileRoute(StrictModel):
    provider_id: str
    model: str | None = None
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_tokens: int = Field(default=2048, ge=1, le=65536)
    fallback_chain: list[FallbackTarget] = Field(default_factory=list)


class ModelSelectionOverride(StrictModel):
    """Per-run or per-request user model preference override."""

    provider_id: str | None = None
    model: str | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_tokens: int | None = Field(default=None, ge=1, le=65536)
    fallback_chain: list[FallbackTarget] | None = None


class ModelRoutingConfig(StrictModel):
    default_provider: str = "deterministic"
    default_model: str = "deterministic-meter"
    enforce_classification_policy: bool = True
    fallback_chain: list[FallbackTarget] = Field(default_factory=list)
    profile_routes: dict[str, ProfileRoute] = Field(default_factory=dict)
    agent_overrides: dict[str, ProfileRoute] = Field(default_factory=dict)


class ResolvedModelTarget(StrictModel):
    provider_id: str
    provider_type: ProviderType
    model: str
    temperature: float = 0.0
    max_tokens: int = 2048
    resolution_source: Literal["user_override", "agent_override", "profile_route", "global_default"]
    data_classification: DataClassification
    fallback_chain: list[FallbackTarget] = Field(default_factory=list)


class ProviderTestResult(StrictModel):
    provider_id: str
    provider_type: ProviderType
    ok: bool
    status: Literal["healthy", "degraded", "unavailable", "error"]
    latency_ms: int = 0
    discovered_models: list[str] = Field(default_factory=list)
    message: str = ""


class ResolveRequest(StrictModel):
    agent_id: str | None = None
    model_profile: str | None = None
    data_classification: DataClassification = "internal"
    override: ModelSelectionOverride | None = None


class CompletionRequest(StrictModel):
    system_prompt: str = "You are a helpful enterprise architecture assistant."
    user_prompt: str = Field(..., min_length=1)
    agent_id: str | None = None
    model_profile: str | None = None
    data_classification: DataClassification = "internal"
    override: ModelSelectionOverride | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
