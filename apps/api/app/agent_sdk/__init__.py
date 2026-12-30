"""Pure, host-agnostic APILA Agent SDK.

Architectural invariant (enforced by tests):
No module in ``app.agent_sdk`` may import ``sqlalchemy``, ``fastapi``,
``starlette``, ``app.models``, ``app.core``, or ``app.modules``.
"""

from app.agent_sdk.base import AgentSpec, BaseAgent
from app.agent_sdk.contracts import (
    ENVELOPE_VERSION,
    AgentError,
    ArtifactRef,
    BudgetSpec,
    DataSafety,
    ExecutionMetrics,
    PermissionScope,
    ResponseEnvelope,
    TaskEnvelope,
    TraceContext,
)
from app.agent_sdk.entailment import (
    EntailmentResult,
    EntailmentVerdict,
    verify_claim_deterministic,
    verify_claim_entailment,
)
from app.agent_sdk.investigation import (
    HopRecord,
    InvestigationEngine,
    InvestigationInput,
    InvestigationResult,
    NativeIterativeEngine,
)
from app.agent_sdk.ports import AgentContext, ToolBroker, ToolPolicyViolation, ToolSpec
from app.agent_sdk.registry import AgentRegistry, build_default_registry
from app.agent_sdk.safety import detect_prompt_injection, wrap_untrusted_source_data
from app.agent_sdk.schemas import SCHEMA_REGISTRY, export_json_schemas

__all__ = [
    "ENVELOPE_VERSION",
    "AgentContext",
    "AgentError",
    "AgentRegistry",
    "AgentSpec",
    "ArtifactRef",
    "BaseAgent",
    "BudgetSpec",
    "DataSafety",
    "EntailmentResult",
    "EntailmentVerdict",
    "ExecutionMetrics",
    "HopRecord",
    "InvestigationEngine",
    "InvestigationInput",
    "InvestigationResult",
    "NativeIterativeEngine",
    "PermissionScope",
    "ResponseEnvelope",
    "SCHEMA_REGISTRY",
    "TaskEnvelope",
    "ToolBroker",
    "ToolPolicyViolation",
    "ToolSpec",
    "TraceContext",
    "build_default_registry",
    "detect_prompt_injection",
    "export_json_schemas",
    "verify_claim_deterministic",
    "verify_claim_entailment",
    "wrap_untrusted_source_data",
]
