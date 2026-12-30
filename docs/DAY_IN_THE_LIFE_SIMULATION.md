# APILA — Full End-to-End "Day in the Life" Simulation (CLI + UI + A2A + MCP)

**Platform:** APILA (*Autonomous Product Intelligence & Living Architecture*)  
**Environment:** Screenshots recaptured live against FastAPI (`http://localhost:8000`, `75` OpenAPI paths / `71` `/api/v1/*`), PostgreSQL 16 + `pgvector` (`38` tables, Alembic `0008_legacy_multi_source_github`), Redis 7, and Next.js 16 Command Centre (`http://localhost:3000`, `19` live page routes proxied via same-origin `/apila-api/*` with zero CORS errors)  
**Transparency:** `SOURCE_MODE=mock` · `LLM_PROVIDER=deterministic` · `AUTH_MODE=dev_jwt` · `STORAGE_BACKEND=local`. All `20` embedded `1280×800` screenshots below (`19` core routes + bonus `20-overview-light-mode.png`) were freshly recaptured from the current **post-UX-simplification** build featuring Dual **Dark + Light** themes, calm **8-item `Workspace` / `Admin` nav**, unified `SubTabs`, live `/me` Account Menu (`PN`), GitHub in Quick Setup & `/workspace`, concise status badges (`Live Data` / `Sample`), mobile `390×844` drawer parity, and **`112/112` passing pytest checks across `22` suites** *(CLI JSON snippets reflect representative sample outputs captured on the same `PAY-CORE` mock seed; live counts in screenshots reflect the current accumulated DB)*.

---

## 0. Does APILA Have an Agentic Interop Layer (A2A, MCP, SDK)?

**Yes — all three front doors (Human UI, CLI/API, and External AI Agents) are live right now** and route through the exact same `ToolBroker`, SQL ACLs, and `ModelProviderRegistry`:

| Layer | Live Endpoint / Artifact | UI Screen | Status |
| :--- | :--- | :--- | :--- |
| **A2A Discovery** | `GET /.well-known/agent.json` (`19` agents, `a2a-discovery/1.0`) | `/agents` → **A2A Agent Registry (19)** | **Live** |
| **A2A Agent Cards** | `GET /api/v1/agents/{id}/card` | `/agents` → **Card & Test** modal | **Live** |
| **A2A Standalone Invoke** | `POST /api/v1/agents/{id}/invoke` | `/agents` → **Card & Test** → **Invoke Agent** | **Live** |
| **MCP JSON-RPC 2.0** | `GET /api/v1/mcp/tools` · `POST /api/v1/mcp` (+ stdio) | `/agents` → **MCP Tool Playground (5)** | **Live** |
| **Standalone SDK** | `packages/apila-agent-sdk/dist/apila-agent-sdk-1.0.0.tar.gz` | Pure Python (`tier_1_core`, zero FastAPI/ORM) | **Live** |
| **Tier-2 DeepAgents** | `deepagents_adapter.py` (`pip install .[deepagents]`) | `/workspace` → **Deep Investigation** | **Optional extra** |

```mermaid
flowchart LR
  H["Human User\n(Next.js 16 UI · 19 live routes)"] --> P["Same-Origin Proxy\n/apila-api/*"]
  P --> API["APILA FastAPI Core\n(75 OpenAPI Paths)"]
  CLI["Engineer / CI\n(curl · scripts · make)"] --> API
  EXT["External AI Agents\n(Cursor · Claude · Copilot · A2A)"] --> A2A["A2A Layer\n/.well-known/agent.json\n/agents/{id}/invoke"]
  EXT --> MCP["MCP JSON-RPC 2.0\n/api/v1/mcp · stdio"]
  A2A --> API
  MCP --> API
  API --> GOV["ToolBroker · ModelRegistry\nSQL ACL · Untrusted Framing"]
  GOV --> CORE["Trace · Plumbline · Studio\nPostgreSQL + pgvector · Redis"]
```

---

## 1. 08:30 — Morning Health, Auth, Quick Setup & Drift Triage

### CLI Input
```bash
curl -s http://localhost:8000/health | jq .
TOKEN=$(curl -s -X POST http://localhost:8000/api/v1/auth/dev-token \
  -H "Content-Type: application/json" -d '{}' | jq -r .access_token)
curl -s http://localhost:8000/api/v1/dashboard/overview -H "Authorization: Bearer $TOKEN" | jq .
curl -s http://localhost:8000/api/v1/connectors -H "Authorization: Bearer $TOKEN" | jq '[.[] | {name, status}]'
curl -s http://localhost:8000/api/v1/monitoring/changes -H "Authorization: Bearer $TOKEN" | jq '.[0]'
```

