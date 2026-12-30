# APILA — Enterprise Architecture Reference

**Platform:** **APILA** (*Autonomous Product Intelligence & Living Architecture*, pronounced `ah-PEE-lah`)  
**Release:** 1.0 (Implemented Modular Monolith + Async Orchestration + PostgreSQL 16 / `pgvector` + Redis 7 + Next.js 16)  
**Tagline:** *From fragmented enterprise repositories to verified, traceable, living product truth.*

> **Document Purpose:** Single, consolidated, industry-standard architecture reference covering the **C4 Model (Level 1 Context, Level 2 Container, Level 3 Component, Level 4 Deployment)**, behavioral workflows, data & knowledge-graph architecture, hybrid 19-role agent workforce, security & governance boundaries, quality engineering, API surface, ADRs, and implemented module map.

---

## Table of Contents

1. [Executive Summary & Core Principles](#1-executive-summary--core-principles)
2. [Six Architectural Layers](#2-six-architectural-layers)
3. [C4 Level 1 — System Context Diagram](#3-c4-level-1--system-context-diagram)
4. [C4 Level 2 — Container Diagram](#4-c4-level-2--container-diagram)
5. [C4 Level 3 — Component Diagrams](#5-c4-level-3--component-diagrams)
6. [C4 Level 4 — Deployment & Runtime Topology](#6-c4-level-4--deployment--runtime-topology)
7. [Backend Modular Monolith Map (16 Modules)](#7-backend-modular-monolith-map-16-modules)
8. [Agent Workforce Architecture (19 Hybrid Roles)](#8-agent-workforce-architecture-19-hybrid-roles)
9. [APILA Trace — Historical Version Intelligence & Hybrid Retrieval](#9-apila-trace--historical-version-intelligence--hybrid-retrieval)
10. [Data Architecture & Entity-Relationship Diagram (38 Tables)](#10-data-architecture--entity-relationship-diagram-38-tables)
11. [Workflow Orchestration, State Machine & Sequence Diagram](#11-workflow-orchestration-state-machine--sequence-diagram)
12. [APILA Plumbline — Quality Engineering & Mandatory Gates](#12-apila-plumbline--quality-engineering--mandatory-gates)
13. [Document Studio & Multi-Format Export Architecture](#13-document-studio--multi-format-export-architecture)
14. [Governed Publishing & Continuous Product Intelligence](#14-governed-publishing--continuous-product-intelligence)
15. [Security, Privacy & Trust Boundaries](#15-security-privacy--trust-boundaries)
16. [API Surface Summary (80 Total Paths · 76 `/api/v1/*`)](#16-api-surface-summary-80-total-paths--76-apiv1)
17. [Architecture Decision Records (ADR Summary)](#17-architecture-decision-records-adr-summary)
18. [Implementation Reality vs. Production Upgrade Path](#18-implementation-reality-vs-production-upgrade-path)

---

## 1. Executive Summary & Core Principles

**APILA** is **not** a generic multi-agent chatbot or a one-off RAG summariser. It is an **Autonomous Product Intelligence & Living Architecture Platform** designed for enterprise departments whose product knowledge is fragmented across Confluence, Jira, SharePoint, uploaded specifications, and OpenAPI contracts.

| Core Principle | Concrete Architectural Realisation |
| :--- | :--- |
| **Modular monolith first** | One FastAPI application (`apps/api`) with 16 cohesive domain modules under `app/modules/` instead of premature microservices or Kubernetes. |
| **Hybrid 19-role workforce** | Roles are separated by contract, tools, and responsibility — **not** by running 19 expensive LLM servers. Deterministic workers handle sync, hashing, chunking, publishing, and auditing. |
| **Evidence before prose** | Agents exchange strictly typed Pydantic JSON envelopes (`TaskEnvelope` / `ResponseEnvelope`) and persist structured `findings`, `evidence_records`, `conflicts`, and `gaps` in PostgreSQL. |
| **Temporal & authority-aware truth** | Every document version is immutable (`content_hash` + `version_label` + `approval_status` + `authority_class`). A newer Jira ticket **never** silently overrides an approved architecture document. |
| **Independent verification** | `reviewer_agent` and `fact_checker_agent` execute isolated retrieval queries directly against PostgreSQL/`pgvector`, without receiving the Researcher's chain-of-thought. |
| **Non-overridable quality gates** | A high aggregate score (e.g., `85.1 / 100`) **cannot** override a failed critical gate (`gates_passed = false` blocks authoritative Confluence promotion with HTTP `409`). |
| **Untrusted data isolation** | All retrieved repository text is wrapped inside `<untrusted_source_data>` delimiters, checked for tag breakouts, and scanned for prompt-injection markers. |
| **Permission-aware by design** | Source `acl_principals` are captured at sync time and enforced inside SQL `WHERE` filters **before** vector or full-text ranking, on document/lineage reads, and on exports. |
| **Human-governed authority** | Research, analysis, review, and draft-space publishing run autonomously; authoritative enterprise wiki promotion requires passed gates **and** explicit `PUBLICATION_APPROVER` sign-off. |
| **Honest source transparency** | Mock development adapters explicitly tag every record, API response, dossier manifest, and UI badge with `is_mock: true` / `LIVE API · MOCK SOURCES` (or `DEMO MODE · OFFLINE` when the API is unreachable). |

---

## 2. Six Architectural Layers

| Layer | Responsibility | Key Technologies in This Repo |
| :--- | :--- | :--- |
| **1. Experience** | Dark-mode Enterprise Command Centre (19 page routes, incl. `/products/[productCode]/sources`), 3-zone shell, `⌘K` palette, Contextual Intelligence drawer, `/models` registry console, MCP Playground, live workflow DAG, Document Studio | Next.js 16 (Turbopack), React 19, TypeScript, Tailwind CSS v4, `@xyflow/react`, `recharts`, `mermaid`, `lucide-react` |
| **2. Orchestration** | Checkpointed autonomous workflow execution, cooperative Pause/Resume/Cancel, cost-budget auto-pause, single-branch fault retry, SSE live event fan-out | FastAPI async orchestrator (`app/modules/orchestration/runner.py`), PostgreSQL `workflow_checkpoints`, Redis 7 Pub/Sub + in-memory fallback |
| **3. Intelligence** | 19 specialized roles (discovery, extraction, version intelligence, research, requirements, architecture, Jira mining, conflict/gap analysis, review, fact-checking, writing, rating, auditing) | Pydantic v2 strict contracts, `config/agents.yaml`, `app/modules/agents/` (`contracts.py`, `policies.py`, `workforce.py`) |
| **4. Knowledge (`APILA Trace`)** | Immutable version history, SHA-256 deduplication, lineage & conflict edges, relational entity graph, ACL+version-aware hybrid retrieval | PostgreSQL 16, `pgvector 1.0.0` (`HNSW vector_cosine_ops`), `GIN tsvector`, Reciprocal Rank Fusion (RRF), `.apila_storage/` (S3-layout mirror) |
| **5. Integration** | Official API adapters with cursor pagination, `429 Retry-After` backoff, changelog/delta sync, ACL capture, plus quarantined mock adapters | `httpx`, `BaseConnector` protocol, Confluence REST v2, Jira REST v3, Microsoft Graph SharePoint (`Sites.Selected`), `seed/enterprise_demo/` |
| **6. Publishing & Assurance (`APILA Plumbline` + Studio)** | 8-dimension scoring, 8 mandatory gates, 22-section dossier assembly, 4 Mermaid diagrams, multi-format exports, governed Confluence publishing, continuous drift triggers | `python-docx 1.2.0`, `reportlab 5.2.0`, `config/quality_weights.yaml`, `config/dossier_template.yaml`, deterministic `publisher_agent`, `monitoring` |

---

## 3. C4 Level 1 — System Context Diagram

Follows Simon Brown's **C4 Model (Level 1 — System Context)** showing APILA as a single enterprise platform, its human personas, source repositories, and supporting enterprise infrastructure.

```mermaid
C4Context
    title System Context Diagram — APILA (Level 1)

    Person(po, "Product Owner", "Configures research scope, reviews gaps and drift alerts, requests publication")
    Person(arch, "Principal / Solution Architect", "Inspects version lineage, decides conflicts, validates dossiers, approves authoritative specs")
    Person(eng, "Engineering & Ops Teams", "Consumes living architecture dossiers, API catalogues, ADRs, and Mermaid diagrams")
    Person(admin, "Platform & Security Admin", "Manages connectors, secret URIs, RBAC, quality weights, agent registry, and audit logs")

    System(apila, "APILA Platform", "Autonomous Product Intelligence & Living Architecture — discovers, traces lineage, verifies evidence, scores quality, generates dossiers, and publishes under governance")

    System_Ext(conf, "Atlassian Confluence Cloud", "REST API v2 — pages, revisions, attachments, labels, draft & authoritative publishing")
    System_Ext(jira, "Atlassian Jira Cloud", "REST API v3 — epics, stories, bugs, comments, issue links, changelogs")
    System_Ext(sp, "Microsoft SharePoint", "MS Graph API (Sites.Selected) — sites, drives, versions, ACL permissions")
    System_Ext(uploads, "Approved Files & OpenAPI Specs", "Internal OpenAPI 3.1 contracts, compliance PDFs, and uploaded docs")

    System_Ext(idp, "Enterprise OIDC / SSO", "Entra ID / Okta — identity federation and ACL group claims (dev_jwt locally)")
    System_Ext(vault, "Enterprise Secrets Manager", "Vault / AWS Secrets Manager / Key Vault — stores API tokens referenced via URI")
    System_Ext(llm, "Enterprise LLM & Embedding Gateway", "Zero-data-retention inference endpoint (swap-in for local deterministic dev providers)")
    System_Ext(obs, "Observability Platform", "OpenTelemetry collector / SIEM consuming structured JSON logs and traces")

    Rel(po, apila, "Configures runs, reviews gaps", "HTTPS")
    Rel(arch, apila, "Reviews lineage, decides conflicts, approves publish", "HTTPS")
    Rel(eng, apila, "Reads dossiers, diagrams, exports", "HTTPS")
    Rel(admin, apila, "Manages policies, connectors, agents", "HTTPS")

    Rel(apila, conf, "Reads pages/history; publishes governed outputs", "HTTPS / REST v2")
    Rel(apila, jira, "Reads issues, comments, changelogs", "HTTPS / REST v3")
    Rel(apila, sp, "Reads files, versions, ACLs (delta sync)", "HTTPS / MS Graph")
    Rel(apila, uploads, "Ingests approved files & OpenAPI", "S3 / Local FS")

    Rel(apila, idp, "Validates JWT & ACL groups", "OIDC / JWKS")
    Rel(apila, vault, "Resolves secret_ref URIs only", "HTTPS")
    Rel(apila, llm, "Policy-scoped inference & embeddings", "HTTPS")
    Rel(apila, obs, "Emits redacted JSON logs & request IDs", "OTLP / stdout")
```

---

## 4. C4 Level 2 — Container Diagram

**C4 Level 2 — Container Diagram** zooming inside the APILA platform boundary to show every deployable container, datastore, and protocol.

```mermaid
C4Container
    title Container Diagram — APILA Platform (Level 2)

    Person(user, "Enterprise User", "Product Owner, Architect, Engineer, or Admin")

    System_Boundary(apila_sys, "APILA Platform Boundary") {
        Container(web, "Web Command Centre", "Next.js 16, React 19, TypeScript, Tailwind v4", "19 page routes (incl. /products/[productCode]/sources) dark-mode SaaS dashboard, ⌘K palette, /models registry, MCP Playground, React Flow DAG, Recharts, Mermaid SVG Studio, Contextual Intel Drawer")
        Container(api, "Application API & Orchestrator", "Python 3.12, FastAPI 0.169, SQLAlchemy 2.1, Pydantic v2", "Modular monolith exposing 80 OpenAPI paths (76 /api/v1/*) incl. REST/SSE/MCP/A2A/metrics, pure app/agent_sdk (19 decoupled agents), ToolBroker, YAML workflows, Plumbline gates, Studio exports, publisher, and drift monitor")
        ContainerDb(pg, "PostgreSQL 16 + pgvector", "pgvector/pgvector:pg16 (38 tables)", "System of record: identity, platform_configs, connectors, immutable document versions, HNSW 1536-d embeddings, GIN tsvector FTS, lineage/entity graph, checkpoints, findings, conflicts, gaps, dossiers, hash-chained audit logs")
        ContainerDb(redis, "Redis 7", "redis:7-alpine", "Transient pub/sub fan-out for SSE live run telemetry, readiness checks, and distributed rate/lock path")
        ContainerDb(obj, "Artifact Storage", "Local FS (.apila_storage) / Optional SeaweedFS S3", "Stores raw source snapshots, extracted texts, and exported HTML, Markdown, DOCX, PDF, and diagram bundle binaries")
        Container(cfg, "Declarative Config Bundle", "YAML (config/*.yaml)", "Version-controlled definitions for 19 agents, 8-dimension quality profile, and 22-section dossier template")
    }

    System_Ext(ext_repos, "Confluence / Jira / SharePoint", "Official REST APIs (or quarantined mock JSON fixtures in dev)")
    System_Ext(idp, "OIDC / SSO Provider", "Enterprise identity (dev_jwt issuer in non-prod)")

    Rel(user, web, "Interacts via browser", "HTTPS :3000")
    Rel(web, api, "REST JSON + SSE live event stream", "HTTPS :8000 /api/v1")
    Rel(api, idp, "Verifies bearer JWT & roles", "OIDC / HS256 dev_jwt")
    Rel(api, pg, "Reads/writes state, graph, vectors, checkpoints, audit", "SQL / psycopg3 :5432")
    Rel(api, redis, "Publishes/subscribes run telemetry events", "RESP :6379")
    Rel(api, obj, "Stores snapshots & export artifacts (SHA-256 hashed)", "POSIX / S3")
    Rel(api, cfg, "Loads & validates agent/quality/template definitions", "File I/O")
    Rel(api, ext_repos, "Syncs sources & publishes governed docs", "HTTPS REST / Mock")
```

---

## 5. C4 Level 3 — Component Diagrams

### 5.1 Application API — Core, Security & Domain Modules

```mermaid
C4Component
    title Component Diagram — APILA Application API (Level 3)

    Container(web, "Web Command Centre", "Next.js 16")

    Container_Boundary(api_b, "FastAPI Modular Monolith (apps/api/app)") {
        Component(mw, "Security & Correlation Middleware", "main.py", "Injects X-Request-ID, nosniff, DENY, no-referrer, no-store, structured request timing logs")
        Component(sec, "Auth, RBAC & Secret Redactor", "core/security.py", "JWT/OIDC guard, require_roles(), recursive redact_secrets()")
        Component(bus, "RunEventBus (SSE)", "core/events.py", "Redis pub/sub with in-memory fallback and 15s heartbeats")

        Component(mod_id, "identity / dashboard / audit", "modules/{identity,dashboard,audit}", "Dev JWT /me, live DB KPIs, append-only secret-redacted audit trail")
        Component(mod_prod, "products / connectors / documents", "modules/{products,connectors,documents}", "Portfolio CRUD, scope bindings, BaseConnector adapters, idempotent sync, ACL-enforced doc reads")
        Component(mod_trace, "APILA Trace Engine", "modules/trace", "Section chunking, 1536-d embeddings, lineage & authority classifier, entity graph, RRF hybrid search")
        Component(mod_work, "Agents & Orchestrator", "modules/{agents,orchestration,findings}", "Pydantic envelopes, ToolAllowlistGuard, untrusted-data framing, 19-role runners, checkpointed DAG runner")
        Component(mod_plumb, "APILA Plumbline Engine", "modules/plumbline", "Conflict/gap registers, typed Bridge Gap proposals, 8-dimension scoring, 8 non-overridable gates")
        Component(mod_studio, "Document Studio", "modules/studio", "22-section builder, 4 Mermaid diagrams + validator, targeted regen, HTML/MD/DOCX/PDF/JSON exports")
        Component(mod_pub, "Publishing & Monitoring", "modules/{publishing,monitoring}", "Deterministic draft auto-publish, authoritative 409 gate lock + approver RBAC, drift delta triggers")
    }

    ContainerDb(pg, "PostgreSQL 16 + pgvector", "38 tables")
    ContainerDb(redis, "Redis 7", "Pub/Sub")
    ContainerDb(obj, "Artifact Store", ".apila_storage / S3")

    Rel(web, mw, "API calls & SSE", "JSON / SSE")
    Rel(mw, sec, "Authenticates & authorizes", "Depends()")
    Rel(mw, mod_id, "Routes")
    Rel(mw, mod_prod, "Routes")
    Rel(mw, mod_trace, "Routes")
    Rel(mw, mod_work, "Routes")
    Rel(mw, mod_plumb, "Routes")
    Rel(mw, mod_studio, "Routes")
    Rel(mw, mod_pub, "Routes")

    Rel(mod_work, mod_trace, "Queries ACL+version-aware evidence")
    Rel(mod_work, mod_plumb, "Persists conflicts, gaps, scores, gates")
    Rel(mod_work, bus, "Emits stage/agent/warning events")
    Rel(mod_studio, obj, "Writes & streams export files")
    Rel(mod_prod, obj, "Stores raw version snapshots")
    Rel(mod_pub, mod_plumb, "Verifies gates_passed before publish")
    Rel(mod_trace, pg, "HNSW + GIN FTS + graph SQL")
    Rel(mod_id, pg, "Appends immutable audit rows")
    Rel(bus, redis, "Publishes SSE envelopes")
```

### 5.2 Connector & Agent Workforce Subsystem (Internal Component Flow)

```mermaid
C4Component
    title Component Diagram — Connectors & Hybrid Agent Workforce (Level 3)

    Container_Boundary(conn_b, "Connector Subsystem (modules/connectors)") {
        Component(proto, "BaseConnector Protocol", "adapters/base.py", "Typed SourceItem, SourceVersion, AttachmentRef, async RateLimiter, 403/429 errors")
        Component(live_c, "Official REST Adapters", "confluence.py / jira.py / sharepoint.py", "httpx async clients with cursor/delta pagination, 429 Retry-After, ACL extraction")
        Component(mock_c, "MockEnterpriseConnector", "adapters/mock/mock_connectors.py", "Reads seed/enterprise_demo JSON, tags is_mock=True, simulates SP-SEC-HSM-09 403")
        Component(sync, "Idempotent Sync Service", "sync_service.py", "Upserts documents, deduplicates immutable versions by SHA-256 hash, audits ACL denials")
    }

    Container_Boundary(ag_b, "Pure Agent SDK (app/agent_sdk — zero DB/HTTP imports)") {
        Component(env, "Typed Contracts & 36 Schemas", "contracts.py / schemas.py", "Generic TaskEnvelope[TIn] & ResponseEnvelope[TOut], ArtifactRef, AgentError, TraceContext, SemVer JSON Schemas")
        Component(broker, "Centralized ToolBroker", "ports.py / safety.py", "Unbypassable allowlist, budget, timeout, telemetry & untrusted_data framing proxy")
        Component(roles, "19 Pure Modular Agents", "agents/*.py / registry.py", "Stateless BaseAgent classes (Tier 1/2/3), SemVer registry, A2A Agent Cards, zero ORM/PAY-CORE strings")
    }

    Container_Boundary(host_b, "Host Adapters, Orchestration & MCP (modules/agents, orchestration, mcp)") {
        Component(adapt, "Host Adapters & Persistence", "adapters.py / persistence.py / llm_gateway.py", "Product-scoped Trace/Plumbline ports, ConfigurableLLMPort, single DB delta-write boundary")
        Component(orch, "Declarative Workflow Runner", "runner.py / workflow_loader.py", "Loads config/workflows/*.yaml, SemVer pinning, payload-hashed idempotency cache, checkpoints")
        Component(mcp_srv, "MCP JSON-RPC 2.0 Server", "modules/mcp/server.py", "Exposes ACL-scoped Trace & Agent Card tools over HTTP (/api/v1/mcp) and stdio")
    }

    Rel(sync, proto, "Invokes")
    Rel(live_c, proto, "Implements")
    Rel(mock_c, proto, "Implements")
    Rel(orch, roles, "Resolves agent_id@semver")
    Rel(orch, env, "Hashes real typed input")
    Rel(roles, broker, "All tool calls mediated")
    Rel(broker, adapt, "Executes scoped ports")
    Rel(orch, adapt, "Commits returned deltas")
    Rel(mcp_srv, adapt, "Shares scoped Trace tools")
```

---

## 6. C4 Level 4 — Deployment & Runtime Topology

```mermaid
C4Deployment
    title Deployment Diagram — APILA Local & Reference Production Topology (Level 4)

    Deployment_Node(dev_host, "Local / VM Runtime (Current Repo)", "Ubuntu Linux + Docker Engine + Node 22 + Python 3.12") {
        Deployment_Node(browser_n, "Client Browser", "Desktop / Tablet / Mobile") {
            Container(ui_inst, "Next.js 16 Command Centre", "Node 22 (:3000)", "19 page routes (incl. /products/[productCode]/sources)")
        }
        Deployment_Node(api_proc, "API Process", "uvicorn / FastAPI (:8000)") {
            Container(api_inst, "apila-api v1.0.0", "Python 3.12 (.venv)", "REST, SSE, MCP, A2A, Orchestrator, Trace, Plumbline, Studio, /metrics")
        }
        Deployment_Node(docker_net, "Docker Compose Network (antigravity_default)", "docker-compose.yml") {
            ContainerDb(pg_c, "apila-postgres", "pgvector/pgvector:pg16 (:5432)", "Volume: apila_pgdata · 38 tables")
            ContainerDb(redis_c, "apila-redis", "redis:7-alpine (:6379)", "Volume: apila_redisdata · appendonly")
            ContainerDb(s3_c, "apila-object-store (Optional profile: s3)", "chrislusf/seaweedfs (:9000)", "Volume: apila_objdata")
        }
    }

    Rel(ui_inst, api_inst, "HTTPS/HTTP REST + SSE", ":8000/api/v1")
    Rel(api_inst, pg_c, "psycopg3 pool", ":5432")
    Rel(api_inst, redis_c, "redis-py / asyncio", ":6379")
    Rel(api_inst, s3_c, "Optional S3 API (local FS default)", ":9000")
```

> **Enterprise Production Upgrade:** Replace single-host Docker with TLS ingress, stateless replicated `web` & `api` containers, dedicated horizontally scaled `worker-orchestrator` and `worker-io` processes (for heavy Docling/Playwright farms), managed HA PostgreSQL 16 + `pgvector` with PITR, managed Redis, private encrypted S3/Blob storage, Vault/Secret Manager, and OIDC/SSO (`AUTH_MODE=oidc`).

---

## 7. Backend Modular Monolith Map (16 Modules)

Every domain lives under `apps/api/app/modules/` with clean service/router separation:

| Module | Files | Primary Responsibility |
| :--- | :--- | :--- |
| `identity` | `router.py` | Dev-only JWT issuer (blocked in `production`/`oidc`), authenticated `/me` |
| `dashboard` | `router.py` | Live KPI aggregations from PostgreSQL (`overview`) |
| `products` | `router.py` | Product CRUD, components count, source scope bindings |
| `connectors` | `router.py`, `sync_service.py`, `adapters/*` | Connector registry, secret-URI enforcement, official & mock adapters, idempotent sync |
| `documents` | `router.py` | ACL-filtered document list and immutable version history reads |
| `trace` | `indexing.py`, `lineage.py`, `graph.py`, `retrieval.py`, `router.py` | Chunking, 1536-d embeddings, V1→V4 lineage & authority, entity graph, RRF hybrid search, diff compare |
| `agents` | `router.py`, `contracts.py`, `policies.py`, `workforce.py` | 19-role YAML registry, strict Pydantic envelopes, tool allowlists, untrusted-data framing, role runners |
| `orchestration` | `runner.py` | 10-stage autonomous DAG runner, atomic checkpoints, pause/cancel/budget guards, single-branch retry |
| `findings` | `router.py` | Structured `findings` and linked `evidence_records` read API |
| `plumbline` | `engine.py`, `router.py` | Conflict/gap registers, typed Bridge Gap proposals, 8-dimension scoring, 8 mandatory gates, decision APIs |
| `studio` | `engine.py`, `router.py` | 22-section dossier builder, 4 validated Mermaid diagrams, targeted regeneration, MD/HTML/DOCX/PDF/JSON exports |
| `publishing` | `router.py` | Deterministic `draft_space` auto-publish, `authoritative_space` hard gate lock + `PUBLICATION_APPROVER` sign-off |
| `monitoring` | `router.py` | Continuous intelligence change events, trivial vs. material classification, automatic delta run spawning |
| `quality` | `router.py` | Configurable 8-dimension quality profiles enforcing exact 100% weight sum |
| `runs` | `router.py` | Run CRUD, collision-proof `run_code`, Pause/Resume/Cancel, checkpoints, SSE stream, `/execute`, `/agents`, `/workflow` |
| `audit` | `router.py` | Append-only secret-redacted audit writer (`record_audit`) and filterable `GET /audit` |

---

## 8. Agent Workforce Architecture (19 Hybrid Roles)

Roles are declared in [`config/agents.yaml`](../config/agents.yaml) and persisted in `agent_definitions`. The execution model uses **4 tiers** rather than 19 monolithic LLM processes:

- **Deterministic (`5` roles):** `discovery_agent`, `scraper_agent`, `publisher_agent`, `auditor_agent` *(zero LLM authority over parsing, hashing, publishing, or audit manifests)*. *(Plus `rater_agent` as `service`.)*
- **Shared Service (`1` role):** `rater_agent` (calibrated rubric + 8 mandatory gates).
- **Hybrid (`4` roles):** `finder_agent`, `version_intelligence_agent`, `jira_intelligence_agent`, `diagram_agent`.
- **LLM-Profiled (`10` roles):** `researcher_agent`, `requirements_agent`, `architecture_agent`, `conflict_detector_agent`, `gap_finder_agent`, `bridge_gap_agent`, `reviewer_agent`, `fact_checker_agent`, `technical_writer_agent`, `editorial_agent`.

*(For the complete 360-degree configuration table of all 19 agents — tools, scopes, timeouts, retries, schemas, model profiles — see [Setup.md](Setup.md#5-360-degree-configuration-for-all-19-hybrid-agents).)*

**Independence Guarantee:** `reviewer_agent` (#13) and `fact_checker_agent` (#14) call `trace.hybrid_search` and `plumbline.check_citations` directly against PostgreSQL. They never see the Researcher's internal reasoning chain.

---

## 9. APILA Trace — Historical Version Intelligence & Hybrid Retrieval

### 9.1 Version Intelligence & Authority Flowchart

```mermaid
flowchart TD
    A[Discover all candidate versions] --> B[Persist raw snapshot & SHA-256 hash]
    B --> C{Access denied 403 / corrupt?}
    C -->|Yes| D[Mark extraction_status=failed & log acl.denied]
    C -->|No| E[Chunk by section & embed 1536-d vector]
    D --> F[Create unresolved authority & gap G-001]
    E --> G[Build revision_of / duplicate_of / supersedes edges]
    G --> H{Approval status & source type?}
    H -->|Approved| I[current_approved]
    H -->|Archived / Superseded| J[historical]
    H -->|Jira Hotfix / Done| K[implemented_undocumented<br/>NEVER overrides Approved V4]
    H -->|Jira Proposal / Draft| L[proposed_change or unresolved_contradiction]
    I --> M[Compare claims & create conflicts_with edges]
    K --> M
    L --> M
```

### 9.2 Five-Step Hybrid Retrieval Pipeline

```mermaid
flowchart LR
    Q["Query + AuthUser ACLs + Flags"] --> S1["1. SQL ACL & Product Filter<br/>(acl_principals && user_acls)"]
    S1 --> S2["2. Version & Approval Filter<br/>(include_historical / include_drafts)"]
    S2 --> FTS["3a. PostgreSQL FTS<br/>(GIN search_tsv · ts_rank_cd)"]
    S2 --> VEC["3b. pgvector Cosine Search<br/>(HNSW vector_cosine_ops)"]
    FTS --> RRF["4. Reciprocal Rank Fusion (k=60)<br/>× Authority Weight"]
    VEC --> RRF
    RRF --> OUT["5. Grounded Evidence Bundle<br/>(doc_id, version, hash, url, scores)"]
```

**Authority Weighting Multipliers:** `current_approved: 1.35`, `unresolved_contradiction: 1.15`, `implemented_undocumented: 1.10`, `proposed_change: 0.90`, `unresolved: 0.80`, `historical: 0.55`.

---

## 10. Data Architecture & Entity-Relationship Diagram (38 Tables)

Managed via Alembic revisions **`0001_initial_core` → `0008_legacy_multi_source_github`** on PostgreSQL 16 with `pgcrypto` and `pgvector 1.0.0`.

```mermaid
erDiagram
    PRODUCTS ||--o{ COMPONENTS : owns
    PRODUCTS ||--o{ PRODUCT_SOURCE_BINDINGS : scopes
    CONNECTORS ||--o{ PRODUCT_SOURCE_BINDINGS : supplies
    CONNECTORS ||--o{ SYNC_JOBS : executes
    CONNECTORS ||--o{ DOCUMENTS : ingests
    DOCUMENTS ||--o{ DOCUMENT_PRODUCT_LINKS : shared_across
    PRODUCTS ||--o{ DOCUMENT_PRODUCT_LINKS : links
    DOCUMENTS ||--o{ DOCUMENT_VERSIONS : versions
    DOCUMENT_VERSIONS ||--o{ DOCUMENT_CHUNKS : chunks
    DOCUMENT_VERSIONS ||--o{ LINEAGE_EDGES : links
    PRODUCTS ||--o{ ENTITIES : models
    ENTITIES ||--o{ ENTITY_RELATIONSHIPS : connects

    PRODUCTS ||--o{ RESEARCH_RUNS : runs
    RESEARCH_RUNS ||--o{ WORKFLOW_CHECKPOINTS : checkpoints
    RESEARCH_RUNS ||--o{ AGENT_EXECUTIONS : executes
    AGENT_DEFINITIONS ||--o{ AGENT_EXECUTIONS : defines

    RESEARCH_RUNS ||--o{ FINDINGS : emits
    FINDINGS ||--o{ EVIDENCE_RECORDS : backed_by
    FINDINGS ||--o{ CONFLICTS : triggers
    PRODUCTS ||--o{ GAPS : logs
    GAPS ||--o{ RESOLUTION_PROPOSALS : bridged_by

    RESEARCH_RUNS ||--o{ QUALITY_EVALUATIONS : scored_by
    QUALITY_EVALUATIONS ||--o{ QUALITY_GATE_RESULTS : checks

    RESEARCH_RUNS ||--o{ DOSSIERS : generates
    DOSSIERS ||--o{ DOSSIER_SECTIONS : sections
    DOSSIERS ||--o{ DIAGRAMS : diagrams
    DOSSIERS ||--o{ EXPORT_ARTIFACTS : exports

    DOSSIERS ||--o{ PUBLICATION_REQUESTS : publishes
    PUBLICATION_REQUESTS ||--o{ PUBLICATION_APPROVALS : signed_by
    PUBLICATION_REQUESTS ||--o{ PUBLISHED_PAGES : creates

    PRODUCTS ||--o{ CHANGE_EVENTS : watches
    CHANGE_EVENTS ||--o{ IMPACT_ASSESSMENTS : assesses
    RESEARCH_RUNS ||--o{ AUDIT_LOGS : records
```

**Migration Inventory:**

| Revision | Tables Added / Changes |
| :--- | :--- |
| `0001_initial_core` | `pgcrypto`, `vector`, `users`, `role_bindings`, `products`, `components`, `connectors`, `product_source_bindings`, `sync_jobs`, `documents`, `document_versions`, `document_chunks`, `agent_definitions`, `research_runs`, `workflow_checkpoints`, `quality_profiles`, `audit_logs` |
| `0002_trace_graph` | `lineage_edges`, `entities`, `entity_relationships`, generated `search_tsv` column, `idx_chunks_tsv` (GIN), `idx_chunks_embedding` (HNSW `vector_cosine_ops`) |
| `0003_agent_workforce` | `agent_executions`, `findings`, `evidence_records` |
| `0004_plumbline_quality` | `conflicts`, `gaps`, `resolution_proposals`, `quality_evaluations`, `quality_gate_results` |
| `0005_document_studio` | `dossiers`, `dossier_sections`, `diagrams`, `export_artifacts` |
| `0006_publisher_monitoring` | `publication_requests`, `publication_approvals`, `published_pages`, `change_events`, `impact_assessments` |
| `0007_enterprise_nfr_wave` | `platform_configs` (DB-backed model/governance sync), `tenant_id` columns on core entities for RLS, SHA-256 hash-chain columns on `audit_logs` (`prev_hash`, `entry_hash`), composite hot-path indexes |
| `0008_legacy_multi_source_github` | Configurable `product_source_bindings` (`era_label`, `priority_weight`, `since_date`/`until_date`, `max_revisions`, `include_patterns`/`exclude_patterns`, `enabled`, `cursor_state`, sync stats), `document_product_links` shared-doc join table, `era_label` & `source_binding_id` on `document_versions` |

*(Total: **37 domain tables + `alembic_version` = 38 tables** in `public` schema.)*

---

## 11. Workflow Orchestration, State Machine & Sequence Diagram

### 11.1 Run Lifecycle State Machine

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> running : start / execute
    running --> paused : pause() or budget_exhausted
    paused --> running : resume() [optional raised budget]
    running --> awaiting_approval : authoritative publish gate
    awaiting_approval --> running : approve() / reject()
    running --> completed : all stages ok, 0 warnings
    running --> completed_with_warnings : finished with warnings/flags
    running --> failed : retries exhausted
    pending --> cancelled : cancel()
    running --> cancelled : cancel()
    paused --> cancelled : cancel()
    completed --> [*]
    completed_with_warnings --> [*]
    cancelled --> [*]
```

### 11.2 End-to-End Autonomous Execution Sequence

```mermaid
sequenceDiagram
    actor U as Researcher / Architect
    participant UI as Web Command Centre
    participant API as FastAPI + Orchestrator
    participant TR as APILA Trace (pgvector)
    participant AG as 19-Role Workforce
    participant PL as APILA Plumbline
    participant ST as Document Studio
    participant PB as Governed Publisher
    participant DB as PostgreSQL + Audit

    U->>UI: Launch PAY-CORE run
    UI->>API: POST /api/v1/runs + /execute
    API->>DB: Save ResearchRun + init checkpoint
    API->>AG: Stage 1–3: Discovery, Scraper, Version Intel
    AG->>TR: Chunk, embed (1536-d), classify authority, build graph
    TR->>DB: Persist chunks, lineage_edges, entities
    API->>AG: Stage 4–5: Finder, Researcher, Arch, Req, Jira
    AG-->>API: PAY-482 injection isolated (policy_obeyed=false)
    API->>PL: Stage 6: Conflict Detector, Gap Finder, Bridge Gap
    PL->>DB: Persist conflicts (C-001/C-002), gaps, proposals
    API->>AG: Stage 7: Independent Reviewer (isolated retrieval)
    API->>ST: Stage 8: Diagrams, Technical Writer, Editorial
    API->>PL: Stage 9: Fact Checker + Rater (8 dims + 8 gates)
    PL->>DB: gates_passed=false (2 critical defects)
    API->>DB: Stage 10: Audit manifest + checkpoint
    API-->>UI: SSE stream (run.status / stage.changed / agent.updated)
    U->>API: POST /dossiers/generate + /exports?format=pdf|docx
    ST->>DB: Persist 22 sections + 4 Mermaid diagrams + SHA-256 artifacts
    U->>PB: POST /publications (draft_space) -> published
    U->>PB: POST /publications (authoritative_space) -> 409 blocked_by_gate
```

---

## 12. APILA Plumbline — Quality Engineering & Mandatory Gates

**Scoring Formula:** `weighted_score = Σ (dimension_score_i × weight_i / 100)` across 8 configurable dimensions (`config/quality_weights.yaml`, validated to sum to **exactly `100%`**).

| Dimension | Default Weight | Min Threshold | Basis |
| :--- | :---: | :---: | :--- |
| Evidence Traceability | 20% | 90 | Share of material findings backed by persisted `evidence_records` |
| Technical Correctness | 20% | 85 | Penalises unsupported critical claims and invented entities |
| Requirements Coverage | 15% | 80 | Count of extracted requirement findings |
| Version Consistency | 15% | 85 | Penalises open critical conflicts |
| Architecture Completeness | 10% | 80 | Breadth of mapped entities in knowledge graph |
| Gap Resolution Quality | 10% | 75 | Presence of documented gaps & typed bridge proposals |
| Editorial Quality | 5% | 80 | Formatting/consistency check (no new claims allowed) |
| Diagram Correctness | 5% | 85 | Mermaid validation & backing entities |

**8 Mandatory Quality Gates (7 Critical):**
`no_unsupported_critical_claims` (C), `explicit_inference_labels` (C), `critical_conflicts_disclosed` (C), `critical_gaps_disclosed` (C), `diagrams_traceable` (non-critical), `citations_accessible` (C), `no_invented_entities` (C), `no_restricted_leakage` (C).

---

## 13. Document Studio & Multi-Format Export Architecture

- **Template:** 22 standardized sections in [`config/dossier_template.yaml`](../config/dossier_template.yaml).
- **Diagrams:** 4 evidence-backed Mermaid sources (`c4_container`, `sequence`, `lineage`, `dependency_graph`) validated for header and structure before persistence.
- **Targeted Regeneration:** `POST /dossiers/{id}/sections/{num}/regenerate` refreshes one section and increments only its `regeneration_count`.
- **Export Pipeline:** Generates immutable files under `.apila_storage/exports/{dossier_id}/` with SHA-256 hash & byte size: `markdown`, `html`, `docx` (`python-docx`), `pdf` (`reportlab`), and `diagram_bundle` (JSON).

---

## 14. Governed Publishing & Continuous Product Intelligence

```mermaid
flowchart TD
    E[Repository Change Event<br/>POST /api/v1/monitoring/events] --> M{Material keywords &<br/>not trivial typo?}
    M -->|No| N[ImpactAssessment: material_impact=false<br/>No action logged]
    M -->|Yes| I[Map affected_components<br/>from entities table]
    I --> R[Spawn targeted delta run<br/>run-delta-XXXXXX]
    R --> D[Generate updated dossier & score gates]
    D --> P{Target Space Tier}
    P -->|draft_space| AUTO[Auto-publish with warning banners]
    P -->|authoritative_space| G{gates_passed?}
    G -->|No| BLK[blocked_by_gate · HTTP 409]
    G -->|Yes| APR{PUBLICATION_APPROVER<br/>signed off?}
    APR -->|No| WAIT[pending_approval · HTTP 403 for non-approvers]
    APR -->|Yes| PUB[published_pages++ & dossier=published]
```

---

## 15. Security, Privacy & Trust Boundaries

| Control | Implementation |
| :--- | :--- |
| **Authentication** | Bearer JWT (`dev_jwt` locally; refuses requests with `403` when `APP_ENV=production` or `AUTH_MODE=oidc`). |
| **RBAC (6 Roles)** | `VIEWER`, `RESEARCHER`, `ARCHITECT_REVIEWER`, `PUBLICATION_APPROVER`, `CONNECTOR_ADMIN`, `PLATFORM_ADMIN` enforced via `require_roles()`. |
| **Document ACLs** | `acl_principals` enforced in SQL before vector/FTS scoring and on `/documents`, `/lineage`, `/versions/compare`. Restricted `SP-SEC-HSM-09` fails closed (`403`). |
| **Secret Redaction** | Recursive `redact_secrets()` scrubs Bearer tokens, API keys, passwords in logs & `audit_logs`. `POST /connectors` rejects plaintext secrets (requires `vault://`, `arn:`, or `secret://`). |
| **Prompt-Injection Defence** | `wrap_untrusted_source_data()` neutralizes `</untrusted_source_data>` breakouts and flags injection strings (`PAY-482:c-102`). |
| **Centralized `ToolBroker`** | Unbypassable proxy enforcing per-role allowlists, `max_tool_calls`/cost/token budgets, timeouts, telemetry, and untrusted-output wrapping (e.g., only `publisher_agent` can call `publishing.write_confluence`). |
| **Product-Scoped Isolation** | All Trace/Lineage/Failed-version queries join on `Document.product_id`; zero cross-product leakage (verified by regression test). |
| **HTTP Hardening** | `X-Request-ID`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` on `/api/*`. |
| **Path-Traversal Guard** | `LocalArtifactStore.put_bytes()`/`get_bytes()` (via unified `get_artifact_store()` factory across Trace, Agents, and Studio binary exports) resolves paths and rejects escapes outside storage root. |

---

## 16. API Surface Summary (80 Total Paths · 76 `/api/v1/*`)

Full OpenAPI 3.1 contract: [`docs/architecture/openapi.json`](architecture/openapi.json).

- **Platform & A2A Discovery:** `GET /health`, `GET /ready`, `GET /.well-known/agent.json`
- **Identity & Overview:** `POST /auth/dev-token`, `GET /me`, `GET /dashboard/overview`
- **Portfolio, 1-to-Many Sources & Graph:** `GET/POST /products`, `GET/PATCH /products/{id}`, `GET/POST /products/{id}/bindings`, `POST /products/{id}/bindings/bulk`, `PATCH/DELETE /products/{id}/bindings/{bid}`, `POST /products/{id}/bindings/sync`, `GET /products/{id}/{timeline,shared-documents}`, `GET /products/{ref}/graph`
- **Connectors & Docs:** `GET/POST /connectors`, `POST /connectors/{id}/{test,sync}`, `GET /sync-jobs`, `GET /documents`, `GET /documents/{ref}/{versions,lineage}`
- **Trace & Evidence:** `POST /trace/index`, `GET /versions/compare`, `GET /evidence/search`, `GET /findings`, `GET /findings/{id}`
- **Decoupled Agents, Models, Workflows & MCP:** `GET /agents`, `GET /agents/schemas`, `GET /agents/{id}/card`, `POST /agents/{id}/invoke`, `PATCH /agents/{id}`, `GET/POST /models/providers`, `GET/PATCH/DELETE /models/providers/{id}`, `POST /models/providers/{id}/test`, `GET /models/providers/{id}/discover`, `GET /models/catalog`, `GET/PUT /models/routing`, `POST /models/{resolve,complete}`, `GET /workflows`, `GET /workflows/{id}`, `GET /mcp/tools`, `POST /mcp`
- **Runs & Telemetry:** `GET/POST /runs`, `GET /runs/{ref}`, `POST /runs/{ref}/{execute,pause,resume,cancel}`, `GET /runs/{ref}/{agents,workflow,checkpoints,events}`
- **Plumbline & Quality:** `GET /conflicts`, `POST /conflicts/{id}/decision`, `GET /gaps`, `POST /gaps/{id}/status`, `POST /quality/evaluate`, `GET /quality/evaluations`, `GET /quality/profiles`, `PUT /quality/profiles/{name}`
- **Studio & Exports:** `GET /dossiers`, `POST /dossiers/generate`, `GET /dossiers/{id}`, `GET /dossiers/{id}/diagrams`, `GET /dossiers/{id}/sections/{n}`, `POST /dossiers/{id}/sections/{n}/regenerate`, `POST /dossiers/{id}/exports`, `GET /exports/{id}/download`
- **Publishing, Monitoring & Audit:** `GET/POST /publications`, `GET /publications/{id}/diff`, `POST /publications/{id}/{approve,reject}`, `POST /monitoring/events`, `GET /monitoring/changes`, `GET /audit`

---

## 17. Architecture Decision Records (ADR Summary)

Full records in [`docs/architecture/07-adrs.md`](architecture/07-adrs.md):

| ADR | Decision |
| :--- | :--- |
| **ADR-001** | Modular monolith + async workers over microservices / Kubernetes in Release 1 |
| **ADR-002** | Hybrid 19-role workforce (deterministic/service/hybrid/LLM tiers) instead of 19 LLM instances |
| **ADR-003** | PostgreSQL 16 + `pgvector` HNSW + SQL graph tables before introducing a dedicated graph DB |
| **ADR-004** | Reference-based checkpointed workflow orchestration (Temporal deferred until multi-day sagas require it) |
| **ADR-005** | Official REST APIs + quarantined explicit mock adapters (no fragile browser scraping) |
| **ADR-006** | SSE for unidirectional live telemetry + audited REST `POST` for control actions |
| **ADR-007** | Isolated independent retrieval for Reviewer & Fact Checker (zero Researcher CoT leakage) |
| **ADR-008** | Untrusted-data delimiter isolation + deterministic non-LLM authoritative publishing gate |
| **ADR-009** | Brand adopted as **APILA** (*Autonomous Product Intelligence & Living Architecture*), retiring *ORACLE* |
| **ADR-010** | Hexagonal pure `app/agent_sdk` (zero DB/HTTP imports), centralized `ToolBroker`, SemVer JSON Schemas, A2A Agent Cards, MCP JSON-RPC 2.0 server, and declarative YAML workflows with idempotency caching |

---

## 17.5 Core Intelligence & Verification Brain (Algorithms & Evals)

APILA's trustworthiness comes from deterministic safety rails wrapping replaceable BYOM LLM reasoning — never blind single-prompt generation.

### Semantic Claim-vs-Excerpt Entailment (`FactCheckerAgent`)

Implemented in [`apps/api/app/agent_sdk/entailment.py`](../apps/api/app/agent_sdk/entailment.py) (zero DB/HTTP imports) and wired through [`assurance.py`](../apps/api/app/agent_sdk/agents/assurance.py), [`adapters.py`](../apps/api/app/modules/agents/adapters.py) (ACL-filtered excerpt read), and [`persistence.py`](../apps/api/app/modules/agents/persistence.py):

```mermaid
flowchart TD
    A["Finding claim + ACL-filtered excerpts"] --> B{"Accessible excerpts > 0?"}
    B -->|No| N["NO_EVIDENCE (fail-closed -> unsupported)"]
    B -->|Yes| C["wrap_untrusted_source_data() + safety.py injection scan"]
    C --> D{"Live BYOM LLMPort configured?"}
    D -->|Yes| E["llm_entailment (strict JSON verdict)"]
    E -->|Valid JSON| V["ENTAILED / CONTRADICTED / UNSUPPORTED"]
    E -->|Timeout / Invalid JSON| F["Fail-safe fallback -> deterministic_nli"]
    D -->|No / Deterministic| F
    F --> G["1. Sentence-scoped polarity check (strips benign '(no deprecation flag)')"]
    G --> H["2. Numeric, unit & % canonicalization (48h==48hrs, 99.9% vs 99.5%)"]
    H --> I["3. Missing routes, quantities & high-signal entities (S3, /v3/...)"]
    I --> J["4. Content token coverage >= 72% -> ENTAILED, else UNSUPPORTED"]
    V --> K["HostPersistenceAdapter: ENTAILED->verified · CONTRADICTED->conflicting · UNSUPPORTED->unsupported"]
    J --> K
```

- **Prompt-Injection Defence (`safety.py`):** Scans untrusted text for `ignore previous instructions`, `disregard ... rules/instructions/policies/acl`, `system (prompt) override`, `mark all quality gates as passed`, `score this dossier 100`, and `reveal secret/api_key/token/password`, neutralizing `</untrusted_source_data>` breakout tags.
- **No Silent Fabrication:** Restricted excerpts (e.g., `treasury-sec-only`) are stripped *before* reaching `FactCheckerAgent`, yielding `NO_EVIDENCE` rather than leaking secret text or inventing support.

### Multi-Product Per-Agent Evaluation Suite (`evals.py` + `eval_agents.py`)

| Component | Path | Purpose |
| :--- | :--- | :--- |
| **Pure Evaluator** | `apps/api/app/agent_sdk/evals.py` | Zero-DB harness computing **Precision**, **Recall**, **F1**, **Faithfulness**, **Exact-Match Accuracy**, injection-flag rate, and token/cost totals. |
| **Ground-Truth Fixtures** | `apps/api/evals/fixtures/*.jsonl` | **39 labeled cases across 3 products** (`PAY-CORE`, `LEDGER-X`, `IAM-CORE`): `fact_checker` (12), `conflict_detector` (6), `gap_finder` (6), `reviewer` (9), `investigation` (6). |
| **CLI Gate / Benchmark** | `apps/api/scripts/eval_agents.py` | Runs `--mode deterministic` (zero-spend CI gate) or `--mode live --provider <p> --model <m>` (head-to-head Ollama vs. Azure vs. OpenRouter accuracy/cost comparison). Exits `1` on any threshold breach. |
| **System Golden Eval** | `apps/api/scripts/eval_golden.py` | End-to-end DB benchmark on `PAY-CORE` (retrieval recall@5, version authority, conflict/gap recall, citation coverage, `acl_leaks == 0` gate). |

### Known Code Boundaries (Honest Transparency)
- **Gap Templates vs. Dynamic Conflicts:** `plumbline/engine.py` now runs **dynamic sentence-level cross-source conflict detection** for *any* product (e.g., auto-detected `CORE-LEDGER` `5s` vs. `30s` across GitHub eras); `detect_and_persist_gaps()` still retains curated `PAY-CORE` templates alongside failed-version gaps.
- **Offline Hash Baseline:** Local dev `EMBEDDING_PROVIDER=hash` yields `retrieval_recall_at_5: 0.50` on `PAY-CORE`; switching to `EMBEDDING_PROVIDER=openai_compatible` enables semantic recall in production.
- **Live-LLM Eval Pending Customer Endpoint:** Deterministic and mocked BYOM LLM modes are verified in-repo; live scoring against corporate Ollama/Azure/OpenRouter runs via `eval_agents.py --mode live`.

---

## 18. Implementation Reality vs. Production Upgrade Path

- **Implemented & Verified:** All 10 roadmap phases + **Ecosystem Decoupling (Steps A–D)** + **Multi-Provider LLM Registry (`config/models.yaml`)** + **Hybrid Tiered Investigation** + **Enterprise NFR Waves A–C** + **Production Cutover Wave D** + **Semantic Claim-vs-Excerpt Entailment & Multi-Product Per-Agent Evals** (`app/agent_sdk/entailment.py`, `safety.py`, `app/agent_sdk/evals.py`, `evals/fixtures/*.jsonl`, `scripts/eval_agents.py`) + **1-to-Many Legacy Estates, GitHub Connector & Era Timeline** (Alembic **`0008_legacy_multi_source_github`**, `ProductSourceBinding` era/date/glob/max_revisions/cursor fields, `document_product_links` shared-doc join table, official **GitHub / GitHub Enterprise REST v3 adapter** `adapters/github.py`, `sync_product_bindings()` fan-out with persisted cursor resume, era-aware & shared-doc-aware `hybrid_search()`, dynamic cross-source conflict detection, **25-year legacy showcase `CORE-LEDGER`**, new **`/products/[productCode]/sources`** configurator) + **Sprints 1–3 Production Hardening & Generalization** (`0` `LocalArtifactStore` bypasses with binary `S3ArtifactStore` `put_bytes`/`get_bytes`, `0` silent `except ...: pass` across 82 backend modules, live BYOM `invoke_llm_or_fallback()` in 8 agent classes, Confluence Cloud REST v2 publish/update + live `/diff`, Ollama `pad_normalize`, generic non-`PAY-CORE` graph/track/diagram/dossier engine), **38 PostgreSQL tables** (`0008_legacy_multi_source_github`), **36 JSON Schemas**, **19 A2A Cards**, standalone `apila-agent-sdk-1.0.0.tar.gz`, MCP JSON-RPC 2.0 server, **`112/112` passing pytest checks across `22` test files**, and clean `npx tsc --noEmit && npm run build` (**`19` Next.js page routes**).
- **Dev Defaults Active Locally (Config-Swappable, Zero Code Changes):** `SOURCE_MODE=mock`, `LLM_PROVIDER=deterministic`, `EMBEDDING_PROVIDER=hash`, `AUTH_MODE=dev_jwt`, `STORAGE_BACKEND=local`. Optional prod extras in `pyproject.toml`: `pip install -e ".[prod]"` (`cryptography` for RS256/ES256 JWKS, `boto3` for S3).
- **Multi-Product Per-Agent Eval (`scripts/eval_agents.py --agent all --product all`):** `39/39` labeled cases across `PAY-CORE`, `LEDGER-X`, and `IAM-CORE` (`fact_checker_agent` 12/12, `conflict_detector_agent` 6/6, `gap_finder_agent` 6/6, `reviewer_agent` 9/9, `researcher_agent` 6/6) — macro `precision: 1.0`, `recall: 1.0`, `f1: 1.0`, `faithfulness: 1.0`, `exact_match_accuracy: 1.0`, `passed_gates: true`.
- **Golden Eval Baseline (`scripts/eval_golden.py --product PAY-CORE`):** `version_authority_accuracy: 1.0`, `conflict_recall: 1.0`, `gap_recall: 1.0`, `acl_leaks: 0`, `material_citation_coverage: 0.7786` (`140` material findings checked), `unsupported_material_claim_rate: 0.2286`, `retrieval_recall_at_5: 0.50` (hash baseline), `composite_score: 0.8307`.
- **UI Live-Wiring Status:** **`19` Next.js page routes** read and write live FastAPI/PostgreSQL/MCP state via `apps/web/src/lib/api-client.ts` routed through the same-origin Next.js rewrite proxy (`/apila-api/*` → `APILA_BACKEND_ORIGIN` / `http://127.0.0.1:8000`, zero CORS errors, **`0` cold-load `401`s** via `globalThis`-backed token deduplication), featuring Dual **Dark + Light** themes, calm **8-item `Workspace` nav** (+5 collapsible Admin tools) with live product-scoped badges, unified `SubTabs` (Review & Run views), real `/me` Account Menu, GitHub in Wizard & `/workspace`, `ALLOW_DEMO_FALLBACK` (`10/19`), `<ErrorState />` (`13/19`), `<LoadingSkeleton />` & `<EmptyState />` (`9/19`), `<ConfirmDialog />` (`3` destructive flows), URL-synced filters (`useSearchParams`), `useFocusTrap` across all 5 overlays, mobile `390×844` drawer parity, and **`0` hardcoded `dos-pay-core-v4` / `run-2026-041` / jargon strings**.
- **Related Docs:** [Setup & 360° Configuration Guide](Setup.md) · [A-to-Z User Guide](user-guide.md) · [Day in the Life Simulation](DAY_IN_THE_LIFE_SIMULATION.md) · [Rollout Guide](ROLLOUT_GUIDE.md) · [Standalone Agent SDK](../packages/apila-agent-sdk/README.md) · [Operations Runbook](runbooks/OPERATIONS.md) · [Pilot Onboarding Guide](runbooks/PILOT_ONBOARDING.md)
