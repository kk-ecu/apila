from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import time
from typing import Any, Callable, Protocol

from app.agent_sdk.contracts import (
    ArtifactRef,
    BudgetSpec,
    ExecutionMetrics,
    PermissionScope,
    TraceContext,
)
from app.agent_sdk.safety import wrap_untrusted_source_data


class ToolPolicyViolation(PermissionError):
    """Raised when an agent attempts to invoke a tool outside its allowlist."""


class BudgetExceededError(RuntimeError):
    """Raised when an agent exceeds its max_tool_calls, max_tokens, or max_cost_usd budget."""


class ToolNotRegisteredError(KeyError):
    """Raised when an agent invokes a tool with no bound adapter in the ToolBroker."""


# ---------------------------------------------------------------------------
# Hexagonal Capability Ports (zero ORM / DB / HTTP imports)
# ---------------------------------------------------------------------------


class TelemetryPort(Protocol):
    def emit_event(self, event_name: str, payload: dict[str, Any]) -> None: ...


class ArtifactPort(Protocol):
    def put_text(self, key: str, content: str, media_type: str = "text/plain") -> ArtifactRef: ...


class LLMPort(Protocol):
    def record_usage(self, input_tokens: int, output_tokens: int, rate_per_k: float) -> tuple[int, int, float]: ...


class NullTelemetryPort:
    def emit_event(self, event_name: str, payload: dict[str, Any]) -> None:
        return None


class DefaultLLMPort:
    """Deterministic metering stub ready to be replaced by a live LLM gateway adapter."""

    def record_usage(self, input_tokens: int, output_tokens: int, rate_per_k: float) -> tuple[int, int, float]:
        cost = round(((input_tokens + output_tokens) / 1000.0) * rate_per_k, 5)
        return input_tokens, output_tokens, cost


@dataclass(frozen=True)
class ToolSpec:
    """Declarative binding of a named tool inside the centralized ToolBroker."""

    name: str
    fn: Callable[..., Any]
    untrusted_output: bool = False
    description: str = ""


class ToolBroker:
    """Single unbypassable policy, budget, timeout, telemetry, and safety proxy.

    No agent should call DB repositories, connectors, or search functions directly.
    Every side-effecting or retrieval call passes through ``broker.call(...)``.
    """

    def __init__(
        self,
        *,
        agent_id: str,
        allowed_tools: list[str] | set[str],
        budget: BudgetSpec,
        permission_scope: PermissionScope,
        trace: TraceContext,
        telemetry: TelemetryPort | None = None,
    ) -> None:
        self.agent_id = agent_id
        self.allowed_tools = frozenset(allowed_tools)
        self.budget = budget
        self.permission_scope = permission_scope
        self.trace = trace
        self.telemetry: TelemetryPort = telemetry or NullTelemetryPort()
        self._registry: dict[str, ToolSpec] = {}

        self.tool_calls: int = 0
        self.tool_failures: int = 0
        self.injection_flags: list[str] = []

    def register(self, spec: ToolSpec) -> None:
        self._registry[spec.name] = spec

    def register_many(self, specs: list[ToolSpec]) -> None:
        for s in specs:
            self.register(s)

    def has_tool(self, name: str) -> bool:
        return name in self._registry

    def _assert_policy_and_budget(self, tool_name: str) -> ToolSpec:
        if tool_name not in self.allowed_tools:
            self.tool_failures += 1
            self.telemetry.emit_event(
                "tool.policy_denied",
                {
                    "agent_id": self.agent_id,
                    "tool": tool_name,
                    "allowed": sorted(self.allowed_tools),
                    "trace_id": self.trace.trace_id,
                },
            )
            raise ToolPolicyViolation(
                f"Agent '{self.agent_id}' is NOT permitted to invoke tool '{tool_name}'. "
                f"Allowed: {sorted(self.allowed_tools)}"
            )

        if self.tool_calls >= self.budget.max_tool_calls:
            self.tool_failures += 1
            raise BudgetExceededError(
                f"Agent '{self.agent_id}' exceeded max_tool_calls budget ({self.budget.max_tool_calls})."
            )

        spec = self._registry.get(tool_name)
        if spec is None:
            self.tool_failures += 1
            raise ToolNotRegisteredError(f"Tool '{tool_name}' is not bound in ToolBroker for '{self.agent_id}'.")
        return spec

    def _sanitize_if_untrusted(self, tool_name: str, result: Any) -> Any:
        if isinstance(result, str):
            wrapped, flags = wrap_untrusted_source_data(f"{tool_name}", result)
            if flags:
                self.injection_flags.extend(flags)
            return wrapped
        return result

    async def acall(self, tool_name: str, **kwargs: Any) -> Any:
        spec = self._assert_policy_and_budget(tool_name)
        self.tool_calls += 1
        t0 = time.perf_counter()
        try:
            if asyncio.iscoroutinefunction(spec.fn):
                result = await asyncio.wait_for(spec.fn(**kwargs), timeout=self.budget.timeout_seconds)
            else:
                result = spec.fn(**kwargs)
            if spec.untrusted_output:
                result = self._sanitize_if_untrusted(tool_name, result)
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
            self.telemetry.emit_event(
                "tool.called",
                {
                    "agent_id": self.agent_id,
                    "tool": tool_name,
                    "latency_ms": latency_ms,
                    "trace_id": self.trace.trace_id,
                    "span_id": self.trace.span_id,
                },
            )
            return result
        except Exception as exc:
            self.tool_failures += 1
            self.telemetry.emit_event(
                "tool.failed",
                {
                    "agent_id": self.agent_id,
                    "tool": tool_name,
                    "error": type(exc).__name__,
                    "trace_id": self.trace.trace_id,
                },
            )
            raise

    def call(self, tool_name: str, **kwargs: Any) -> Any:
        """Synchronous convenience path for pure deterministic/in-process adapters."""
        spec = self._assert_policy_and_budget(tool_name)
        self.tool_calls += 1
        t0 = time.perf_counter()
        try:
            result = spec.fn(**kwargs)
            if spec.untrusted_output:
                result = self._sanitize_if_untrusted(tool_name, result)
            latency_ms = max(1, int((time.perf_counter() - t0) * 1000))
            self.telemetry.emit_event(
                "tool.called",
                {
                    "agent_id": self.agent_id,
                    "tool": tool_name,
                    "latency_ms": latency_ms,
                    "trace_id": self.trace.trace_id,
                    "span_id": self.trace.span_id,
                },
            )
            return result
        except Exception as exc:
            self.tool_failures += 1
            self.telemetry.emit_event(
                "tool.failed",
                {
                    "agent_id": self.agent_id,
                    "tool": tool_name,
                    "error": type(exc).__name__,
                    "trace_id": self.trace.trace_id,
                },
            )
            raise