### Real Captured CLI Output
```json
// GET /health -> HTTP 200
{ "postgres": "up", "redis": "up" }

// GET /api/v1/dashboard/overview -> HTTP 200
{
  "source_mode": "mock",
  "active_research_runs": 31,
  "total_products": 17,
  "indexed_documents": 10,
  "connectors_total": 4,
  "connectors_healthy": 2,
  "agents_enabled": 19,
  "total_run_cost_usd": 10.9177
}

// GET /api/v1/monitoring/changes -> .[0]
{
  "event_type": "issue_changed",
  "summary": "PAY-999 changed Kafka idempotency retention timeout on settlement API",
  "material_impact": true,
  "assessment_summary": "Material architectural drift detected — queued targeted delta run run-delta-BC5B70.",
  "triggered_run_code": "run-delta-BC5B70"
}
```

### UI Screen Capture — Executive Overview (`/` · **Live DB · Dark + Light Themes**)
Shows the top-bar **Global Product Switcher (`PAY-CORE — Payment Settlement Core`)**, `⌘K` search, theme toggle, live `/me` Account Menu (`PN`), calm **8-item `Workspace` / `Admin` nav** with collapsible `+ Admin Tools (5)`, **Quick Setup Wizard** button, **`Live Data`** badge, and 4-step workflow guide.

![Executive Overview (Dark Theme) showing live KPIs, Global Product Switcher, Workspace/Admin nav, and Quick Setup Wizard](assets/01-executive-overview.png)

![Executive Overview (Light Theme) showcasing the high-contrast dual-theme Command Centre](assets/20-overview-light-mode.png)

### UI Screen Capture — 60-Second Guided Setup Wizard (`Quick Setup Wizard` modal · **Live DB**)
Lets any new user pick a target product, toggle enforced ingestion sources (including Confluence, Jira, SharePoint, and GitHub), and launch their first dossier in three clicks.

![60-Second Guided Setup Wizard modal selecting a target product](assets/16-onboarding-wizard.png)

---

## 2. 09:15 — Model Providers & Data-Classification Guardrail

### CLI Input
```bash
# Allowed: restricted data -> deterministic local provider (HTTP 200)
curl -s -X POST http://localhost:8000/api/v1/models/resolve \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"agent_id":"researcher_agent","model_profile":"reasoning_high","data_classification":"restricted"}' | jq .

# Blocked: restricted data -> external OpenRouter (HTTP 403 Forbidden)
curl -i -s -X POST http://localhost:8000/api/v1/models/resolve \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"agent_id":"researcher_agent","model_profile":"reasoning_high","data_classification":"restricted","override":{"provider_id":"openrouter","model":"openai/gpt-4.1-mini"}}'
```

### Real Captured CLI Output
```json
// Allowed -> HTTP 200
{ "provider_id": "deterministic", "model": "deterministic-meter" }

// Blocked -> HTTP 403 Forbidden
{
  "detail": "Data classification 'restricted' is NOT allowed on provider 'openrouter'. Allowed classifications: ['public', 'internal']"
}
```

### UI Screen Capture — Models & AI Providers (`/models` · **Live Registry**)
Shows the pinned **Active Global Default Model** banner, all 8 providers, discovery-first local Ollama support (`\$0.00` tags), and the 4-level policy simulator.

![Models & Providers showing active default banner, 8 providers, and 4-level policy simulator](assets/02-models-policy-blocked.png)

---

## 3. 10:00 — Configure, Launch & Observe a Deep Hybrid Research Run

### CLI Input
```bash
RUN=$(curl -s -X POST http://localhost:8000/api/v1/runs \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"product_code":"PAY-CORE","operating_mode":"governed_autonomous_publishing","cost_usd_budget":6.0}' \
  | jq -r .run_code)

curl -s -X POST "http://localhost:8000/api/v1/runs/$RUN/execute?workflow_id=deep_research&investigation_mode=deep&deep_mode=true" \
  -H "Authorization: Bearer $TOKEN" | jq '{workflow_id, investigation_mode, escalation_reason, status}'

curl -s "http://localhost:8000/api/v1/runs/$RUN/checkpoints" -H "Authorization: Bearer $TOKEN" | jq .
```

### UI Screen Capture — Product Research Workspace (`/workspace?workflow=deep_research` · **Live DB**)
Streamlined 3-click launcher with server-enforced source filtering (`resolve_run_source_types()`) and collapsible *Advanced Settings*.

![Product Research Workspace configured for PAY-CORE Deep Investigation](assets/03-workspace-deep-launch.png)

