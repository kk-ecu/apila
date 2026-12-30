from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from app.agent_sdk.investigation import InvestigationEngine, InvestigationMode, NativeIterativeEngine
from app.modules.agents.deepagents_adapter import DeepAgentsMCPEngine


@dataclass(frozen=True)
class EscalationPolicy:
    """Declarative rule set deciding when to escalate from fast/iterative to deep investigation."""

    escalate_on_conflicts: int = 2
    escalate_on_gaps: int = 2
    escalate_below_coverage_pct: float = 75.0


def select_investigation_mode(
    requested_mode: InvestigationMode = "single_pass",
    *,
    deep_mode: bool = False,
    conflicts_count: int = 0,
    unresolved_gaps: int = 0,
    coverage_pct: float | None = None,
    policy: EscalationPolicy | None = None,
) -> tuple[InvestigationMode, str]:
    """Choose execution tier transparently, recording why escalation happened."""
    pol = policy or EscalationPolicy()
    if deep_mode:
        return "deep", "explicit_deep_mode_flag"
    if requested_mode == "deep":
        return "deep", "workflow_or_request_deep_mode"
    if conflicts_count >= pol.escalate_on_conflicts:
        return "deep", f"auto_escalated_conflicts_{conflicts_count}"
    if unresolved_gaps >= pol.escalate_on_gaps:
        return "deep", f"auto_escalated_gaps_{unresolved_gaps}"
    if coverage_pct is not None and coverage_pct < pol.escalate_below_coverage_pct:
        return "deep", f"auto_escalated_low_coverage_{coverage_pct:.1f}"
    if requested_mode == "iterative":
        return "iterative", "workflow_or_request_iterative_mode"
    return "single_pass", "default_fast_single_pass"


def build_investigation_engine(
    mode: InvestigationMode,
    *,
    mcp_tool_executor: Callable[[str, dict[str, Any]], dict[str, Any]] | None = None,
    harness_factory: Callable[[list[Callable[..., Any]], str], Any] | None = None,
) -> InvestigationEngine:
    """Construct the appropriate engine behind the shared InvestigationEngine port."""
    native = NativeIterativeEngine()
    if mode == "deep":
        return DeepAgentsMCPEngine(
            fallback_engine=native,
            harness_factory=harness_factory,
            mcp_tool_executor=mcp_tool_executor,
        )
    return native
