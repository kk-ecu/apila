from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Generic, Literal, TypeVar
import uuid

from pydantic import BaseModel, ConfigDict, Field

ENVELOPE_VERSION: Literal["1.0"] = "1.0"

TIn = TypeVar("TIn")
TOut = TypeVar("TOut")


def _canonical_json(value: Any) -> str:
    if isinstance(value, BaseModel):
        value = value.model_dump(mode="json")
    return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)


class TraceContext(BaseModel):
    """W3C / OpenTelemetry-compatible correlation context carried across boundaries."""

    model_config = ConfigDict(extra="forbid")

    trace_id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    span_id: str = Field(default_factory=lambda: uuid.uuid4().hex[:16])
    parent_span_id: str | None = None
    correlation_id: str = Field(default_factory=lambda: f"corr-{uuid.uuid4().hex[:12]}")
    causation_id: str | None = None


class ArtifactRef(BaseModel):
    """Lightweight immutable pointer to out-of-band storage (prevents multi-MB inline blobs)."""

    model_config = ConfigDict(extra="forbid")

    uri: str
    media_type: str = "application/json"
    sha256: str = ""
    size_bytes: int = 0
    label: str | None = None


class AgentError(BaseModel):
    """Structured machine-readable error enabling deterministic retry/escalation policy."""

    model_config = ConfigDict(extra="forbid")

    code: str
    category: Literal["validation", "policy", "timeout", "dependency", "budget", "not_found", "internal"]
    message: str
    retryable: bool = False
    details: dict[str, Any] = Field(default_factory=dict)


class PermissionScope(BaseModel):
    """Scoped authorization context injected by the host; agents never own credentials."""

    model_config = ConfigDict(extra="forbid")

    tenant_id: str = "default"
    product_id: str
    product_code: str = ""
    allowed_connector_ids: list[str] = Field(default_factory=list)
    caller_acl_groups: list[str] = Field(default_factory=list)
    caller_subject: str = "system"
    can_write_external: bool = False


class DataSafety(BaseModel):
    """Prompt-injection framing and untrusted-data provenance metadata."""

    model_config = ConfigDict(extra="forbid")

    contains_untrusted_source_text: bool = True
    prompt_framing_policy: Literal["delimited_data_only"] = "delimited_data_only"
    injection_flags: list[str] = Field(default_factory=list)


class BudgetSpec(BaseModel):
    """Hard execution guardrails enforced by the runtime and ToolBroker."""

    model_config = ConfigDict(extra="forbid")

    timeout_seconds: int = Field(default=180, ge=1, le=3600)
    max_tokens: int = Field(default=16000, ge=0)
    max_cost_usd: float = Field(default=0.50, ge=0.0)
    max_tool_calls: int = Field(default=64, ge=0)


class ExecutionMetrics(BaseModel):
    """Observable execution telemetry returned with every invocation."""

    model_config = ConfigDict(extra="forbid")

    latency_ms: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    tool_calls: int = 0
    tool_failures: int = 0
    cache_hit: bool = False


class TaskEnvelope(BaseModel, Generic[TIn]):
    """Standard, strictly typed, versioned request envelope for any APILA agent."""

    model_config = ConfigDict(extra="forbid")

    envelope_version: str = ENVELOPE_VERSION
    schema_id: str = "apila.generic.input"
    schema_version: str = "1.0.0"
    execution_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    run_id: str = ""
    agent_id: str
    agent_version: str = "1.0.0"
    parent_execution_id: str | None = None
    stage_name: str = "standalone"
    attempt: int = Field(default=1, ge=1)
    idempotency_key: str = ""
    permission_scope: PermissionScope
    data_safety: DataSafety = Field(default_factory=DataSafety)
    budget: BudgetSpec = Field(default_factory=BudgetSpec)
    trace: TraceContext = Field(default_factory=TraceContext)
    payload: TIn
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def agent_ref(self) -> str:
        return f"{self.agent_id}@{self.agent_version}"

    @staticmethod
    def make_idempotency_key(
        run_id: str,
        stage: str,
        agent_id: str,
        payload: Any,
        *,
        agent_version: str = "1.0.0",
        scope_id: str = "",
    ) -> str:
        """Compute deterministic SHA-256 key over agent version, scope, and actual typed input."""
        raw = _canonical_json(
            {
                "v": ENVELOPE_VERSION,
                "run": run_id,
                "stage": stage,
                "agent": f"{agent_id}@{agent_version}",
                "scope": scope_id,
                "payload": payload,
            }
        )
        return "sha256:" + hashlib.sha256(raw.encode("utf-8")).hexdigest()


class ResponseEnvelope(BaseModel, Generic[TOut]):
    """Standard, strictly typed, versioned response envelope returned by every APILA agent."""

    model_config = ConfigDict(extra="forbid")

    envelope_version: str = ENVELOPE_VERSION
    schema_id: str = "apila.generic.output"
    schema_version: str = "1.0.0"
    execution_id: str
    agent_id: str
    agent_version: str = "1.0.0"
    status: Literal["succeeded", "failed", "partial", "needs_escalation"]
    output: TOut | None = None
    artifacts_written: list[ArtifactRef] = Field(default_factory=list)
    metrics: ExecutionMetrics = Field(default_factory=ExecutionMetrics)
    trace: TraceContext = Field(default_factory=TraceContext)
    warnings: list[str] = Field(default_factory=list)
    error: AgentError | None = None
    completed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def agent_ref(self) -> str:
        return f"{self.agent_id}@{self.agent_version}"

    def output_dict(self) -> dict[str, Any]:
        if self.output is None:
            return {}
        if isinstance(self.output, BaseModel):
            return self.output.model_dump(mode="json")
        if isinstance(self.output, dict):
            return dict(self.output)
        return {"value": self.output}


AnyTaskEnvelope = TaskEnvelope[dict[str, Any]]
AnyResponseEnvelope = ResponseEnvelope[dict[str, Any]]