### UI Screen Capture — Live Agent Command Centre (`/runs/run-2026-17C633` · **Live DB**)
Plain-English 5-step progress stepper + `SubTabs` (`Agents & Telemetry` / `Stage Graph`) + live telemetry across all 19 hybrid roles.

![Live Agent Command Centre showing run-2026-17C633 with 5-step stepper, 11 checkpoints, and agent telemetry](assets/04-live-run-command-centre.png)

### UI Screen Capture — Live Workflow DAG (`/runs/run-2026-17C633/workflow` · **Live DB**)
Interactive React Flow graph rendering **`10` live stages** and **`11` persisted PostgreSQL checkpoints** with click-to-inspect right-drawer details.

![Live Workflow Visualisation showing 10 succeeded stages and 11 persisted checkpoints](assets/15-workflow-dag.png)

---

## 4. 11:00 — Agentic Layer: A2A Discovery & Standalone Invoke

### CLI Input
```bash
curl -s http://localhost:8000/.well-known/agent.json | jq '{name, protocol, agents_total: (.agents|length)}'
curl -s http://localhost:8000/api/v1/agents/researcher_agent/card -H "Authorization: Bearer $TOKEN" | jq '{agent_ref, reuse_tier, governance}'

# Note: pass investigation_mode INSIDE payload for standalone invokes
curl -s -X POST http://localhost:8000/api/v1/agents/researcher_agent/invoke \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{
    "product_code": "PAY-CORE",
    "data_classification": "internal",
    "payload": {
      "product_code": "PAY-CORE",
      "investigation_mode": "iterative",
      "max_hops": 2,
      "objective": "Trace idempotency retention across PAYARCH-4120 and PAY-482",
      "seed_queries": ["idempotency retention", "PAY-482"]
    }
  }' | jq '.output'
```

### Real Captured CLI Output
```json
{
  "tracks": ["architecture", "requirements", "jira", "integration"],
  "rework_count": 0,
  "product_code": "PAY-CORE",
  "engine_used": "native_iterative",
  "hops_executed": 2,
  "unique_sources": ["OAS-PAY-2.4", "PAY-482", "PAYARCH-4120"],
  "unresolved_questions": [
    "Detected non-approved or contradictory sources requiring Conflict Detector & Architecture Board review."
  ],
  "scratchpad_ref": {
    "uri": "apila://storage/scratchpads/PAY-CORE/566e4f943e4d-researcher_agent.md",
    "media_type": "text/markdown",
    "size_bytes": 452
  }
}
```

### UI Screen Capture — A2A Agent Registry (`/agents` · **Live DB**)
![A2A Agent Registry displaying 19 decoupled roles with live Card & Test controls](assets/05-a2a-card-and-invoke.png)

---

## 5. 11:30 — Agentic Layer: MCP JSON-RPC 2.0 (Cursor / Claude / Copilot)

### CLI Input
```bash
curl -s http://localhost:8000/api/v1/mcp/tools -H "Authorization: Bearer $TOKEN" | jq '[.tools[].name]'

curl -s -X POST http://localhost:8000/api/v1/mcp \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"trace.get_failed_versions","arguments":{"product_code":"PAY-CORE"}}}' | jq '.result.structuredContent'
```

### Real Captured CLI Output
```json
// GET /api/v1/mcp/tools
["trace.hybrid_search", "trace.list_sources", "trace.get_conflict_edges", "trace.get_failed_versions", "agents.list_cards"]

// tools/call trace.get_failed_versions
{
  "tool": "trace.get_failed_versions",
  "product_code": "PAY-CORE",
  "count": 1,
  "failed_versions": [
    {
      "external_id": "SP-SEC-HSM-09",
      "version_label": "v1.4",
      "extraction_status": "failed",
      "error": "403 Forbidden during mock sync — caller lacks required principal; failed closed."
    }
  ]
}
```

### UI Screen Capture — MCP Tool Playground (`/agents` → **MCP Tool Playground tab** · **Live MCP**)
![Live MCP JSON-RPC 2.0 Tool Playground running trace.get_failed_versions with structured response](assets/06-mcp-playground.png)

---

## 6. 13:00 — Trace, Version Lineage, Conflicts, Gaps, Quality Gates & Publishing

### 6.1 Evidence Explorer (`/evidence` · **Live DB**)
![Evidence Explorer showing 120 live findings scoped to PAY-CORE with SubTabs](assets/07-evidence-explorer.png)

### 6.2 Document Version Comparison (`/versions` · **Live DB**)
Displays live revisions (`14 revisions · 9 links`) across GitHub, OpenAPI, Confluence, SharePoint, and Jira with side-by-side Authority Assessments and lineage graph edges.

