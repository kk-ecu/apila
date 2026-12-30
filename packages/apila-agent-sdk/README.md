# `apila-agent-sdk` (v1.0.0)

Pure, host-agnostic, zero-database multi-agent SDK extracted from **APILA** (*Autonomous Product Intelligence & Living Architecture*).

## Zero Host Dependencies
- Only requires `pydantic>=2.9.0` and `pyyaml>=6.0.2`.
- Enforced by AST CI test: **zero** imports of `sqlalchemy`, `fastapi`, `starlette`, `redis`, `alembic`, or APILA host modules.

## Build Standalone Source Bundle
The canonical single source of truth lives in `apps/api/app/agent_sdk/`. Build a standalone redistributable archive (with imports rewritten to `apila_agent_sdk`) at any time:

```bash
cd apps/api && .venv/bin/python scripts/package_agent_sdk.py
```

This verifies the Hexagonal import boundary and outputs `packages/apila-agent-sdk/dist/apila-agent-sdk-1.0.0.tar.gz`.

## Standalone Usage Example

```python
import asyncio
from apila_agent_sdk import (
    AgentContext, BudgetSpec, PermissionScope,
    TaskEnvelope, ToolBroker, ToolSpec, TraceContext,
    build_default_registry,
)
from apila_agent_sdk.schemas import ConflictInput, ResearchQuerySpec

async def main():
    agent = build_default_registry().get("conflict_detector_agent", "1.0.0")
    scope = PermissionScope(product_id="policy-1", product_code="LEGAL-POL")
    budget = BudgetSpec(timeout_seconds=30, max_tool_calls=10)
    trace = TraceContext(correlation_id="legal-check-01")
    broker = ToolBroker(
        agent_id=agent.spec.agent_id,
        allowed_tools=list(agent.spec.allowed_tools),
        budget=budget,
        permission_scope=scope,
        trace=trace,
    )
    broker.register(ToolSpec("trace.get_lineage", lambda **_: {"conflict_edges_found": 0}))
    broker.register(ToolSpec("trace.hybrid_search", lambda **_: []))
    ctx = AgentContext(broker=broker, permission_scope=scope, budget=budget, trace=trace)
    task = TaskEnvelope(
        agent_id=agent.spec.agent_id,
        agent_version=agent.spec.version,
        permission_scope=scope,
        payload=ConflictInput(product_code="LEGAL-POL", conflict_probes=[]),
    )
    resp = await agent.invoke(task, ctx)
    print(resp.status, resp.output)

asyncio.run(main())
```
