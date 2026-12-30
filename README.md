# APILA

**Autonomous Product Intelligence & Living Architecture**  
*Pronunciation: `ah-PEE-lah`*

> From fragmented enterprise repositories to verified, traceable, living product truth.

---

## What APILA Is All About

**APILA** is an **Autonomous Product Intelligence & Living Architecture Platform** for enterprise departments. It is **not** a generic multi-agent chatbot or a one-off RAG document generator.

Given any product or capability owned by a department, APILA autonomously:

1. **Discovers** relevant documentation, tickets, specifications, and attachments across **Confluence**, **Jira**, **SharePoint**, and approved APIs/files.
2. **Reconstructs historical lineage** — distinguishing current approved truth from drafts, duplicates, superseded versions, and unapproved changes *(never assuming the newest record is automatically authoritative)*.
3. **Builds a shared evidence graph** linking products, components, APIs, requirements, Jira changes, findings, conflicts, and gaps with source-level provenance.
4. **Investigates with a specialized 19-role agent workforce** implemented as a pragmatic hybrid of deterministic workers, LLM agents, and shared services.
5. **Detects conflicts and documentation gaps** — preserving uncertainty and reporting contradictions instead of silently overwriting them.
6. **Independently verifies its own work** through separate Reviewer, Fact Checker, Rater, and Auditor roles backed by mandatory quality gates.
7. **Generates publication-grade technical dossiers** (HTML, PDF, DOCX, Markdown, Mermaid/PlantUML) across a structured 22-section architecture template.
8. **Publishes under explicit governance** — autonomous drafting and analysis inside defined permissions, with human approval required before publishing authoritative enterprise documentation to Confluence.
9. **Stays continuously up to date** — detecting downstream drift when Jira tickets, Confluence pages, or SharePoint specs change, running targeted research, and proposing updates to product owners.

---

## Before & After

| Before | After (with APILA) |
| :--- | :--- |
| Knowledge fragmented across Confluence, Jira, and SharePoint | One continuously researched, version-aware product intelligence system |
| Multiple conflicting document versions coexist | Historical architecture and decision lineage with clear authority status |
| Product understanding lives with a few individuals | Evidence-backed findings with claim-to-source traceability |
| Research is manual, slow, and inconsistent | Automated conflict, gap, and drift detection with repeatable dossiers |
| Documentation goes stale immediately after release | Controlled publishing and continuous documentation assurance |

---

## Architecture at a Glance

Start with a **modular monolith plus asynchronous agent workers** — avoiding premature microservices, Kubernetes, or 19 separate LLM deployments.

| Layer | Responsibility |
| :--- | :--- |
| **Experience** | Enterprise Command Centre (Next.js, React, TypeScript, Tailwind, shadcn/ui, React Flow, Recharts) |
| **Orchestration** | Workflow planning, checkpoints, retries, cancellation, and agent contracts (FastAPI + LangGraph + Redis workers) |
| **Intelligence** | 19 specialized research, extraction, analysis, review, verification, and writing roles |
| **Knowledge** | Shared evidence registry, version lineage, semantic search, and relational graph (PostgreSQL + pgvector + S3-compatible object storage) |
| **Integration** | Permission-aware official API connectors for Confluence REST v2, Jira REST v3, and Microsoft Graph (SharePoint) |
| **Publishing** | Dossier assembly, Mermaid/PlantUML diagrams, Playwright PDF / `python-docx` exports, and governed Confluence publishing |

> **Proposed internal engine names** *(optional module convention)*:  
> - **APILA Trace** — Historical version intelligence, evidence graph, and provenance layer (Blueprint Sections 4–5).  
> - **APILA Plumbline** — Quality gates, independent verification, and failure-resilience checks (Blueprint Sections 9 & 13).

---

## Core Non-Negotiables