@dataclass
class AgentContext:
    """Scoped runtime context injected into every pure agent invocation."""

    broker: ToolBroker
    permission_scope: PermissionScope
    budget: BudgetSpec
    trace: TraceContext
    llm: LLMPort = field(default_factory=DefaultLLMPort)
    artifacts: ArtifactPort | None = None
    telemetry: TelemetryPort = field(default_factory=NullTelemetryPort)
    metrics: ExecutionMetrics = field(default_factory=ExecutionMetrics)
    investigation_engine: Any = None

    def charge_usage(self, input_tokens: int, output_tokens: int, rate_per_k: float) -> None:
        in_tok, out_tok, cost = self.llm.record_usage(input_tokens, output_tokens, rate_per_k)
        new_tokens = self.metrics.input_tokens + self.metrics.output_tokens + in_tok + out_tok
        new_cost = round(self.metrics.cost_usd + cost, 5)
        if self.budget.max_tokens > 0 and new_tokens > self.budget.max_tokens:
            raise BudgetExceededError(
                f"Agent '{self.broker.agent_id}' exceeded max_tokens budget ({self.budget.max_tokens})."
            )
        if self.budget.max_cost_usd > 0 and new_cost > self.budget.max_cost_usd:
            raise BudgetExceededError(
                f"Agent '{self.broker.agent_id}' exceeded max_cost_usd budget (${self.budget.max_cost_usd})."
            )
        self.metrics.input_tokens += in_tok
        self.metrics.output_tokens += out_tok
        self.metrics.cost_usd = new_cost

    async def invoke_llm_or_fallback(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        fallback_in_tokens: int,
        fallback_out_tokens: int,
        rate_per_k: float,
    ) -> tuple[str | None, list[str]]:
        """Invoke configured live BYOM LLM and charge real tokens; fall back cleanly when deterministic/unavailable."""
        complete_fn = getattr(self.llm, "complete", None)
        if callable(complete_fn) and getattr(self.llm, "provider", "deterministic") != "deterministic":
            try:
                res = await complete_fn(system_prompt=system_prompt, user_prompt=user_prompt)
                in_tok = int(res.get("input_tokens", 0) or 0) or fallback_in_tokens
                out_tok = int(res.get("output_tokens", 0) or 0) or fallback_out_tokens
                self.charge_usage(in_tok, out_tok, rate_per_k)
                return str(res.get("content", "")), []
            except Exception as exc:
                self.charge_usage(fallback_in_tokens, fallback_out_tokens, rate_per_k)
                return None, [f"Live LLM unavailable ({type(exc).__name__}); used deterministic fallback."]
        self.charge_usage(fallback_in_tokens, fallback_out_tokens, rate_per_k)
        return None, []
