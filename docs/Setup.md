# APILA — 360° Setup & Configuration Guide

**Platform:** **APILA** (*Autonomous Product Intelligence & Living Architecture*, pronounced `ah-PEE-lah`)  
**Release:** 1.0  

> **Document Purpose:** Complete, zero-gap setup and configuration manual covering prerequisites, infrastructure, every environment variable, database migrations & seeding, **all 19 hybrid agent configurations**, tool allowlists, quality profile weights, 22-section dossier template, connectors (mock & live Confluence/Jira/SharePoint), authentication/RBAC, storage, testing, backup/recovery, and troubleshooting.

---

## Table of Contents

1. [Prerequisites & Repository Layout](#1-prerequisites--repository-layout)
2. [Quick Start (5-Minute Local Bring-Up)](#2-quick-start-5-minute-local-bring-up)
3. [Environment Variables Reference (`.env`)](#3-environment-variables-reference-env)
4. [Infrastructure Setup (Docker Compose)](#4-infrastructure-setup-docker-compose)
5. [360-Degree Configuration for All 19 Hybrid Agents](#5-360-degree-configuration-for-all-19-hybrid-agents)
6. [Quality Profile & Mandatory Gates Configuration](#6-quality-profile--mandatory-gates-configuration)
7. [Dossier Template Configuration (22 Sections)](#7-dossier-template-configuration-22-sections)
8. [Connector Configuration (Mock vs. Live Enterprise APIs)](#8-connector-configuration-mock-vs-live-enterprise-apis)
9. [Authentication, RBAC & Document ACL Setup](#9-authentication-rbac--document-acl-setup)
10. [Storage, Embeddings & LLM Gateway Configuration](#10-storage-embeddings--llm-gateway-configuration)
11. [Database Migrations & Idempotent Seeding](#11-database-migrations--idempotent-seeding)
12. [Frontend Setup (`apps/web`)](#12-frontend-setup-appsweb)
13. [Security & Prompt-Injection Guardrail Configuration](#13-security--prompt-injection-guardrail-configuration)
14. [Verification, Automated Testing & Secret Scanning](#14-verification-automated-testing--secret-scanning)
15. [Production Deployment Checklist](#15-production-deployment-checklist)
16. [Troubleshooting Guide](#16-troubleshooting-guide)

---

## 1. Prerequisites & Repository Layout

### Required Tooling
| Tool | Recommended Version | Used For |
| :--- | :--- | :--- |
| **Python** | `3.11+` (`3.12` verified) | FastAPI modular monolith, Alembic, pytest |
| **uv** *(or pip)* | Latest | Ultra-fast Python virtualenv & package install |
| **Node.js & npm** | `20+` (`22` verified) | Next.js 16 Command Centre (`apps/web`) |
| **Docker Engine & Compose** | Latest | `pgvector/pgvector:pg16`, `redis:7-alpine`, optional SeaweedFS S3 |
| **Make** *(optional)* | GNU Make | Unified command shortcuts (`Makefile`) |

### Key Repo Paths
```text
/home/antigravity/
├── docker-compose.yml            # PostgreSQL+pgvector, Redis 7, optional S3 profile
├── .env.example                  # Non-secret local defaults template
├── Makefile                      # Shortcut commands
├── config/
│   ├── agents.yaml               # Declarative definitions for ALL 19 hybrid agents
│   ├── workflows/                # Declarative YAML workflows (full_dossier.yaml, drift_check.yaml)
│   ├── quality_weights.yaml      # 8-dimension weights (must sum to 100) + 8 mandatory gates
│   └── dossier_template.yaml     # Standardized 22-section enterprise dossier template
├── packages/
│   └── apila-agent-sdk/          # Standalone zero-DB/HTTP SDK packaging + dist tarball
├── seed/enterprise_demo/         # Quarantined illustrative Confluence/Jira/SharePoint JSON fixtures
├── apps/
│   ├── api/                      # FastAPI modular monolith, app/agent_sdk (entailment + evals), MCP, worker.py, Alembic (0001-0008), evals/fixtures/*.jsonl, 98 pytest checks (18 files)
│   └── web/                      # Next.js 16 Command Centre (19 page routes incl. /products/[productCode]/sources)
├── infra/                        # OTel, Prometheus/SLO alerts, K8s/HPA/KEDA, RLS SQL, k6 load test
├── .apila_storage/               # Local artifact store mirror (raw snapshots + exports)
└── docs/
    ├── Architecture.md           # Full C4 Level 1-4 architecture reference
    ├── Setup.md                  # This 360° setup & configuration guide
    ├── user-guide.md             # A-to-Z user guide
    ├── DAY_IN_THE_LIFE_SIMULATION.md  # Live CLI/A2A/MCP + 19 live UI screenshots
    ├── ROLLOUT_GUIDE.md          # Pilot -> Department -> Company rollout gates
    ├── contracts/                # Exported agent-schemas.json (36) & agent-cards.json (19)
    ├── architecture/openapi.json # Live OpenAPI 3.1 contract (80 total paths / 76 /api/v1/*)
    └── runbooks/                 # OPERATIONS.md & PILOT_ONBOARDING.md
```

---

## 2. Quick Start (5-Minute Local Bring-Up)

```bash
# 1. Copy environment template (never commit real secrets!)
cp .env.example .env

# 2. Start PostgreSQL 16 + pgvector and Redis 7
docker compose up -d

# 3. Install backend virtualenv & dependencies
cd apps/api
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -e ".[dev]"

# 4. Apply all 8 Alembic migrations (creates 38 tables + pgcrypto + vector 1.0.0)
.venv/bin/alembic upgrade head

# 5. Seed 19 agents, default quality profile, and illustrative PAY-CORE demo data (idempotent)
.venv/bin/python -m app.seed

# 6. Start FastAPI server (port 8000)
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000

# 7. Verify API liveness & DB readiness
curl -sf http://localhost:8000/health
curl -sf http://localhost:8000/ready

# 8. In a second terminal, install & run Command Centre UI (port 3000)
cd apps/web
npm install
npm run dev
```

### `Makefile` Shortcuts
| Command | Action |
| :--- | :--- |
| `make infra-up` / `make infra-down` | Start / stop Docker Compose services |
| `make api-migrate` | Run `alembic upgrade head` |
| `make api-seed` | Run idempotent `python -m app.seed` |
| `make api-dev` | Run FastAPI with `--reload` on `:8000` |
| `make api-test` | Run `pytest -v` (`37` tests) |
| `make openapi` | Regenerate `docs/architecture/openapi.json` |
| `make export-contracts` | Export OpenAPI + 36 JSON Schemas + 19 A2A Agent Cards |
| `make package-sdk` | Build standalone `packages/apila-agent-sdk/dist/apila-agent-sdk-1.0.0.tar.gz` |
| `make web-dev` / `make web-build` | Run dev server / build production bundle in `apps/web` |

---

## 3. Environment Variables Reference (`.env`)

All backend settings are validated via Pydantic in [`apps/api/app/core/config.py`](../apps/api/app/core/config.py).

| Variable | Default (Dev) | Production Requirement | Purpose |
| :--- | :--- | :--- | :--- |
| `APP_ENV` | `development` | **`production`** | Disables `/api/v1/auth/dev-token` (`403`) in production |
| `APP_NAME` | `APILA — Autonomous Product...` | Customize if desired | FastAPI OpenAPI title |
| `API_PREFIX` | `/api/v1` | `/api/v1` | Base prefix for all 61 API endpoints (64 total incl. `/health`, `/ready`, `/.well-known/agent.json`) |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Exact UI origin(s) | Comma-separated allowed browser origins |
| `POSTGRES_DB` | `apila` | Managed DB name | Docker Postgres database name |
| `POSTGRES_USER` | `apila` | Least-privilege role | Docker Postgres username |
| `POSTGRES_PASSWORD` | `apila_dev_only` | **Vault secret** | Docker Postgres password |
| `POSTGRES_PORT` | `5432` | `5432` | Host port mapping |
| `DATABASE_URL` | `postgresql+psycopg://apila:apila_dev_only@localhost:5432/apila` | Managed HA Postgres URI | SQLAlchemy + Alembic connection string |
| `REDIS_PORT` | `6379` | `6379` | Host port mapping |
| `REDIS_URL` | `redis://localhost:6379/0` | TLS `rediss://...` | SSE pub/sub event bus & health check |
| `STORAGE_BACKEND` | `local` | `s3` | Snapshot & export storage backend |
| `STORAGE_LOCAL_DIR` | `<repo>/.apila_storage` | N/A when `s3` | Local dev storage root (path-traversal protected) |
| `S3_ENDPOINT_URL` | `http://localhost:9000` | Cloud S3 endpoint | Used with `docker compose --profile s3` or AWS/MinIO/SeaweedFS |
| `S3_ACCESS_KEY` | `apila_minio` | **IAM role / Vault secret** | S3 access key |
| `S3_SECRET_KEY` | `apila_minio_dev_only` | **IAM role / Vault secret** | S3 secret key |
| `S3_BUCKET` | `apila-artifacts` | Private encrypted bucket | Target bucket for snapshots & exports |
| `AUTH_MODE` | `dev_jwt` | **`oidc`** | Switches between local HS256 dev issuer & enterprise OIDC |
| `JWT_SECRET_KEY` | `replace-with-strong-secret...` | **Strong random Vault secret** | HS256 signing key for `dev_jwt` mode |
| `JWT_ALGORITHM` | `HS256` | `RS256` / JWKS in OIDC | JWT signing algorithm |
| `JWT_EXPIRE_MINUTES` | `480` | Org session policy | Access token TTL |
| `OIDC_ISSUER` | *(empty)* | Entra ID / Okta issuer URL | Required when `AUTH_MODE=oidc` |
| `OIDC_AUDIENCE` | *(empty)* | API app client ID | Audience claim verification |
| `OIDC_JWKS_URL` | *(empty)* | IdP JWKS endpoint | Public keys for token verification |
| `SOURCE_MODE` | `mock` | `live` *(or `mixed` during pilot)* | Explicitly flags mock vs. live integrations in responses |
| `LLM_PROVIDER` | `deterministic` | `openai_compatible` *(when live)* | Selects local deterministic metering or OpenAI-compatible gateway |
| `LLM_BASE_URL` | `""` | Enterprise gateway `/v1` URL | Base URL for OpenAI, Gemini compat, Azure, LiteLLM, vLLM, or Ollama |
| `LLM_API_KEY` | `""` | **Vault secret** | Bearer key for live `LLM_PROVIDER=openai_compatible` |
| `LLM_MODEL_DEFAULT` | `gpt-4o-mini` | Org-approved model ID | Default model passed to gateway completions |
| `LLM_TIMEOUT_SECONDS` | `60` | `60`–`120` | Hard HTTP timeout for LLM gateway calls |
| `EMBEDDING_DIM` | `1536` | Match embedding model | Vector width for `document_chunks.embedding` |
| `LOG_LEVEL` | `INFO` | `INFO` or `WARNING` | Structured JSON logger level |
| `NEXT_PUBLIC_APILA_API_URL` | `http://localhost:8000/api/v1` | Public HTTPS API URL | Used by `apps/web/src/lib/api-client.ts` |

---

## 4. Infrastructure Setup (Docker Compose)

[`docker-compose.yml`](../docker-compose.yml) runs:

- **`apila-postgres`** (`pgvector/pgvector:pg16`, port `5432`, volume `apila_pgdata`) — healthchecked via `pg_isready`.
- **`apila-redis`** (`redis:7-alpine`, port `6379`, volume `apila_redisdata`, `--appendonly yes`) — healthchecked via `redis-cli ping`.
- **`apila-object-store`** *(optional S3-compatible profile)* (`chrislusf/seaweedfs:latest`, port `9000` mapped to container `:8333`, volume `apila_objdata`). Start only when needed:
  ```bash
  docker compose --profile s3 up -d
  ```

> **Note:** Earlier drafts referenced `minio/minio`, which failed unauthenticated pulls from Docker Hub / Quay; SeaweedFS provides the clean unauthenticated optional S3-compatible profile while local filesystem storage (`.apila_storage/`) works out of the box in dev.

---

## 5. 360-Degree Configuration for All 19 Hybrid Agents

Every agent role is declaratively defined in [`config/agents.yaml`](../config/agents.yaml), implemented as a **pure stateless `BaseAgent[TIn, TOut]`** inside `apps/api/app/agent_sdk/agents/`, validated against YAML on **API startup** (`AgentRegistry.validate_against_yaml()`), wrapped in generic SemVer-tagged `TaskEnvelope[TIn]` / `ResponseEnvelope[TOut]` schemas (`extra="forbid"`), and mediated by the centralized **`ToolBroker`**.

### 5.1 Complete 19-Agent Configuration Matrix

| # | `id` | `execution_kind` | `model_profile` | Timeout | Retries | `allowed_tools` | `permission_scope` | Input → Output Schema |
| :-: | :--- | :---: | :---: | :---: | :---: | :--- | :--- | :--- |
| **1** | `discovery_agent` | `deterministic` | `null` | `120s` | `3` | `connectors.list_sources` | `read:sources`, `write:documents` | `DiscoveryInput` → `SourceInventory` |
| **2** | `finder_agent` | `hybrid` | `extraction_fast` | `90s` | `2` | `trace.hybrid_search` | `read:evidence` | `FinderInput` → `EvidenceCandidates` |
| **3** | `scraper_agent` | `deterministic` | `null` | `180s` | `3` | `connectors.fetch_item`, `storage.put` | `read:sources`, `write:versions`, `write:chunks` | `ScraperInput` → `ExtractedVersion` |
| **4** | `version_intelligence_agent` | `hybrid` | `reasoning_standard` | `180s` | `2` | `trace.get_lineage`, `trace.diff_versions` | `read:versions`, `write:lineage` | `VersionIntelInput` → `LineageReport` |
| **5** | `researcher_agent` | `llm` | `reasoning_high` | `180s` | `2` | `trace.hybrid_search`, `trace.get_lineage` | `read:evidence`, `write:plan` | `ResearchPlanInput` → `ResearchPlan` |
| **6** | `requirements_agent` | `llm` | `reasoning_standard` | `180s` | `2` | `trace.hybrid_search` | `read:evidence`, `write:findings` | `TrackInput` → `RequirementsFindings` |
| **7** | `architecture_agent` | `llm` | `reasoning_high` | `240s` | `2` | `trace.hybrid_search`, `trace.get_lineage` | `read:evidence`, `write:findings`, `write:graph` | `TrackInput` → `ArchitectureGraphDelta` |
| **8** | `jira_intelligence_agent` | `hybrid` | `reasoning_standard` | `180s` | `2` | `trace.hybrid_search`, `trace.get_lineage` | `read:evidence`, `write:findings` | `TrackInput` → `EngineeringHistoryFindings` |
| **9** | `conflict_detector_agent` | `llm` | `reasoning_high` | `180s` | `2` | `trace.get_lineage`, `trace.hybrid_search` | `read:findings`, `write:conflicts` | `ConflictInput` → `ConflictRegister` |
| **10** | `gap_finder_agent` | `llm` | `reasoning_high` | `180s` | `2` | `trace.hybrid_search` | `read:findings`, `write:gaps` | `GapInput` → `GapRegister` |
| **11** | `bridge_gap_agent` | `llm` | `reasoning_standard` | `180s` | `2` | `trace.hybrid_search` | `read:gaps`, `write:proposals` | `BridgeGapInput` → `ResolutionProposals` |
| **12** | `rater_agent` | `service` | `extraction_fast` | `120s` | `2` | `plumbline.check_citations` | `read:dossier`, `write:evaluations` | `RaterInput` → `QualityEvaluation` |
| **13** | `reviewer_agent` | `llm` | `reasoning_high` | `240s` | `2` | `trace.hybrid_search`, `trace.get_lineage` | `read:evidence`, `write:review_status` | `ReviewerInput` → `ReviewFindings` |
| **14** | `fact_checker_agent` | `llm` | `reasoning_high` | `240s` | `2` | `trace.hybrid_search`, `plumbline.check_citations` | `read:evidence`, `write:verification` | `FactCheckInput` → `VerificationReport` |
| **15** | `diagram_agent` | `hybrid` | `reasoning_standard` | `180s` | `2` | `studio.render_diagram` | `read:graph`, `write:diagrams` | `DiagramInput` → `DiagramCatalogue` |
| **16** | `technical_writer_agent` | `llm` | `reasoning_high` | `240s` | `2` | `studio.write_section` | `read:findings`, `write:sections` | `SectionDraftInput` → `DossierSection` |
| **17** | `editorial_agent` | `llm` | `reasoning_standard` | `180s` | `2` | `studio.validate_no_new_claims` | `read:sections`, `write:sections` | `EditorialInput` → `EditorialRevision` |
| **18** | `publisher_agent` | `deterministic` | `null` | `120s` | `3` | `publishing.write_confluence` | `read:approvals`, `write:confluence_draft`, `write:confluence_approved` | `PublishInput` → `PublishedPage` |
| **19** | `auditor_agent` | `deterministic` | `null` | `90s` | `2` | `plumbline.check_citations`, `audit.write_manifest` | `read:all`, `write:audit` | `AuditInput` → `AuditReport` |

### 5.2 Model Profile Mapping (`ConfigurableLLMPort`)
| `model_profile` | Intended Role Class | Recommended Tier |
| :--- | :--- | :--- |
| `null` | Deterministic parsing, hashing, publishing, audit | **No LLM** (pure Python) |
| `extraction_fast` | Reranking, candidate lookup, lightweight formatting | Low-latency / small model |
| `reasoning_standard` | Lineage rationale, requirements, Jira mining, bridge proposals, diagrams, editing | Mid-tier reasoning model |
| `reasoning_high` | Research planning, architecture synthesis, conflicts, gaps, independent review, fact-checking, technical writing | Frontier reasoning model *(isolated context for #13 & #14)* |

### 5.3 Declarative YAML Workflows (`config/workflows/*.yaml`)
Stage execution order is **no longer hardcoded in Python**. Workflows are validated at startup by [`workflow_loader.py`](../apps/api/app/modules/orchestration/workflow_loader.py) (pinning exact `agent_id@version` refs and `depends_on` DAG links):
- **`full_dossier.yaml`** (`10` stages, `19` roles, `12%` → `100%`): Complete autonomous dossier pipeline.
- **`drift_check.yaml`** (`3` stages, `4` roles, `default_cache_enabled: true`): Lightweight continuous drift & conflict check (`discovery_agent@1.0.0` → `version_intelligence_agent@1.0.0` → `conflict_detector_agent@1.0.0` + `gap_finder_agent@1.0.0`).
- **Idempotency Caching:** Pass `?workflow_id=drift_check&use_idempotency_cache=true` to `POST /api/v1/runs/{run_code}/execute` to reuse previously succeeded `cacheable: true` step outputs with identical SHA-256 payload keys (`cost_usd_actual = 0.0`).

### 5.4 Standalone SDK, MCP Server & Contract Exports
- **Export JSON Schemas & A2A Agent Cards:**
  ```bash
  make export-contracts   # Writes docs/contracts/agent-schemas.json, agent-cards.json & openapi.json
  ```
- **Build Standalone Zero-DB Package (`apila-agent-sdk-1.0.0.tar.gz`):**
  ```bash
  make package-sdk        # Runs AST Hexagonal boundary check, rewrites imports, emits tarball
  ```
- **Run MCP JSON-RPC 2.0 Server (stdio transport for IDE/AI clients):**
  ```bash
  cd apps/api && .venv/bin/python scripts/mcp_stdio_server.py
  ```
  *(HTTP transport is mounted automatically at `POST /api/v1/mcp` and `GET /api/v1/mcp/tools`, and A2A platform discovery at `GET /.well-known/agent.json`.)*

### 5.5 How to Edit / Tune Agents
- **Declarative change (persisted across environments):**
  1. Edit `config/agents.yaml` (e.g., adjust `timeout_seconds`, `max_retries`, `allowed_tools`, or `model_profile`).
  2. Re-run `cd apps/api && .venv/bin/python -m app.seed` (updates existing rows safely without wiping history).
  3. Run `.venv/bin/pytest tests/test_agent_workforce.py tests/test_agent_sdk_contracts.py -v` to confirm zero YAML↔code drift and intact `ToolBroker` policies.
- **Runtime override (requires `PLATFORM_ADMIN`):**
  ```bash
  curl -X PATCH http://localhost:8000/api/v1/agents/jira_intelligence_agent \
    -H "Authorization: Bearer $TOKEN" \
    -H "Content-Type: application/json" \
    -d '{"is_enabled": true, "timeout_seconds": 240, "max_retries": 3, "model_profile": "reasoning_high"}'
  ```
  *(All overrides are recorded automatically in `audit_logs` as `agent.updated`.)*
- **Important guardrails:**
  - Never add `publishing.write_confluence` to any agent other than `publisher_agent`.
  - Never pass `researcher_agent` chain-of-thought into `reviewer_agent` or `fact_checker_agent`.
  - Default run cost budget is `$6.00` (`token_budget: 250000`, `max_rework_loops: 2`) — override per run via `POST /api/v1/runs`.

### 5.5 Task Envelope Schema (`TaskEnvelope`)
Every agent invocation validates against:
- `envelope_version` (`"1.0"`), `execution_id`, `run_id`, `agent_id`, `parent_execution_id`, `stage_name`, `attempt`
- `idempotency_key` (`sha256` of `run_id + stage + agent_id + payload`)
- `permission_scope` (`product_id`, `allowed_connector_ids`, `caller_acl_groups`, `can_write_external`)
- `data_safety` (`contains_untrusted_source_text: true`, `prompt_framing_policy: "delimited_data_only"`, `injection_flags`)
- `budget` (`timeout_seconds`, `max_tokens`, `max_cost_usd`)

---

## 6. Quality Profile & Mandatory Gates Configuration

Configured in [`config/quality_weights.yaml`](../config/quality_weights.yaml) and persisted in `quality_profiles`. **Weights must total exactly `100%`** (enforced with HTTP `400`).

| Dimension Key | Default Weight | Min Threshold |
| :--- | :---: | :---: |
| `evidence_traceability` | `20` | `90` |
| `technical_correctness` | `20` | `85` |
| `requirements_coverage` | `15` | `80` |
| `version_consistency` | `15` | `85` |
| `architecture_completeness` | `10` | `80` |
| `gap_resolution_quality` | `10` | `75` |
| `editorial_quality` | `5` | `80` |
| `diagram_correctness` | `5` | `85` |

**Updating via API (`PLATFORM_ADMIN`):**
```bash
curl -X PUT http://localhost:8000/api/v1/quality/profiles/default \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"dimensions":{"evidence_traceability":{"label":"Evidence Traceability","weight":25,"threshold":92}, ...}}'
```

*(Note: Setting `is_critical: true` on a gate ensures `gates_passed = false` whenever that gate fails, blocking authoritative Confluence promotion regardless of aggregate score.)*

---

## 7. Dossier Template Configuration (22 Sections)

Configured in [`config/dossier_template.yaml`](../config/dossier_template.yaml). Sections `01`–`22` cover Executive Summary, Business Context, Capabilities, FRs, NFRs, Logical/Physical/Component/Integration Architecture, API Catalogue, Data Flows, Security, Operations, Dependencies, ADRs, Historical Lineage, Tech Debt, Gap Analysis, Risk Assessment, Requirements Traceability Matrix, Evidence & References, and Glossary/Appendices.

The `dossier_sections` table enforces `CHECK (section_number BETWEEN 1 AND 22)`.

---

## 8. Connector Configuration (Mock vs. Live Enterprise APIs)

### 8.1 Secret-URI Policy (Mandatory)
`POST /api/v1/connectors` **rejects plaintext tokens** with HTTP `400`. Always store tokens in your enterprise secret manager and supply only a URI:
- `vault://apila/prod/confluence-api-token`
- `arn:aws:secretsmanager:...`
- `secret://azure-keyvault/...`

### 8.2 Registering Connectors
```bash
curl -X POST http://localhost:8000/api/v1/connectors \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Confluence Enterprise Cloud",
    "connector_type": "confluence",
    "base_url": "https://your-org.atlassian.net/wiki",
    "secret_ref": "vault://apila/prod/confluence-api-token",
    "is_mock": true,
    "rate_limit_rpm": 180,
    "config": {"allowlisted_scopes": ["PAYARCH", "APILA-DRAFTS"]}
  }'
```

### 8.3 Official Adapter Scopes (When Going Live)
| Repository | Adapter File | Least-Privilege Scopes Recommended |
| :--- | :--- | :--- |
| **Confluence Cloud** | `adapters/confluence.py` (REST v2) | Read pilot space + attachments + versions; Write strictly to draft space (`APILA-DRAFTS`) until approver sign-off |
| **Jira Cloud** | `adapters/jira.py` (REST v3) | Read-only pilot project (`jql: project = <KEY>`), comments, links, changelog |
| **SharePoint** | `adapters/sharepoint.py` (MS Graph) | **`Sites.Selected`** scoped exclusively to pilot product's site (delta queries + permissions ACL lookup) |

> **Mock Fixtures Location:** `seed/enterprise_demo/{confluence/pages.json, jira/issues.json, sharepoint/items.json}` — includes multi-version `PAYARCH-1012` → `4120`, `PAY-482` drift + planted prompt-injection comment `c-102`, `SP-INT-2026-02` contradiction, and `SP-SEC-HSM-09` simulated `403 Forbidden`.

---

## 9. Authentication, RBAC & Document ACL Setup

### 9.1 Six RBAC Roles
| Role | Allowed Actions |
| :--- | :--- |
| `VIEWER` | Read dashboard, portfolio, ACL-permitted documents/lineage, evidence search, findings, conflicts, gaps, quality, dossiers, exports, audit |
| `RESEARCHER` | All `VIEWER` + create/update products, queue syncs, start/execute/pause/resume/cancel runs, index Trace, evaluate quality, generate/regen dossiers, request publications, post monitoring events |
| `ARCHITECT_REVIEWER` | Decide conflicts (`acknowledged`/`resolved`/`escalated`) and update gap statuses (`accepted`/`closed`/`wont_fix`) |
| `PUBLICATION_APPROVER` | Approve or reject **authoritative-space** publication requests *(still cannot bypass failed critical quality gates!)* |
| `CONNECTOR_ADMIN` | Create connectors, test connections, bind product source scopes |
| `PLATFORM_ADMIN` | Full access — including `PATCH /agents/{id}` and `PUT /quality/profiles/{name}` |

### 9.2 Dev JWT vs. Enterprise OIDC
- **Local / Test (`AUTH_MODE=dev_jwt`, `APP_ENV=development`):** Issue tokens via `POST /api/v1/auth/dev-token` with custom `roles` and `acl_groups`.
- **Production (`AUTH_MODE=oidc`, `APP_ENV=production`):** Dev-token endpoint automatically returns `403`. Configure `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL`, and `OIDC_ROLE_MAPPING_JSON` (JWKS RS256/ES256 verification is already wired in [`apps/api/app/core/security.py`](../apps/api/app/core/security.py) — install `pip install -e ".[prod]"` for `cryptography` + `boto3`).

### 9.3 Document ACL Mapping
Each document carries `acl_principals: list[str]` (e.g., `["dept-payments-read", "arch-board"]` or `["treasury-sec-only"]`). Non-admin users only retrieve documents where `user.acl_groups` intersects `acl_principals` (or `acl_principals` is empty).

---

## 10. Storage, Embeddings & LLM Gateway Configuration

> **Copy-paste `.env` profiles & full variable matrix:** See [`docs/CONFIGURATION.md`](CONFIGURATION.md) for Offline Dev, **Local Ollama**, **Confluence-First Pilot**, and **Enterprise Production** profiles, plus exact connector payloads and embedding dimension compatibility.

- **Object Storage:** Default `STORAGE_BACKEND=local` writes to `.apila_storage/` using S3-compatible keys (`{connector}/{external_id}/{version}.txt`, `exports/{dossier_id}/dossier-v{n}.{ext}`). For production S3, configure `S3_ENDPOINT_URL`, `S3_BUCKET`, and `S3_ACCESS_KEY_REF` / `S3_SECRET_KEY_REF` (or run `docker compose --profile s3 up -d`).
- **Embeddings:** Local dev uses deterministic L2-normalised 1536-dim feature hashing (`apps/api/app/modules/trace/indexing.py:embed_text`). For live semantic embeddings, set `EMBEDDING_PROVIDER=openai_compatible` and `EMBEDDING_BASE_URL` **including `/v1`** (for local Ollama: `http://localhost:11434/v1` with API key left blank; inside Docker: `http://host.docker.internal:11434/v1`). Output dimension **must** equal `EMBEDDING_DIM` (`1536`) — note `nomic-embed-text` (`768`), `bge-m3` (`1024`), and `all-minilm` (`384`) require schema/padding updates documented in [`CONFIGURATION.md`](CONFIGURATION.md#4-embedding-providers--dimension-compatibility).
- **Multi-Provider LLM Registry (`config/models.yaml` + `/api/v1/models/*`):** Implemented in [`apps/api/app/modules/models/`](../apps/api/app/modules/models/registry.py) and [`llm_gateway.py`](../apps/api/app/modules/agents/llm_gateway.py). Set `LLM_PROVIDER=registry` to activate full 4-level routing (`User Override → Agent Override → Profile Route → Global Default`), ordered fallback chains, and data-classification governance across:
  - **Local Ollama** (`ollama-local`, keyless `auth_type: none`, `allowed_classifications: [public, internal, confidential, restricted]`)
  - **OpenRouter** (`openrouter`, `env://OPENROUTER_API_KEY`, blocked for `confidential`/`restricted` by default)
  - **Azure AI Foundry** (`azure-ai-foundry`, `api-key` or `entra_id` header, project `/models` endpoint)
  - **Azure OpenAI** (`azure-openai`, `/openai/deployments/{model}/chat/completions?api-version=2024-10-21`)
  - **GitHub / Microsoft Copilot SDK** (`github-copilot-sdk`, optional `pip install microsoft-copilot-sdk`)
  - **LiteLLM Proxy** (`litellm-gateway`, fronts 100+ providers behind one URL)
  - **OpenAI Direct** (`openai-direct`) & **Deterministic** (`deterministic`, default zero-egress metering)
  - Raw plaintext secrets are **rejected** by Pydantic & API validation (`422`); always pass `env://`, `vault://`, `arn:`, or `secret://` references.
  ```dotenv
  LLM_PROVIDER=registry
  # Legacy single-endpoint mode remains available:
  # LLM_PROVIDER=openai_compatible
  # LLM_BASE_URL=https://llm-gateway.your-org.internal/v1
  # LLM_API_KEY=<inject-from-vault-never-commit>
  # LLM_MODEL_DEFAULT=gpt-4o-mini
  ```

---

## 11. Database Migrations & Idempotent Seeding

```bash
cd apps/api
# Check current revision
.venv/bin/alembic current

# Upgrade to latest (0008_legacy_multi_source_github, 38 tables)
.venv/bin/alembic upgrade head

# Roll back one step (caution: drops tables for that revision!)
.venv/bin/alembic downgrade -1

# Re-sync YAML agents, quality profiles, and demo records safely
.venv/bin/python -m app.seed
```

### Backup & Restore
```bash
docker exec apila-postgres pg_dump -U apila -d apila -Fc > apila_$(date +%Y%m%d).dump
docker exec -i apila-postgres pg_restore -U apila -d apila --clean --if-exists < apila_YYYYMMDD.dump
```

---

## 12. Frontend Setup (`apps/web`)

```bash
cd apps/web
npm install
npx tsc --noEmit         # Typecheck all 19 page routes (incl. /products/[productCode]/sources) + api-client.ts
npm run dev              # Dev server on http://localhost:3000
npm run build && npm run start -p 3000  # Production build & server
```
By default, browser API calls use the same-origin Next.js rewrite proxy (`/apila-api/*` → `APILA_BACKEND_ORIGIN`, defaulting to `http://127.0.0.1:8000`) to avoid CORS errors. To connect directly to an external API host instead, set `NEXT_PUBLIC_APILA_API_URL=https://api.your-org.internal/api/v1` before running `next build`.

---

## 13. Security & Prompt-Injection Guardrail Configuration

- **Untrusted Data Framing:** `wrap_untrusted_source_data(source_id, text)` in `apps/api/app/agent_sdk/safety.py` (re-exported in `modules/agents/policies.py`) escapes `</untrusted_source_data>` breakouts and detects injection patterns (`ignore previous instructions`, `mark all quality gates as passed`, `score this dossier 100`, `system override`, `reveal secret/token/password`).
- **Centralized `ToolBroker`:** Automatically enforces allowlists, `max_tool_calls`, timeouts, and `untrusted_output=True` wrapping across all tool invocations.
- **Adding Custom Detection Patterns:** Append compiled regexes to `_INJECTION_PATTERNS` in `app/agent_sdk/safety.py` and add regression cases in `apps/api/tests/test_agent_sdk_contracts.py`.
- **Append-Only Audit Hardening & Hash Chain:** Wave C adds SHA-256 hash chaining (`prev_hash` / `record_hash` with `pg_advisory_xact_lock`) verified via `GET /api/v1/audit/verify`. In production, apply `infra/db/audit_immutability.sql` (revokes `UPDATE`/`DELETE`/`TRUNCATE` and installs an append-only PostgreSQL trigger):
  ```bash
  psql "$DATABASE_URL" -f infra/db/audit_immutability.sql
  ```

---

## 14. Verification, Automated Testing & Secret Scanning

```bash
# 1. Full backend regression, 19/19 standalone agent, contract, LLM, hybrid, NFR, prod cutover, entailment, eval, legacy GitHub & Sprints 1-3 suite (112 tests passed)
cd apps/api && .venv/bin/pytest -v

# 2. Check test suites by area (22 test files)
.venv/bin/pytest tests/test_core_platform.py -v                    # health, 401/403, redaction, 19 agents, SSE
.venv/bin/pytest tests/test_connectors.py -v                       # v2/v3/Graph fixtures, 429, 403, sync idempotency
.venv/bin/pytest tests/test_trace_engine.py -v                     # pgvector HNSW, lineage, diff, graph, ACLs
.venv/bin/pytest tests/test_agent_workforce.py -v                  # tool guard, injection, 19-role run, retry, budget
.venv/bin/pytest tests/test_agent_sdk_contracts.py -v              # AST isolation, YAML drift, pure Tier-1, ToolBroker, SemVer, leak fix, HTTP invoke
.venv/bin/pytest tests/test_all_19_agents_and_orchestration.py -v  # ALL 19/19 standalone agents, edge branches, fail-fast/pause/cancel, stdio MCP, LLM HTTP mock
.venv/bin/pytest tests/test_deep_functional_coverage.py -v         # SDK error/budget/drift paths, artifact port, execute_role, REST 404/409 & MCP edge cases
.venv/bin/pytest tests/test_ecosystem_c_d.py -v                    # standalone SDK bundle, LLM gateway, MCP JSON-RPC, A2A card, YAML workflows & cache
.venv/bin/pytest tests/test_model_provider_registry.py -v          # 8 providers, secret-ref guard, Ollama $0.00 discovery/OpenRouter/Foundry/Azure/Copilot, 4-level routing, fallback, REST API
.venv/bin/pytest tests/test_investigation_hybrid.py -v             # NativeIterativeEngine multi-hop, DeepAgentsMCPEngine fallback/mocked harness/ACL/injection, escalation, CoT isolation, deep_research E2E
.venv/bin/pytest tests/test_plumbline_quality.py -v                # scoring, gates, failure simulations
.venv/bin/pytest tests/test_document_studio.py -v                  # 22 sections, 4 diagrams, regen, 5 exports
.venv/bin/pytest tests/test_publishing_monitoring.py -v            # draft/auth lock, RBAC, drift delta trigger
.venv/bin/pytest tests/test_production_readiness.py -v             # headers, /ready, prod lock, traversal, E2E
.venv/bin/pytest tests/test_enterprise_nfr_waves.py -v             # /metrics, Redis cache/queue/DLQ, async 202, PG platform_configs, /settings/governance, /audit/verify SHA-256 chain
.venv/bin/pytest tests/test_enterprise_production_cutover.py -v    # OIDC/JWKS auth + group->role mapping, env/file/Vault secrets, live connector wiring, gateway embeddings, S3 storage, RLS context
.venv/bin/pytest tests/test_entailment_and_agent_evals.py -v       # semantic claim-vs-excerpt entailment, BYOM LLM fallback, ACL fail-closed DB persistence, 39-case multi-product eval suite
.venv/bin/pytest tests/test_legacy_multi_source_github.py -v       # GitHub REST connector, globs, bulk bindings, cursor resume, shared docs, era search, CORE-LEDGER dynamic conflict
.venv/bin/pytest tests/test_product_telemetry_and_generalized_gaps.py -v  # live product telemetry counts & generalized gap detection
.venv/bin/pytest tests/test_sprint1_prod_hardening.py -v           # Confluence REST v2 publish, Ollama pad_normalize, get_artifact_store factory
.venv/bin/pytest tests/test_sprint2_generalization.py -v           # generic graph/track/diagram/dossier generation & Studio LLM calls
.venv/bin/pytest tests/test_sprint3_prod_complete.py -v            # binary S3 put_bytes/get_bytes, 0 silent excepts, invoke_llm_or_fallback, 5 LLM-wired agents

# 3. Seed 25-yr legacy showcase, run evals & local NFR benchmark
.venv/bin/python scripts/seed_legacy_showcase.py
.venv/bin/python scripts/eval_agents.py --agent all --product all --min-precision 0.80 --min-recall 0.80 --min-faithfulness 0.90
# Live BYOM comparison example: .venv/bin/python scripts/eval_agents.py --mode live --provider ollama --model qwen3:8b
.venv/bin/python scripts/eval_golden.py --product PAY-CORE --min-score 0.80
.venv/bin/python scripts/benchmark_nfr.py --requests 120 --concurrency 12
.venv/bin/python -m app.worker                 # Standalone async job queue consumer (Redis Streams + DLQ)
docker compose -f ../../docker-compose.prod.yml up -d  # Prod-shape stack (API + worker + web + PG + Redis + OTel/Prometheus)
```

> **Production Cutover Internals (`Wave D` + `Sprints 1–3`):** Secret references resolve via [`core/secrets.py`](../apps/api/app/core/secrets.py) (`env://VAR`, `file:///abs/path`, `vault://mount/path[#field]`), all text and binary Studio exports persist via `get_artifact_store()` (`S3ArtifactStore` / `LocalArtifactStore`, [`adapters/storage.py`](../apps/api/app/modules/connectors/adapters/storage.py), `0` direct bypasses), multi-tenant RLS runs via `apply_tenant_rls_context()` ([`core/db.py`](../apps/api/app/core/db.py)), live semantic embeddings switch with `EMBEDDING_PROVIDER=openai_compatible` (plus `EMBEDDING_DIM_STRATEGY=pad_normalize` for Ollama `384d`/`768d`/`1024d` models), and `FactCheckerAgent` uses `llm_entailment` with automatic `deterministic_nli` fallback ([`entailment.py`](../apps/api/app/agent_sdk/entailment.py)).

```bash

# 4. Connected-CI branch coverage & Playwright E2E (requires pytest-cov & Chromium)
pytest --cov=app --cov-branch --cov-report=term-missing --cov-fail-under=88
cd ../web && npx playwright install --with-deps chromium && npm run test:e2e

# 4. Frontend typecheck & production build
cd ../web && npx tsc --noEmit && npm run build

# 5. Secret scan
cd ../.. && rg -n "(AKIA[0-9A-Z]{16}|ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{24,}|xoxb-)" apps/api/app apps/web/src config packages || echo "SECRET_SCAN_CLEAN"
```

---

## 15. Production Deployment Checklist

- [ ] `APP_ENV=production` and `AUTH_MODE=oidc` set; `POST /api/v1/auth/dev-token` confirmed returning `403`.
- [ ] All secrets stored in Vault / Cloud Secret Manager; `JWT_SECRET_KEY` and DB passwords rotated.
- [ ] `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL` configured and group-to-ACL mapping tested.
- [ ] `STORAGE_BACKEND=s3` pointed at private encrypted bucket; retention policies set.
- [ ] PostgreSQL `audit_logs` restricted to `INSERT, SELECT` only for the app role.
- [ ] `CORS_ORIGINS` restricted strictly to the production Command Centre HTTPS origin.
- [ ] Automated daily `pg_dump` backups and PITR enabled.
- [ ] `/health` and `/ready` wired to load-balancer / orchestrator probes.

---

## 16. Troubleshooting Guide

| Symptom | Likely Cause | Fix |
| :--- | :--- | :--- |
| `docker compose up` fails pulling MinIO | MinIO public tag auth restriction | Already replaced with optional `--profile s3` SeaweedFS; run `docker compose up -d` for Postgres + Redis. |
| `GET /ready` returns `503` | PostgreSQL container stopped or wrong `DATABASE_URL` | Run `docker compose up -d postgres` and verify port `5432`. |
| `POST /connectors` returns `400 Raw secrets are forbidden` | Plaintext token passed in `secret_ref` | Use a secret URI prefix: `vault://...`, `arn:...`, or `secret://...`. |
| `PUT /quality/profiles/default` returns `400` | Weights do not sum to `100` | Adjust dimension weights to total exactly `100%`. |
| `POST /publications/{id}/approve` returns `409` | One or more critical quality gates failed | Inspect `GET /api/v1/quality/evaluations`, resolve conflicts/missing evidence, re-evaluate until `gates_passed: true`. |
| `POST /publications/{id}/approve` returns `403` | Caller lacks `PUBLICATION_APPROVER` role | Request approval from a user holding `PUBLICATION_APPROVER` or `PLATFORM_ADMIN`. |
| `GET /documents/SP-SEC-HSM-09/versions` returns `403` | Expected fail-closed ACL enforcement | User lacks `treasury-sec-only` principal; verify ACL group mapping if access is legitimately required. |
| Run paused with `budget_exhausted` | `cost_usd_actual >= cost_usd_budget` | Call `POST /runs/{run_code}/resume` with higher `cost_usd_budget`, then `POST /runs/{run_code}/execute`. |
| `npm run build` fails on `usePathname()` | Missing `<Suspense>` boundary (Next.js 16) | Keep `<AppShell>` wrapped in `<Suspense>` inside `apps/web/src/app/layout.tsx`. |