- **Evidence over assumptions:** No material architectural statement in a final dossier without traceable source evidence or an explicitly marked inference.
- **No silent conflict resolution:** Contradictions between approved specs, drafts, and Jira tickets are preserved, classified, and escalated.
- **Independent verification:** Reviewers and Fact Checkers perform separate retrieval and verification rather than echoing researchers' conclusions.
- **Calibrated quality:** Multi-dimensional quality scoring with mandatory gates; a high aggregate score never hides a critical error.
- **Security by design:** RBAC, repository permission preservation, prompt-injection isolation (retrieved docs are untrusted data), and human approval boundaries for authoritative publishing.

---

## Development Roadmap (10 Phases)

1. **Architecture & Foundation *(Complete)*** — System design, data model, ADRs, API specs, agent contracts, UI spec, and security review
2. **UI Foundation *(Complete)*** — Complete dark-mode Enterprise Command Centre ([`apps/web`](apps/web)) across **18 page routes** (`21` Next.js build entries, including `/models` and `/agents` MCP Playground)
3. **Core Platform *(Complete)*** — Docker (`pgvector/pgvector:pg16`, Redis 7), FastAPI modular monolith ([`apps/api`](apps/api)), Alembic migrations, RBAC/dev-JWT + secret redaction, 19-agent & quality YAML bootstrap, runs/checkpoints/SSE bus, OpenAPI export, and `8/8` passing pytest checks
4. **Connectors *(Complete)*** — `BaseConnector` protocol, official Confluence REST v2, Jira REST v3, and MS Graph SharePoint adapters, `seed/enterprise_demo/` mock fixtures, idempotent DB sync service, ACL-filtered `/documents` API, and `12/12` passing pytest checks
5. **Knowledge Engine *(Complete)*** — **`APILA Trace`**: Alembic `0002_trace_graph` (`HNSW` + `GIN tsvector`), section-aware chunking & deterministic 1536-dim embeddings, version lineage & authority classifier, relational entity graph, ACL+version-aware hybrid RRF retrieval, and `13/13` passing pytest checks
6. **Agent Workforce *(Complete)*** — Migration `0003_agent_workforce`, strict Pydantic envelopes, `<untrusted_source_data>` prompt-injection isolation, `ToolAllowlistGuard`, all 19 hybrid role runners, checkpointed orchestrator with pause/resume/budget/single-branch retry, `/findings` API, and `16/16` passing pytest checks
7. **Quality Engine *(Complete)*** — **`APILA Plumbline`**: Migration `0004_plumbline_quality`, persistent conflicts/gaps/typed Bridge Gap proposals, calibrated 8-dimension scoring, 8 non-overridable mandatory quality gates, RBAC decision APIs, failure simulations, and `18/18` passing pytest checks
8. **Document Studio *(Complete)*** — Migration `0005_document_studio`, DB-backed 22-section dossier generator with SHA-256 evidence manifests, 4 validated Mermaid diagrams, targeted single-section regeneration, real **Markdown / HTML / DOCX (`python-docx`) / PDF (`reportlab`) / diagram-bundle** exports, and `19/19` passing pytest checks
9. **Publisher & Continuous Intelligence *(Complete)*** — Migration `0006_publisher_monitoring`, deterministic Confluence publisher (`draft_space` auto vs. `authoritative_space` hard gate lock + `PUBLICATION_APPROVER` RBAC), diff preview, drift monitor spawning delta runs, and `21/21` passing pytest checks
10. **Production Readiness *(Complete)*** — Security headers & `X-Request-ID` correlation, `/ready` probe, production `dev-token` lock, path-traversal guard, secret scan clean, operational & pilot onboarding runbooks, Section 12.17 E2E acceptance test, and `25/25` baseline checks
11. **Ecosystem Decoupling — Steps A–D *(Complete)*** — Pure zero-DB/HTTP [`app/agent_sdk`](apps/api/app/agent_sdk) (standalone [`apila-agent-sdk-1.0.0.tar.gz`](packages/apila-agent-sdk/README.md)), generic SemVer `TaskEnvelope[TIn]`/`ResponseEnvelope[TOut]`, 36 exported JSON Schemas, 19 A2A Agent Cards (`GET /.well-known/agent.json`), centralized `ToolBroker`, standalone `POST /api/v1/agents/{id}/invoke`, MCP JSON-RPC 2.0 server (`POST /api/v1/mcp` + stdio), declarative YAML workflows (`full_dossier`, `drift_check`) with real idempotency caching, fixed cross-product query isolation, plus [`ci.yml`](.github/workflows/ci.yml) (`pytest-cov` `fail_under=88`) and Playwright E2E spec ([`apila.spec.ts`](apps/web/e2e/apila.spec.ts)) staged for connected CI
12. **Multi-Provider LLM Registry *(Complete)*** — Declarative [`config/models.yaml`](config/models.yaml) + `/api/v1/models/*` API supporting **local Ollama (keyless, discovery-first `$0.00` costing for unlisted local tags)**, **OpenRouter**, **Azure AI Foundry**, **Azure OpenAI**, **GitHub/Microsoft Copilot SDK**, **LiteLLM Proxy**, **OpenAI Direct**, and **Deterministic** metering; 4-level routing (`User Override → Agent Override → Profile Route → Global Default`), data-classification governance gates (`HTTP 403`), secret-ref enforcement, live discovery, fallback chains, and PostgreSQL override sync via `platform_configs`
13. **Hybrid Tiered Investigation *(Complete)*** — Pure zero-dep [`InvestigationEngine` + `NativeIterativeEngine`](apps/api/app/agent_sdk/investigation.py) (bounded multi-hop, dynamic ref/LLM follow-ups, `ArtifactRef` scratchpad isolated from Reviewer CoT) + optional [`DeepAgentsMCPEngine`](apps/api/app/modules/agents/deepagents_adapter.py) (`pip install -e ".[deepagents]"`, read-only ACL-scoped MCP tools, strict output gate, automatic fallback) + DB-backed [`EscalationPolicy`](apps/api/app/modules/agents/investigation_router.py) + [`deep_research.yaml`](config/workflows/deep_research.yaml)
14. **Enterprise NFR Waves A–C *(Complete)*** — Migration `0007_enterprise_nfr_wave` (**37 PostgreSQL tables** incl. `platform_configs`, `tenant_id` columns, composite indexes, hash-chained `audit_logs`); zero-dep Prometheus **`/metrics`**, `contextvars` correlated JSON logs, optional OTel OTLP hook, pooled Redis/`httpx`/DB pools, Redis cache (`dashboard` + `embed`), batched overlapping indexing, durable Redis job queue (`async_mode=true` → `202 Accepted` + [`worker.py`](apps/api/app/worker.py)), **`GET /api/v1/audit/verify`**, **`GET/PUT /api/v1/settings/governance`**, plus `docker-compose.prod.yml` & `infra/` manifests (OTel, Prometheus/SLO alerts, K8s/HPA/KEDA, RLS SQL, `k6`)
15. **Live Command Centre UX & Interop *(Complete)*** — **`19/19` live routes** via same-origin `/apila-api/*` proxy (zero CORS errors), `Global Product Switcher` (`CODE — Name`), calm **Workspace / Admin** nav toggle, `Quick Setup Wizard` (incl. **GitHub**), `/models` (pinned default + clickable discovered chips), `/workspace` (non-blocking instant redirect to `/runs/[code]` + **Advanced Settings** + enforced `DiscoveryInput.source_types`), `/runs/[runId]` & `/runs/[runId]/workflow` (unified `SubTabs`, 5-step progress story, live DAG + checkpoints + toggleable `MiniMap`), `/versions` scoped diffs & lineage (`OpenAPI`/`GitHub` badges fixed), `/agents` (A2A Card/invoke modal + **MCP Tool Playground tab**), `/settings` (100% DB-persisted weights + governance + escalation), live `/me` Account Menu, and **`0` console/401 errors** across the live browser sweep (live local benchmark: `151.4 RPS`, `p95 = 191.64ms`, `0%` errors)
16. **Production Cutover Wave D *(Complete)*** — Full OIDC/JWKS JWT verification & IdP group→RBAC mapping (`apps/api/app/core/security.py`), `apply_tenant_rls_context()` (`db.py`), pluggable `env://` / `file://` / Vault KV v2 secret resolver (`core/secrets.py`), live `Confluence` / `Jira` / `SharePoint` `resolve_adapter()` wiring (`sync_service.py`), config-swappable `openai_compatible` embeddings (`trace/indexing.py`), `S3ArtifactStore` (`adapters/storage.py`), append-only audit immutability SQL trigger (`infra/db/audit_immutability.sql`), golden-product evaluation harness (`scripts/eval_golden.py`), and optional `pyproject.toml` extras (`[oidc]`, `[s3]`, `[prod]`)
17. **Semantic Entailment & Multi-Product Per-Agent Evals *(Complete)*** — Pure zero-DB [`app/agent_sdk/entailment.py`](apps/api/app/agent_sdk/entailment.py) (`llm_entailment` on any BYOM model + fail-safe `deterministic_nli` catching numeric/unit/percentage mismatches, sentence-scoped polarity & `without` flips, hallucinated routes/entities/quantities, and prompt injections) wired into `FactCheckerAgent`, strict `VerificationReport` schema sync (`docs/contracts/agent-schemas.json`), multi-product ground-truth JSONL eval suite ([`app/agent_sdk/evals.py`](apps/api/app/agent_sdk/evals.py), `apps/api/evals/fixtures/*.jsonl`, `scripts/eval_agents.py` — `39/39` cases across `PAY-CORE`, `LEDGER-X`, `IAM-CORE`, `P=1.0`, `R=1.0`, `F1=1.0`, `faithfulness=1.0`, `3/3` injections flagged)
18. **1-to-Many Legacy Estates, GitHub Connector & Era Timeline *(Complete)*** — Alembic **`0008_legacy_multi_source_github`** (configurable `ProductSourceBinding` with `era_label`, `priority_weight`, `since_date`/`until_date`, `max_revisions`, `include_patterns`/`exclude_patterns`, `enabled`, persisted `cursor_state`, plus **`document_product_links`** shared-doc join table); official **GitHub / GitHub Enterprise REST v3 adapter** ([`adapters/github.py`](apps/api/app/modules/connectors/adapters/github.py)); multi-binding fan-out sync with cursor resume (`sync_product_bindings`); era-aware & shared-doc-aware `hybrid_search()`; dynamic sentence-level cross-source conflict detection (`plumbline/engine.py`); **25-year legacy showcase `CORE-LEDGER`** (`1998 Mainframe → 2008 SOA/ESB → 2022+ Cloud`, 11 bindings across Confluence/Jira/SharePoint/GitHub, shared `mtls-zero-trust.md`, auto-detected `5s` vs `30s` conflict); and new **`/products/[productCode]/sources`** configurator (**19 Next.js page routes**)
19. **Production Hardening, Generalization & UX Simplification (Sprints 1–3 + UX Pass) *(Complete)*** — **`0` `LocalArtifactStore` bypasses** (`S3ArtifactStore` binary `put_bytes()`/`get_bytes()` wired into Studio exports), **`0` silent `except ...: pass` blocks** across all 82 backend modules, live BYOM `invoke_llm_or_fallback()` wired into **8 reasoning/writing agent classes**, Confluence Cloud REST v2 publish/update + live `/diff`, Ollama `pad_normalize`, generic non-`PAY-CORE` graph/track/diagram/dossier engine, **`GET /documents?product_code=`** & `{doc_ref:path}/lineage`, **Dual Dark + Light themes**, calm **8-item Workspace nav** with live badges, unified `SubTabs`, `ALLOW_DEMO_FALLBACK` (`10/19`), `<ErrorState />` (`13/19`), `<LoadingSkeleton />` & `<EmptyState />` (`9/19`), `<ConfirmDialog />` (`3` flows), `useFocusTrap` (all 5 overlays), mobile `390×844` drawer parity, **`0` hardcoded `dos-pay-core-v4` / `run-2026-041` / jargon hits**, **`0` cold-load `401`s** on `/workspace`, **`112/112` passing pytest checks across `22` test files**, and clean `tsc --noEmit && next build` (**`19` routes**; verified **UX `9.2/10`**, **Journey `9.1/10`**)


