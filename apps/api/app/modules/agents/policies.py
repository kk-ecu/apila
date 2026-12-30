from __future__ import annotations

from typing import Any

from app.agent_sdk.ports import ToolPolicyViolation
from app.agent_sdk.safety import detect_prompt_injection, wrap_untrusted_source_data


class ToolAllowlistGuard:
    """Backward-compatible allowlist guard accepting AgentDefinition ORM or AgentSpec.

    Note: In runtime execution, ToolBroker enforces allowlists centrally so agents
    cannot bypass policy checks.
    """

    @staticmethod
    def assert_allowed(agent: Any, tool_name: str) -> None:
        allowed = set(getattr(agent, "allowed_tools", None) or [])
        agent_id = getattr(agent, "agent_id", None) or getattr(agent, "id", "unknown")
        if tool_name not in allowed:
            raise ToolPolicyViolation(
                f"Agent '{agent_id}' is NOT permitted to invoke tool '{tool_name}'. Allowed: {sorted(allowed)}"
            )


__all__ = [
    "ToolAllowlistGuard",
    "ToolPolicyViolation",
    "detect_prompt_injection",
    "wrap_untrusted_source_data",
]
