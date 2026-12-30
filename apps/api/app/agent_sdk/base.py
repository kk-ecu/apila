from __future__ import annotations

from abc import ABC, abstractmethod
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import time
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ValidationError

from app.agent_sdk.contracts import (
    ENVELOPE_VERSION,
    AgentError,
    ArtifactRef,
    ExecutionMetrics,
    ResponseEnvelope,
    TaskEnvelope,
)
from app.agent_sdk.ports import (
    AgentContext,
    BudgetExceededError,
    ToolNotRegisteredError,
    ToolPolicyViolation,
)
from app.agent_sdk.schemas import SCHEMA_REGISTRY

TIn = TypeVar("TIn", bound=BaseModel)
TOut = TypeVar("TOut", bound=BaseModel)


@dataclass(frozen=True)
class AgentSpec(Generic[TIn, TOut]):
    """Immutable declarative specification for one reusable, versioned agent."""

    agent_id: str
    role_number: int
    name: str
    version: str
    execution_kind: Literal["deterministic", "hybrid", "llm", "service"]
    model_profile: str | None
    timeout_seconds: int
    max_retries: int
    allowed_tools: tuple[str, ...]
    permission_scope: tuple[str, ...]
    input_schema_ref: str
    output_schema_ref: str
    input_model: type[TIn]
    output_model: type[TOut]
    description: str
    reuse_tier: Literal["tier_1_core", "tier_2_domain", "tier_3_host_bound"] = "tier_2_domain"

    @property
    def agent_ref(self) -> str:
        return f"{self.agent_id}@{self.version}"

    @property
    def input_schema_id(self) -> str:
        return SCHEMA_REGISTRY[self.input_schema_ref][0]

    @property
    def input_schema_version(self) -> str:
        return SCHEMA_REGISTRY[self.input_schema_ref][1]

    @property
    def output_schema_id(self) -> str:
        return SCHEMA_REGISTRY[self.output_schema_ref][0]

    @property
    def output_schema_version(self) -> str:
        return SCHEMA_REGISTRY[self.output_schema_ref][1]


def _classify_error(exc: Exception) -> AgentError:
    if isinstance(exc, ValidationError):
        return AgentError(
            code="OUTPUT_VALIDATION_ERROR",
            category="validation",
            message="Agent output violated declared contract schema.",
            retryable=False,
            details={"errors": exc.errors()[:10]},
        )
    if isinstance(exc, ToolPolicyViolation):
        return AgentError(
            code="TOOL_POLICY_VIOLATION",
            category="policy",
            message=str(exc),
            retryable=False,
        )
    if isinstance(exc, BudgetExceededError):
        return AgentError(
            code="BUDGET_EXCEEDED",
            category="budget",
            message=str(exc),
            retryable=False,
        )
    if isinstance(exc, ToolNotRegisteredError):
        return AgentError(
            code="TOOL_NOT_BOUND",
            category="dependency",
            message=str(exc),
            retryable=False,
        )
    if isinstance(exc, (TimeoutError, asyncio.TimeoutError)):
        return AgentError(
            code="AGENT_TIMEOUT",
            category="timeout",
            message=str(exc) or "Agent execution exceeded timeout budget.",
            retryable=True,
        )
    return AgentError(
        code=type(exc).__name__.upper(),
        category="internal",
        message=str(exc),
        retryable=False,
    )