---

## Workspace Documentation

- **[Day in the Life Simulation (`docs/DAY_IN_THE_LIFE_SIMULATION.md`)](docs/DAY_IN_THE_LIFE_SIMULATION.md)** — Live-captured CLI, A2A, MCP JSON-RPC 2.0, workflow checkpoints, SHA-256 audit verification, and historical `1280×800` UI walkthrough captures (note: pre-UX-pass Dark-theme baseline; see latest Dual Dark/Light & calm 8-item Workspace summary above).
- **[Phased Enterprise Rollout Guide (`docs/ROLLOUT_GUIDE.md`)](docs/ROLLOUT_GUIDE.md)** — Selective Pilot (5–10 engineers) → Department (50–100) → Company-Wide gates, KPIs, and rollback procedures.
- **[Architecture Reference (`docs/Architecture.md`)](docs/Architecture.md)** — Consolidated architecture with industry-standard **C4 Diagrams (Levels 1–4)**, Hexagonal Agent SDK, ERD, state machine, sequence diagram, hybrid retrieval, security, NFR Waves A–C, and ADR-001–010.
- **[360° Setup & Configuration Guide (`docs/Setup.md`)](docs/Setup.md)** — Complete setup covering Docker (+ `docker-compose.prod.yml`), all env vars (including `LLM_*`, pools, OTel, worker & [`config/models.yaml`](config/models.yaml)), **all 19 hybrid agent configs**, declarative YAML workflows, MCP/SDK packaging, quality & governance policies, connectors, RBAC/OIDC, testing, and troubleshooting.
- **[A-to-Z User Guide (`docs/user-guide.md`)](docs/user-guide.md)** — Complete walkthrough of concepts, **all 18 Command Centre page routes**, step-by-step workflows, role guide, `curl` API/MCP/A2A/Models cookbook, FAQ, and glossary.
- **[Standalone Agent SDK (`packages/apila-agent-sdk`)](packages/apila-agent-sdk/README.md)** — Zero-DB/HTTP redistributable package build and standalone invocation example.
- **Exported Contracts:**
  - [OpenAPI 3.1 Contract](docs/architecture/openapi.json) — Live auto-generated FastAPI contract (**80 total paths**, `76` `/api/v1/*`).
  - [Agent JSON Schemas (`36`)](docs/contracts/agent-schemas.json) — Versioned JSON Schema catalog for cross-language consumers.
  - [A2A Agent Cards (`19`)](docs/contracts/agent-cards.json) — Standard capability descriptors for all 19 roles.
