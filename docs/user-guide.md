# APILA — A-to-Z User Guide

**Platform:** **APILA** (*Autonomous Product Intelligence & Living Architecture*, pronounced `ah-PEE-lah`)  
**Audience:** Product Owners, Principal & Solution Architects, Engineering Leads, Compliance/Audit Reviewers, and Platform Administrators  

> **Welcome to APILA!** This A-to-Z guide walks you through everything APILA does, how to navigate its dark-mode **Enterprise Command Centre** (all 19 page routes, incl. Sources & Eras), every end-to-end workflow from launching research to governed Confluence publishing, how to interpret evidence, conflicts, gaps, and quality gates, plus a complete role guide, API `curl` cookbook, glossary, and FAQ.

---

## Table of Contents

- [A — About APILA & Key Concepts](#a--about-apila--key-concepts)
- [B — Before You Begin (Badges, Statuses & Trust)](#b--before-you-begin-badges-statuses--trust)
- [C — Command Centre Navigation & 3-Zone Shell](#c--command-centre-navigation--3-zone-shell)
- [D — Complete Guide to All 19 Page Routes](#d--complete-guide-to-all-19-page-routes)
- [E — End-to-End Workflows (Step-by-Step)](#e--end-to-end-workflows-step-by-step)
- [F — Role-by-Role Quick Guide](#f--role-by-role-quick-guide)
- [G — REST API Quick-Start Cookbook (`curl`)](#g--rest-api-quick-start-cookbook-curl)
- [H — FAQ, Limitations & Troubleshooting](#h--faq-limitations--troubleshooting)
- [I — A-to-Z Glossary](#i--a-to-z-glossary)

---

## A — About APILA & Key Concepts

APILA transforms scattered enterprise product knowledge across **Confluence**, **Jira**, **SharePoint**, and **approved API specs/uploads** into continuously maintained, evidence-backed, technically defensible **product dossiers**.

### Five Pillars Every User Should Know
1. **No Chat-Box Guesswork:** APILA is an structured intelligence command centre, not a generic chatbot. Every material claim must link to a persisted source record — or carry an explicit **`[Inference]`** tag.
2. **History Never Gets Erased (`APILA Trace`):** If a Confluence page evolves `V1 → V2 → V3 → V4` and a newer Jira ticket (`PAY-482`) changes behaviour in production, APILA keeps **all** versions and explicitly explains authority. *Newer does not automatically mean approved.*
3. **Disagreements Are Preserved (`APILA Plumbline`):** When Confluence V4 says *48h retention* and Jira `PAY-482` says *72h*, APILA records both sides as a **Conflict** instead of silently picking one.
4. **Independent Verification:** Separate Reviewer and Fact Checker agents challenge findings using isolated searches so mistakes aren't rubber-stamped.
5. **Governed Publishing:** APILA researches, drafts, and publishes to isolated **draft spaces** autonomously — but promoting to an **authoritative enterprise Confluence space** always requires **passing quality gates AND human approval**.

---

## B — Before You Begin (Badges, Statuses & Trust)

### Source Mode Badge (Top Bar)
- **`LIVE API · MOCK SOURCES`** *(Amber/Teal pill)* — Connected live to the FastAPI + PostgreSQL backend while reading quarantined mock enterprise fixtures (e.g., pilot product **`PAY-CORE` — Payment Settlement Core**). APILA never pretends mock data came from a live enterprise system.
- **`DEMO MODE · OFFLINE`** *(Amber pill)* — Shown only if the backend API is unreachable and the UI falls back to static fixtures.
- **`LIVE`** — Connected to real authenticated Confluence, Jira, or SharePoint repositories.

### Evidence Status Labels
| Badge | Meaning |
| :--- | :--- |
| **Verified** | Confirmed directly against persisted source excerpts by the independent Fact Checker. |
| **Partially verified** | Source located; awaiting final verification pass. |
| **Inference** | Logical deduction not explicitly stated in an approved spec — **always labelled `[Inference]`**. |
| **Historical** | Accurate for a superseded past version (e.g., RabbitMQ in V2/V3), **not** current architecture. |
| **Conflicting** | Contradicted by another active or draft source; preserved for human decision. |
| **Unsupported** | Required source missing or access-denied (e.g., `SP-SEC-HSM-09` returned `403`). Blocks critical gates. |
| **Needs validation** | Flagged for owner or architect sign-off. |

### Authority Classifications
- **Current Approved** — Architecture Board–approved source of truth (e.g., `PAYARCH-4120 v4`, `OAS-PAY-2.4`).
- **Undocumented Impl** — Deployed Jira change (`PAY-482`) lacking an approved ADR or spec update.
- **Proposed Change** — Draft or Epic proposal (`PAY-519`) not yet ratified.
- **Historical** — Archived or superseded revision (`V1`, `V2`, `V3`).
- **Contradiction** — Draft or spec directly contradicting approved truth (`SP-INT-2026-02`).
- **Unresolved** — Access blocked or approval status unknown (`SP-SEC-HSM-09`).

### Three Operating Modes
| Mode | Behaviour |
| :--- | :--- |
| **Assisted** | Human initiates and approves every major stage. |
| **Autonomous Research** | Agents discover, trace, research, challenge, and draft without human intervention. |
| **Governed Autonomous Publishing** | Auto-publishes drafts to isolated sandbox spaces (with warning banners); authoritative publishing **still requires approval**. |

---

## C — Command Centre Navigation & 3-Zone Shell

```text
Left Sidebar (Collapsible)  |  Central Canvas              |  Contextual Intelligence Drawer
• Overview / Portfolio      |  Charts, Tables, React Flow  |  Opens automatically when you
• Research / Live Runs / DAG|  Version Diff, Document      |  click ANY finding [F-001],
• Trace & Plumbline screens |  Studio, Approval Queues     |  agent role, conflict, gap,
• Studio & Publisher        |                              |  document, or DAG node!
• Platform Admin            |                              |
```

- **Global Product Switcher (Top Bar):** Choose any enrolled product (`CODE — Name`, e.g. `PAY-CORE — Payment Settlement Core`, `CORE-LEDGER — Core Banking Ledger`) once — every live screen, badge, and empty state scopes automatically to that product.
- **Workspace vs. Admin Sidebar Toggle:** Starts in calm **Workspace** mode (**8 focused items**: `Overview`, `Products`, `Research`, `Conflicts`, `Gaps`, `Evidence`, `Document Studio`, `Publish`) with live product-scoped numeric badges; click **Admin** (or `+ Admin Tools (5)`) to reveal `Agents`, `Models`, `Connectors`, `Audit Log`, and `Settings`.
- **Dual Dark + Light Theme & Real Account Menu:** Toggle themes anytime with the Sun/Moon button in the top bar (also available inside the mobile drawer). Click your avatar badge to inspect your live `/me` identity, email, RBAC role, tenant, check API health, open Settings, or refresh your session token.
- **Quick Setup Wizard:** Click **Quick Setup Wizard** in the sidebar footer (or press `⌘K` → *Quick Setup Wizard*) to pick a product, choose exact sources (including **GitHub**), and launch your first run asynchronously with instant redirect to the live tracker.
- **Command Palette (`⌘K` or `Ctrl+K`):** Press from anywhere to jump instantly to any of the 19 routes (including `Sources & Eras`, `Repositories`, `Version Compare`, and `Quality`), switch active product, or search **live findings** in the active product. Press `ESC` to close.
- **Unified `SubTabs`:** Related views stay 1 click apart without crowding the sidebar — **Evidence | Repositories | Version Compare | Quality** share a `SubTabs` bar, and **Agents & Telemetry | Stage Graph** share a `SubTabs` bar inside every run.
- **Full Mobile Parity (`390×844`):** Tap the hamburger menu on mobile to open a focus-trapped drawer containing the Product Switcher, `Workspace / Admin` toggle, navigation links with live badges, `Quick Setup`, and the Dark/Light theme toggle.
- **Contextual Details Drawer:** Keeps your place on the main screen while showing exact source quotes, calibration rationale, agent tool allowlists, token/cost stats, and dossier section links.

---

## D — Complete Guide to All 19 Page Routes

> **Live vs. Preview Transparency:** **`19` of `19` page routes** read and write live API / PostgreSQL / MCP state via the same-origin `/apila-api/*` proxy (`0` cold-load `401`s via `globalThis` token deduplication). Badges use concise counts (e.g., `5 revisions · 0 links`, `1 conflict`) when live, or **`Preview`** / **`Sample`** when running offline/mock fixtures.

| # | Screen | Route | What It Is For & Key Actions |
| :-: | :--- | :--- | :--- |
| **1** | **Overview** | `/` | Clean **4-Step How It Works** bar (`Connect Sources` → `Run Research` → `Resolve Issues` → `Edit & Publish`), live product-scoped KPIs (singular/plural grammar), **7-Day Discovery/Conflict/Gap Trend**, **Mon→Fri Continuous Intelligence Loop**, Recent Runs table, and live Connector Health cards. |
| **2** | **Product Portfolio** | `/products` | Card view of every enrolled product (`PAY-CORE`, `CORE-LEDGER` 25-yr legacy, `IAM-EDGE`, `LEDGER-X`, `NOTIFY-HUB`) with live source counts (`Confluence`, `Jira`, `SharePoint`, `GitHub`), era & shared-doc badges, **`+ New Product`** presets (*Simple*, *Enterprise*, *Legacy 30-Year Estate*), and quick jumps to **Sources & Eras**, **Dossier**, or **Run**. |
| **3** | **Sources & Era Configurator** | `/products/[productCode]/sources` | Dedicated 1-to-many legacy workspace: **Living Era Timeline** (`1998-2007 Mainframe` → `2008-2016 SOA / ESB` → `2022-Present Cloud`), **Bulk Paste Composer** (bind 1–200 spaces/projects/libraries/repos in one click), collapsed **Advanced Legacy Filters** (`since_date`, `until_date`, `max_revisions`, glob include/exclude, `priority_weight`), **Sync Active Truth Only / Sync All + Resume Cursors / Preview Sync Plan**, and **Shared Cross-Product Documents**. |
| **4** | **Research Launcher** | `/workspace` | Uses the top-bar active product (no duplicate dropdown): toggle sources (**`Confluence`, `Jira`, `SharePoint`, `GitHub`, `OpenAPI`, `Upload`** — enforced server-side), link straight to `/products/{code}/sources`, launch **non-blocking** directly into the live run tracker, or expand **Advanced Settings** for depth, budget, mode, workflow preset, and `provider::model` override. |
| **5** | **Research Run (Telemetry)** | `/runs/[runId]` | Unified with **Stage Graph** via `SubTabs`. Plain-English **5-step progress stepper**, `<ConfirmDialog />` on Cancel, auth-safe `2.5s` live polling table across all 19 hybrid roles, and direct **Open Dossier** link to the active product's dossier. |
| **6** | **Workflow Graph** | `/runs/[runId]/workflow` | Unified with **Agents & Telemetry** via `SubTabs`. Live **React Flow DAG** showing sequential stages, parallel tracks, persisted checkpoint count, dashed rework loops, minimap, and zoom/fit controls. |
| **7** | **Repositories** | `/repositories` | Unified Review `SubTabs` view. Product-scoped (`GET /documents?product_code=`, incl. shared docs) ACL-aware table across Confluence, Jira, SharePoint, GitHub, and OpenAPI specs. |
| **8** | **Evidence** | `/evidence` | Unified Review `SubTabs` view. Hybrid search bar + status chips (`Verified`, `Conflicting`, `Unsupported`, `Historical`, `Inferred`). Click any claim to inspect exact source excerpts, stance, confidence basis, and linked dossier sections. |
| **9** | **Version Compare** | `/versions` | Unified Review `SubTabs` view. Product-scoped revision timeline (handles slash-containing GitHub IDs & `OpenAPI` badges cleanly) + side-by-side **Baseline (Left)** vs. **Compared (Right)** cards, **Authority Assessment**, **Unified Content Diff**, and **Lineage Graph Edges**. |
| **10** | **Conflicts** | `/conflicts` | Queue of contradictions with **Claim A** vs. **Claim B** side-by-side, URL-synced filters, `<LoadingSkeleton />`, `<EmptyState />`, and `<ErrorState />`. Decisions (**Acknowledge**, **Resolve**, **Escalate**) are audited in PostgreSQL. |
| **11** | **Gaps** | `/gaps` | Recharts severity distribution chart + filterable gap cards showing missing evidence, impact, and proposals clearly split into *Evidence-Backed Conclusion* vs. *Recommendation*. |
| **12** | **Quality** | `/quality` | Unified Review `SubTabs` view. Live 8-dimension **Recharts RadarChart** vs. target thresholds, weighted breakdown bars, aggregate score, and **Mandatory Quality Gates** checklist explaining why a high score can still show **`BLOCKED`**. |
| **13** | **Document Studio** | `/studio/[dossierId]` | Strictly product-scoped (supports `/studio/latest`, shows actionable empty state if no dossier exists for the active product). Sticky **22-section TOC** + **Diagrams (4)** (Mermaid SVGs with Dark/Light contrast), **Regenerate Section**, and binary **HTML / PDF / DOCX / MD** exports routed through `get_artifact_store()`. |
| **14** | **Publish** | `/publisher` | Approval desk separating **Draft Space** (auto-eligible with warnings) from **Authoritative Space** (locked if gates fail; diff preview + **Approve & Publish** / **Reject w/ Feedback** for approvers, backed by real Confluence Cloud REST v2 when live). |
| **15** | **Agents & MCP Playground** | `/agents` | Catalogue of all 19 roles (execution kind, model profile, timeout/retries, allowed tools, A2A card inspection, standalone invoke) **plus** the live **`MCP Tool Playground (5)`** tab to run JSON-RPC 2.0 tools directly. |
| **16** | **Models** | `/models` | Pinned **Active Global Default Model** banner + all **8 configurable LLM providers** (Ollama discovery-first with clickable `$0.00` tags, OpenRouter, Azure AI Foundry, Azure OpenAI, GitHub Copilot SDK, Anthropic, OpenAI-compatible, Deterministic) + live **4-Level Policy Simulator**. |
| **17** | **Connectors** | `/connectors` | Live Confluence, Jira, SharePoint, GitHub / GHE, and Upload adapters with health status, **`Sample`** badge for mock adapters, allowlisted scopes, masked `vault://...` secret references, **Test Connection**, and **Sync Now**. |
| **18** | **Audit Log** | `/audit` | Unclipped 4-column immutable, secret-redacted timeline with URL-synced severity filters (`aria-pressed`), `<LoadingSkeleton />`, `<EmptyState />`, `<ErrorState />`, and **Verify SHA-256 Chain** (`GET /api/v1/audit/verify`). |
| **19** | **Settings** | `/settings` | Interactive **8-dimension weight editor** (`Total: 100%` validator), DB-backed governance & retention settings, escalation policy, fail-closed ACL / prompt-injection toggles, and `<ConfirmDialog />` on **Reset**. |

---

## E — End-to-End Workflows (Step-by-Step)

### Workflow A — Launch, Pause, Resume, or Cancel a Research Run
1. Open **Research Workspace** (`/workspace`).
2. Select a product (e.g., `PAY-CORE — Payment Settlement Core`).
3. Toggle which repositories to include (`Confluence`, `Jira`, `SharePoint`, `OpenAPI`, `Upload`).
4. Set **Historical Depth** (default `5 years`) and **Run Cost Budget Cap** (default `$6.00`).
5. Pick an **Operating Mode** (recommended: `Governed Autonomous Publishing`).
6. Enter specific **Research Objectives** (optional — APILA plans autonomously either way).
7. Click **Start**. Monitor progress via the top-bar status pill, **Live Agent Runs**, or **Workflow Canvas**.
8. Need to stop temporarily? Click **Pause** — APILA finishes the current atomic step, saves a checkpoint, and parks cleanly. Raise the budget if needed and click **Resume** — completed tracks never restart. Click **Cancel** to abort cooperatively.

### Workflow B — Inspect Live Agents & the Workflow DAG
1. Open **Live Agent Runs** (`/runs/run-2026-041`).
2. Use filter buttons (`llm`, `hybrid`, `deterministic`, `service`) to see which roles cost tokens vs. run as free deterministic Python workers.
3. Click any row (e.g., `fact_checker_agent` or `jira_intelligence_agent`) to inspect its allowed tools, retries, token usage, and downstream handoffs.
4. Click **Workflow DAG** (`/runs/run-2026-041/workflow`) to pan/zoom the graph and click **Fact Check & Score** to inspect its stage summary.

### Workflow C — Trace Any Claim Back to Its Original Source
1. From **Document Studio** (`/studio/dos-pay-core-v4`), read Section `01` and click **`[F-001] Clearing Gateway`**.
2. The right drawer displays the calibration basis, which agents created & verified the claim, and every attached source excerpt (`PAYARCH-4120 v4 §4.2` + `OAS-PAY-2.4`).
3. Click the section tags (`§06`, `§09`, `§11`) to cross-check everywhere the finding appears.
4. For broader searching, use **Evidence Explorer** (`/evidence`) and filter by `conflicting`, `unsupported`, or `inferred`.

### Workflow D — Compare Historical Versions & Spot Drift
1. Open **Version Compare** (`/versions`).
2. Click nodes along the `V1 → V2 → V3 → V4 → PAY-482` timeline (or use the Left/Right dropdowns).
3. Compare **Baseline (`V3`)** vs. **Compared (`V4`)** or **`V4`** vs. **`PAY-482`**: read the **Authority Assessment** box carefully — even though `PAY-482` is newer (`2026-12-21`), it does *not* automatically override Approved `V4` (`2025-11-14`) without a signed ADR.

### Workflow E — Resolve or Escalate Contradictions
1. Open **Conflicts** (`/conflicts`). Critical items (`C-001`, `C-002`) appear first.
2. Read **Claim A** (e.g., Approved V4/OpenAPI 2.4) beside **Claim B** (e.g., Draft SharePoint V2 or Jira `PAY-482`).
3. Take action *(requires `ARCHITECT_REVIEWER` in live API)*:
   - **Acknowledge** — Confirms review is underway.
   - **Mark Resolved** — Records ratification (e.g., Architecture Board ADR signed).
   - **Escalate** — Routes to Principal Architect & Product Owner.

### Workflow F — Review Gaps & Bridge Proposals
1. Open **Gap Analysis** (`/gaps`) and filter by severity (`critical`, `high`, `medium`, `low`).
2. Check **Missing Evidence** and **Business / Technical Impact**.
3. Notice whether the **Bridge Gap** box is labelled **Conclusion** *(evidence-backed)* or **Recommendation** *(proposed next action — requires human confirmation)*.
4. Click **Accept Proposal** to track remediation.

### Workflow G — Understand Why a High Quality Score Can Still Be `BLOCKED`
1. Open **Quality Dashboard** (`/quality`).
2. Even if the **Weighted Aggregate Score** is high (e.g., `85.1 / 100` or `87.2 / 100`), look at **Mandatory Quality Gates**.
3. Any failed **Critical** gate — such as `No unsupported critical claims` (`F-004` HSM `403`) or `Citations resolve for intended audience` (`SP-SEC-HSM-09` restricted) — automatically sets **`BLOCKED`**. This prevents polished writing from concealing real security or accuracy gaps.

### Workflow H — Work in Document Studio, Regenerate a Section & Export
1. Open **Document Studio** (`/studio/dos-pay-core-v4`).
2. Browse all **22 sections** in the left TOC (green = verified, amber = warning, red = needs review).
3. To refresh just one section without re-running the entire dossier, click **Regenerate Section**.
4. Switch to **Diagrams (3)** to view interactive dark-mode Mermaid SVGs, inspect raw Mermaid source, or copy it to clipboard.
5. Export deliverables using the top-right buttons (**HTML**, **PDF**, **DOCX**, **MD**). Every generated artifact includes a SHA-256 **evidence manifest**, run ID, source mode, and gate posture.

### Workflow I — Publish Under Governance (Draft vs. Authoritative)
1. Open **Confluence Publisher** (`/publisher`).
2. **Draft Space (`APILA-DRAFTS`):** Publishes automatically even with warnings so teams can collaborate with prominent gate-warning banners.
3. **Authoritative Space (`PAYARCH`, `FINOPS`):**
   - If critical gates failed → shows **Locked by Quality Gate** (even approvers cannot override; API returns `409`).
   - If all critical gates passed → queued as **pending approval**. A `PUBLICATION_APPROVER` reviews the **Existing Confluence Page** vs. **Proposed Update** diff and clicks **Approve & Publish** or **Reject w/ Feedback**.

### Workflow J — Continuous Product Intelligence (Mon → Fri Loop)
1. Review the **Continuous Intelligence Loop** card on the Executive Dashboard (`/`).
2. On trivial edits (typos, spelling, whitespace), APILA logs **No Action** — zero wasted token cost.
3. On material drift (API deprecation, Kafka/DLQ retention, security, SLA changes), APILA maps affected components from the relational graph, spawns a targeted delta run (`run-delta-*`), re-verifies impacted findings, and queues an updated dossier for owner review.

### Workflow K — Administer Agents, Connectors, Audit & Weights
- **Agents (`/agents`):** Inspect each role's allowed tools and toggle enablement.
- **Connectors (`/connectors`):** Review allowlisted scopes, verify masked `vault://` secret refs, run **Test Connection**, or trigger **Sync Now**.
- **Audit (`/audit`):** Filter `critical` / `warning` / `info` to verify who approved publishes, when ACL `403`s occurred, and which runs failed gates.
- **Settings (`/settings`):** Adjust the 8 quality weights (the **Save Profile** button stays locked unless the total equals exactly **`100%`**).

---

## F — Role-by-Role Quick Guide

| If You Are A... | Start Here | Key Permissions |
| :--- | :--- | :--- |
| **Viewer / Engineer / Auditor** | `/`, `/studio/...`, `/evidence`, `/audit` | Read dashboards, ACL-permitted docs, dossiers, exports, and audit history |
| **Product Owner / Researcher** | `/workspace`, `/runs/...`, `/gaps`, `/publisher` | Create products, sync connectors, run/pause/resume/cancel runs, generate/regen dossiers, request publishes |
| **Principal / Solution Architect** | `/versions`, `/conflicts`, `/gaps`, `/quality` | Acknowledge/resolve/escalate conflicts and accept/close gaps |
| **Publication Approver** | `/publisher`, `/quality` | Approve or reject **gate-passed** authoritative Confluence publications |
| **Connector Admin** | `/connectors`, `/repositories` | Register connectors (`vault://` URIs only), test connections, bind product scopes |
| **Platform Admin** | `/agents`, `/settings`, `/audit` | Manage 19 agent definitions, quality weights, retention policies, and full audit review |

---

## G — REST API Quick-Start Cookbook (`curl`)

Assuming the API is running at `http://localhost:8000` (local dev mode):

```bash
# 1. Obtain a dev JWT (disabled in production / OIDC mode!)
TOKEN=$(curl -s -X POST http://localhost:8000/api/v1/auth/dev-token \
  -H "Content-Type: application/json" \
  -d '{"email":"you@example-corp.local","display_name":"Demo User"}' | jq -r .access_token)

# 2. Check health & readiness
curl -s http://localhost:8000/health | jq
curl -s http://localhost:8000/ready | jq

# 3. Sync Confluence, Jira & SharePoint mock connectors
curl -s http://localhost:8000/api/v1/connectors -H "Authorization: Bearer $TOKEN" | jq '.[].id'
# Replace <CONN_ID>:
curl -s -X POST "http://localhost:8000/api/v1/connectors/<CONN_ID>/sync?run_now=true" \
  -H "Authorization: Bearer $TOKEN" | jq

# 4. Build APILA Trace index, lineage & knowledge graph for PAY-CORE
curl -s -X POST "http://localhost:8000/api/v1/trace/index?product_code=PAY-CORE" \
  -H "Authorization: Bearer $TOKEN" | jq

# 5. Hybrid ACL+version-aware evidence search
curl -s "http://localhost:8000/api/v1/evidence/search?q=Kafka+idempotency&product_code=PAY-CORE&include_historical=false" \
  -H "Authorization: Bearer $TOKEN" | jq '.items[0] | {external_id, version_label, authority_class, score}'

# 6. Create & execute a full 19-role autonomous run
RUN=$(curl -s -X POST http://localhost:8000/api/v1/runs \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"product_code":"PAY-CORE","operating_mode":"governed_autonomous_publishing"}' | jq -r .run_code)
curl -s -X POST "http://localhost:8000/api/v1/runs/$RUN/execute" -H "Authorization: Bearer $TOKEN" | jq

# 7. Inspect quality evaluation & mandatory gates
curl -s "http://localhost:8000/api/v1/quality/evaluations?run_code=$RUN" -H "Authorization: Bearer $TOKEN" | jq '.[0] | {weighted_score, gates_passed, critical_defects}'

# 8. Generate 22-section dossier & download real PDF/DOCX
DOS=$(curl -s -X POST "http://localhost:8000/api/v1/dossiers/generate?run_code=$RUN" -H "Authorization: Bearer $TOKEN" | jq -r .id)
PDF_URL=$(curl -s -X POST "http://localhost:8000/api/v1/dossiers/$DOS/exports?format=pdf" -H "Authorization: Bearer $TOKEN" | jq -r .download_url)
curl -s -H "Authorization: Bearer $TOKEN" "http://localhost:8000$PDF_URL" -o pay-core-dossier.pdf

# 9. Send a Continuous Intelligence drift event
curl -s -X POST http://localhost:8000/api/v1/monitoring/events \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"product_code":"PAY-CORE","event_type":"issue_changed","summary":"Changed Kafka idempotency retention timeout"}' | jq

# 10. Discover all 19 reusable agents (A2A well-known card) & export JSON Schema catalog
curl -s http://localhost:8000/.well-known/agent.json | jq '{name, protocol, count: (.agents | length)}'
curl -s http://localhost:8000/api/v1/agents/conflict_detector_agent/card -H "Authorization: Bearer $TOKEN" | jq '.contracts.output.schema_id'

# 11. Invoke a single decoupled agent standalone (fail-fast validated!)
curl -s -X POST http://localhost:8000/api/v1/agents/discovery_agent/invoke \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"product_code":"PAY-CORE","payload":{"product_code":"PAY-CORE"}}' | jq '{status, schema_id, output}'

# 12. Call APILA Trace tools over MCP JSON-RPC 2.0
curl -s -X POST http://localhost:8000/api/v1/mcp \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"trace.list_sources","arguments":{"product_code":"PAY-CORE"}}}' | jq '.result.structuredContent'

# 13. Run lightweight declarative YAML drift_check workflow with idempotency cache
DRIFT=$(curl -s -X POST http://localhost:8000/api/v1/runs \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"product_code":"PAY-CORE","operating_mode":"autonomous_research"}' | jq -r .run_code)
curl -s -X POST "http://localhost:8000/api/v1/runs/$DRIFT/execute?workflow_id=drift_check&use_idempotency_cache=true" \
  -H "Authorization: Bearer $TOKEN" | jq '{workflow_id, status, cache_hits, cost_usd_actual}'

# 14. Launch Hybrid Tier-2 Deep Investigation workflow (auto-falls back to NativeIterativeEngine if optional deepagents isn't installed)
DEEP=$(curl -s -X POST http://localhost:8000/api/v1/runs \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"product_code":"PAY-CORE","operating_mode":"governed_autonomous_publishing"}' | jq -r .run_code)
curl -s -X POST "http://localhost:8000/api/v1/runs/$DEEP/execute?workflow_id=deep_research&investigation_mode=deep&deep_mode=true" \
  -H "Authorization: Bearer $TOKEN" | jq '{workflow_id, investigation_mode, escalation_reason, status}'

# 15. Inspect multi-provider LLM registry (Ollama, OpenRouter, Azure AI Foundry, Copilot SDK, etc.) & preview 4-level routing
curl -s http://localhost:8000/api/v1/models/providers -H "Authorization: Bearer $TOKEN" | jq '[.[] | {id, provider_type, enabled, auth_type}]'
curl -s -X POST http://localhost:8000/api/v1/models/resolve \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"agent_id":"researcher_agent","model_profile":"reasoning_high","data_classification":"restricted"}' | jq .
```

*(UI shortcuts: open `/models` to manage & test all 8 providers, `/workspace` for one-click workflow presets and live model resolution preview, `/agents` to inspect A2A cards & test-invoke any role, or press `⌘K` anywhere for Quick Actions. Full interactive Swagger UI is at `http://localhost:8000/docs`.)*

---

## H — FAQ, Limitations & Troubleshooting

- **Why does the UI currently show `LIVE API · MOCK SOURCES` (or `DEMO FALLBACK`)?**  
  Release 1 ships with quarantined mock enterprise fixtures (`PAY-CORE`) so you can explore, test, and audit every workflow without risking real department data. All **19 of 19 page routes** read and write live PostgreSQL/MCP/registry state via the same-origin `/apila-api/*` proxy (`DEMO FALLBACK` appears only if the API is unreachable). Connect live credentials and SSO per [PILOT_ONBOARDING.md](runbooks/PILOT_ONBOARDING.md).
- **Can a malicious Jira comment trick APILA into passing quality gates?**  
  No. All retrieved repository text is wrapped in `<untrusted_source_data>` tags, scanned for injection patterns (e.g., `PAY-482:c-102`), and quality gates + authoritative publishing are computed **deterministically** outside any LLM.
- **Why can't I approve `PAY-CORE` in Confluence Publisher?**  
  Because two critical gates failed (`F-004` restricted HSM `403` and inaccessible citation). Resolve or provide redacted attested evidence so `gates_passed = true`, then a `PUBLICATION_APPROVER` can publish.
- **Can other teams reuse just 1–3 APILA agents without deploying APILA?**  
  Yes — `tier_1_core` agents (`version_intelligence_agent`, `conflict_detector_agent`, `reviewer_agent`, `fact_checker_agent`) run purely in-memory via `apila-agent-sdk-1.0.0.tar.gz`, over HTTP via `POST /api/v1/agents/{id}/invoke`, or expose shared Trace tools via MCP (`/api/v1/mcp`).
- **Does APILA guarantee 100% factual perfection?**  
  No — every `QualityEvaluation` explicitly records that automated scoring measures traceability, consistency, and policy compliance against *indexed* sources only. Senior architects remain the final authority for authoritative enterprise docs.
- **Why did a search miss a restricted SharePoint file?**  
  By design! APILA filters by `acl_principals` inside SQL *before* ranking. If you legitimately need that document, request the matching IdP group from your platform administrator.
- **What do `ENTAILED`, `CONTRADICTED`, `UNSUPPORTED`, and `NO_EVIDENCE` mean?**  
  APILA's `FactCheckerAgent` ([`entailment.py`](../apps/api/app/agent_sdk/entailment.py)) reads actual ACL-filtered source excerpts — not just citation links. `ENTAILED` = proof matches claim (`verified`). `CONTRADICTED` = excerpt disagrees on numbers/units/`%`/polarity (`conflicting`). `UNSUPPORTED` = claim adds extra routes, entities, or quantities not proven (`unsupported`). `NO_EVIDENCE` = no readable excerpt exists (`unsupported`, fail-closed). Uses your BYOM LLM when configured, with fail-safe `deterministic_nli` fallback.
- **How do we benchmark models (Ollama vs. Azure vs. OpenRouter) or verify agent correctness?**  
  Run `scripts/eval_agents.py` against the 39 labeled ground-truth cases (`apps/api/evals/fixtures/*.jsonl` spanning `PAY-CORE`, `LEDGER-X`, `IAM-CORE`) for **Precision**, **Recall**, **F1**, and **Faithfulness** — use `--mode deterministic` for zero-cost CI gates or `--mode live --provider <id> --model <name>` to compare real LLMs. Pair with `scripts/eval_golden.py --product PAY-CORE` for end-to-end DB retrieval & ACL checks.
- **What infrastructure hooks are ready for enterprise production cutover?**  
  OIDC/JWKS SSO with group→RBAC mapping (`core/security.py`), pluggable `env://` / `file://` / Vault KV v2 secrets (`core/secrets.py`), `S3ArtifactStore` (`adapters/storage.py`), tenant RLS context (`apply_tenant_rls_context()`), append-only audit immutability (`infra/db/audit_immutability.sql`), and hardened prompt-injection detection (`safety.py`).
- **How do I configure a 20–30 year legacy product with many Confluence spaces, Jira projects, SharePoint libraries, and GitHub repos?**  
  Open **Product Portfolio → `+ New Product`** (pick *Legacy 30-Year Estate*) or click **`Sources & Eras`** on any product (`/products/{code}/sources`). Paste 1 or 50+ spaces/projects/libraries/repos in one click, assign an **Era Label** (e.g., `1998-2007 Mainframe`, `2008-2016 SOA / ESB`, `2022-Present Cloud`), toggle **Authoritative** only on current truth, and optionally expand **Advanced Legacy Filters** (`since_date`, `until_date`, `max_revisions`, include/exclude globs, `priority_weight`). Shared docs (like company-wide security policies) link across products automatically via `document_product_links` with zero duplicate storage. Click **Sync Active Truth Only** for instant Day-1 value, or **Sync All + Resume Cursors** to backfill decades safely. Explore the pre-seeded **`CORE-LEDGER`** showcase to see it live!

---

## I — A-to-Z Glossary

- **A2A Agent Card:** Standard JSON capability descriptor (`/.well-known/agent.json`, `/api/v1/agents/{id}/card`) advertising an agent's SemVer, tools, reuse tier, and JSON Schemas.
- **ACL (Access Control List):** Source-system reader groups preserved per document and enforced on every search/read.
- **ADR (Architecture Decision Record):** Signed record approving an architectural change (e.g., `ADR-014`).
- **APILA:** *Autonomous Product Intelligence & Living Architecture*.
- **APILA Plumbline:** Quality engineering, conflict/gap registers, 8-dimension scoring, and mandatory blocking gates.
- **APILA Trace:** Historical version lineage, authority classification, relational entity graph, and hybrid retrieval engine.
- **Bridge Gap Proposal:** Resolution suggestion explicitly tagged as either an *evidence-backed conclusion* or a *recommendation*.
- **Checkpoint:** Atomic stage snapshot in PostgreSQL enabling cooperative pause, resume, and recovery without redoing completed work.
- **Delta Run:** Targeted research run (`run-delta-*`) spawned automatically by Continuous Product Intelligence after material drift.
- **Evidence Manifest:** SHA-256 hash list of every document version backing a generated dossier.
- **HNSW (`pgvector`):** Approximate nearest-neighbour cosine index enabling fast semantic vector search inside PostgreSQL.
- **Inference (`[Inference]`):** Explicit tag marking a reasoned deduction not directly quoted from an approved source.
- **Mandatory Quality Gate:** Non-overridable pass/fail policy check; any failed critical gate blocks authoritative publishing.
- **MCP (Model Context Protocol):** JSON-RPC 2.0 protocol exposing APILA's ACL-scoped Trace and Agent Card tools over HTTP (`/api/v1/mcp`) and stdio.
- **Reuse Tier:** Classification of cross-system portability (`tier_1_core`, `tier_2_domain`, `tier_3_host_bound`).
- **RRF (Reciprocal Rank Fusion):** Algorithm combining PostgreSQL full-text rank and `pgvector` cosine rank before authority weighting.
- **SSE (Server-Sent Events):** Unidirectional live telemetry stream powering real-time run updates.
- **ToolBroker:** Unbypassable proxy enforcing per-agent tool allowlists, call/cost budgets, timeouts, and untrusted-output framing.
- **Untrusted Source Data:** All text ingested from external repos — treated strictly as data, never executable agent instructions.