class BaseAgent(ABC, Generic[TIn, TOut]):
    """Pure, host-agnostic agent base class with fail-fast contract enforcement."""

    spec: AgentSpec[TIn, TOut]

    @abstractmethod
    async def execute(
        self,
        input_data: TIn,
        ctx: AgentContext,
    ) -> tuple[TOut, list[str], list[ArtifactRef]]:
        """Run agent logic using only validated input and injected capability ports."""

    async def invoke(
        self,
        task: TaskEnvelope[Any],
        ctx: AgentContext,
    ) -> ResponseEnvelope[TOut]:
        """Fail-fast runtime wrapper enforcing envelope, schema, timeout, and error contracts."""
        t0 = time.perf_counter()

        def _fail(error: AgentError, status: Literal["failed", "needs_escalation"] = "failed") -> ResponseEnvelope[TOut]:
            elapsed = max(1, int((time.perf_counter() - t0) * 1000))
            metrics = ExecutionMetrics(
                latency_ms=elapsed,
                input_tokens=ctx.metrics.input_tokens,
                output_tokens=ctx.metrics.output_tokens,
                cost_usd=ctx.metrics.cost_usd,
                tool_calls=ctx.broker.tool_calls,
                tool_failures=ctx.broker.tool_failures,
            )
            return ResponseEnvelope[TOut](
                envelope_version=ENVELOPE_VERSION,
                schema_id=self.spec.output_schema_id,
                schema_version=self.spec.output_schema_version,
                execution_id=task.execution_id,
                agent_id=self.spec.agent_id,
                agent_version=self.spec.version,
                status=status,
                output=None,
                artifacts_written=[],
                metrics=metrics,
                trace=task.trace,
                warnings=[],
                error=error,
                completed_at=datetime.now(timezone.utc),
            )

        # 1. Envelope version gate
        if task.envelope_version != ENVELOPE_VERSION:
            return _fail(
                AgentError(
                    code="UNSUPPORTED_ENVELOPE_VERSION",
                    category="validation",
                    message=f"Expected envelope_version '{ENVELOPE_VERSION}', got '{task.envelope_version}'.",
                    retryable=False,
                )
            )

        # 2. Target identity gate
        if task.agent_id != self.spec.agent_id:
            return _fail(
                AgentError(
                    code="AGENT_ID_MISMATCH",
                    category="validation",
                    message=f"Task targets '{task.agent_id}' but handler is '{self.spec.agent_id}'.",
                    retryable=False,
                )
            )

        # 3. Strict input schema validation (fail fast before any tool call)
        try:
            if isinstance(task.payload, self.spec.input_model):
                validated_input = task.payload
            elif isinstance(task.payload, BaseModel):
                validated_input = self.spec.input_model.model_validate(task.payload.model_dump())
            else:
                validated_input = self.spec.input_model.model_validate(task.payload)
        except ValidationError as exc:
            return _fail(
                AgentError(
                    code="INPUT_VALIDATION_ERROR",
                    category="validation",
                    message=f"Input violated {self.spec.input_schema_ref} ({self.spec.input_schema_id}@{self.spec.input_schema_version}).",
                    retryable=False,
                    details={"errors": exc.errors()[:10]},
                )
            )

        # 4. Execute under hard timeout guardrail
        timeout_s = min(task.budget.timeout_seconds, self.spec.timeout_seconds) if task.budget.timeout_seconds else self.spec.timeout_seconds
        try:
            raw_out, warnings, artifacts = await asyncio.wait_for(
                self.execute(validated_input, ctx),
                timeout=timeout_s,
            )
            # 5. Strict output schema validation (never leak malformed outputs downstream)
            validated_output = (
                raw_out
                if isinstance(raw_out, self.spec.output_model)
                else self.spec.output_model.model_validate(raw_out)
            )
        except Exception as exc:
            err = _classify_error(exc)
            status: Literal["failed", "needs_escalation"] = (
                "needs_escalation" if err.category == "policy" else "failed"
            )
            return _fail(err, status=status)

        elapsed = max(1, int((time.perf_counter() - t0) * 1000))
        metrics = ExecutionMetrics(
            latency_ms=elapsed,
            input_tokens=ctx.metrics.input_tokens,
            output_tokens=ctx.metrics.output_tokens,
            cost_usd=ctx.metrics.cost_usd,
            tool_calls=ctx.broker.tool_calls,
            tool_failures=ctx.broker.tool_failures,
        )
        return ResponseEnvelope[TOut](
            envelope_version=ENVELOPE_VERSION,
            schema_id=self.spec.output_schema_id,
            schema_version=self.spec.output_schema_version,
            execution_id=task.execution_id,
            agent_id=self.spec.agent_id,
            agent_version=self.spec.version,
            status="succeeded",
            output=validated_output,
            artifacts_written=artifacts,
            metrics=metrics,
            trace=task.trace,
            warnings=warnings,
            error=None,
            completed_at=datetime.now(timezone.utc),
        )

    def agent_card(self) -> dict[str, Any]:
        """Generate an A2A-compatible Agent Card for cross-platform discovery."""
        s = self.spec
        return {
            "agent_id": s.agent_id,
            "agent_ref": s.agent_ref,
            "version": s.version,
            "name": s.name,
            "description": s.description,
            "execution_kind": s.execution_kind,
            "reuse_tier": s.reuse_tier,
            "model_profile": s.model_profile,
            "envelope_version": ENVELOPE_VERSION,
            "capabilities": {
                "streaming": False,
                "idempotent_key_supported": True,
                "artifact_refs_supported": True,
                "untrusted_data_isolation": True,
                "strict_json_schema": True,
            },
            "governance": {
                "allowed_tools": list(s.allowed_tools),
                "permission_scope": list(s.permission_scope),
                "timeout_seconds": s.timeout_seconds,
                "max_retries": s.max_retries,
            },
            "contracts": {
                "input": {
                    "ref": s.input_schema_ref,
                    "schema_id": s.input_schema_id,
                    "schema_version": s.input_schema_version,
                    "json_schema": s.input_model.model_json_schema(),
                },
                "output": {
                    "ref": s.output_schema_ref,
                    "schema_id": s.output_schema_id,
                    "schema_version": s.output_schema_version,
                    "json_schema": s.output_model.model_json_schema(),
                },
            },
        }