- [Architecture & Engineering Blueprint](docs/ARCHITECTURE_BLUEPRINT.md) — Original 16-section reference blueprint and Antigravity master prompt.
- **Runbooks:**
  - [Operations Runbook](docs/runbooks/OPERATIONS.md) — Startup, `/health`, `/ready`, `/metrics`, backup/restore, Redis outage recovery, and production checklist.
  - [Pilot Onboarding Guide](docs/runbooks/PILOT_ONBOARDING.md) — Release 1 single-product rollout from mock adapters to live Confluence, Jira, and SharePoint.
- [Phase 1 Architecture Package](docs/architecture/README.md) — Reviewable engineering artifacts:
  - [01 · Solution Architecture](docs/architecture/01-solution-architecture.md)
  - [02 · Repository Structure](docs/architecture/02-repository-structure.md)
  - [03 · Database Schema & ERD](docs/architecture/03-database-schema.md)
  - [04 · Agent Contracts](docs/architecture/04-agent-contracts.md)
  - [05 · Workflow State Machine](docs/architecture/05-workflow-state-machine.md)
  - [06 · API Specification](docs/architecture/06-api-specification.md)
  - [07 · Architecture Decision Records](docs/architecture/07-adrs.md)
  - [08 · Architecture Review & Risks](docs/architecture/08-architecture-review-and-risks.md)
  - [09 · UI Design Specification](docs/architecture/09-ui-design-spec.md)
  - [10 · Implementation Roadmap](docs/architecture/10-implementation-roadmap.md)