![Document Version Comparison showing 14 live revisions, 9 lineage edges, and authority badges](assets/14-version-compare.png)

### 6.3 Conflict Management (`/conflicts` · **Live DB**)
```json
// Live CLI sample: GET /api/v1/conflicts?product_code=PAY-CORE -> .[0]
{
  "conflict_code": "C-001",
  "component": "Idempotency Ledger",
  "severity": "critical",
  "summary": "Idempotency retention differs: 48h (Approved V4) vs. 72h (Jira PAY-482 hotfix).",
  "status": "acknowledged"
}
```
![Conflict Management showing live side-by-side Claim A vs Claim B cards](assets/08-conflicts.png)

### 6.4 Gap Analysis & Bridge Proposals (`/gaps` · **Live DB**)
```json
// Live CLI sample: GET /api/v1/gaps?product_code=PAY-CORE -> .[0]
{
  "gap_code": "G-001",
  "component": "Signing HSM Adapter",
  "category": "security",
  "severity": "critical",
  "description": "Security document SP-SEC-HSM-09 could not be extracted (403 Forbidden during mock sync — caller lacks required principal; failed closed.)."
}
```
![Gap Analysis showing live severity bar chart and persisted gap records](assets/09-gaps.png)

### 6.5 Quality Dashboard (`/quality` · **Live DB**)
```json
// Live CLI sample: GET /api/v1/quality/evaluations?product_code=PAY-CORE -> .[0]
{ "profile_name": "default", "weighted_score": 85.1, "gates_passed": false, "critical_defects": 2 }
```
All 8 axis labels on the RadarChart render unclipped. Even at **`83.8 / 100`** (fresh capture; sample baseline above: `85.1`), authoritative publishing stays deterministically **`BLOCKED`** while critical defects remain.

![Quality Dashboard showing live 83.8 score, unclipped 8-dimension radar chart, and BLOCKED gate status](assets/10-quality-dashboard.png)

### 6.6 Document Studio (`/studio/98659661-f6b3-4657-989f-386dec868987` · **Live DB**)
Automatically resolves `/studio/latest` to the active product's newest dossier (`PAY-CORE Technical Architecture Dossier v98`), displays wrapped 22-section titles, live Mermaid diagrams (`Diagrams (4)`), targeted section regeneration, and HTML/PDF/DOCX/MD exports.

![Document Studio displaying live 22-section dossier with wrapped TOC titles and export buttons](assets/11-document-studio.png)

### 6.7 Governed Confluence Publisher (`/publisher` · **Live DB**)
```json
// Live CLI sample (clean passing product): GET /api/v1/publications -> .[0]
{
  "target_space_key": "FINOPS",
  "target_tier": "authoritative_space",
  "target_page_title": "LEDGER-X Baseline",
  "status": "published",
  "gates_passed": true,
  "critical_defects": 0
}
```
![Confluence Publisher showing live publication requests and quality-gate enforcement](assets/12-publisher.png)

### 6.8 Live Catalog & Connector Screens (`/products`, `/repositories`, `/connectors` · **Live DB**)
![Product Portfolio showing 63 enrolled products including CORE-LEDGER multi-era estate](assets/17-products-portfolio.png)
![Repository Explorer showing 13 PAY-CORE ACL-tagged documents and extraction states](assets/18-repositories.png)
![Connector Management showing 14 live connectors with Sample badges and vault:///env:// secret references](assets/19-connectors.png)

---

## 7. 16:00 — Tamper-Evident Audit Trail

### Real Captured CLI Output
```json
// GET /api/v1/audit/verify -> HTTP 200 (baseline sample)
{ "valid": true, "checked": 370, "broken_at": null }
```

### UI Screen Capture — Audit & Execution History (`/audit` · **Live DB**)
Unclipped 4-column table plus the live **Verify SHA-256 Chain** button showing the green integrity banner (`1000` sequential PostgreSQL rows verified in the fresh capture).

![Audit and Execution History showing live logs and green SHA-256 hash chain VALID banner across 1000 rows](assets/13-audit-history.png)

---

## 8. Reusing APILA Agents Outside APILA (Standalone SDK)

```python
from apila_agent_sdk import get_default_registry

registry = get_default_registry()
handler = registry.get("conflict_detector_agent")
# Run pure tier_1_core agents in-memory with zero FastAPI, ORM, or LangChain dependencies
```

*(See [Architecture.md](Architecture.md), [Setup.md](Setup.md), and [user-guide.md](user-guide.md) for C4 diagrams, environment setup, and operational runbooks.)*
