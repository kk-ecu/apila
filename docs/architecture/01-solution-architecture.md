# APILA — Solution Architecture

**Platform:** **APILA** (*Autonomous Product Intelligence & Living Architecture*)  
**Phase:** 1 — Architecture & Foundation  
**Status:** Proposed for review  
**Related:** [ARCHITECTURE_BLUEPRINT.md](../ARCHITECTURE_BLUEPRINT.md)

---

## 1. Architectural Strategy & Guiding Principles

APILA is built as a **modular monolith plus asynchronous worker processes** for Release 1. It deliberately avoids Kubernetes, microservices, a dedicated graph database, or 19 independently deployed LLM services until real scale or operational patterns demand them.

| Principle | Concrete Architectural Realisation |
| :--- | :--- |
| **Modular monolith first** | One FastAPI application organised into cohesive domain modules with strict internal boundaries (no cross-module direct SQL mutations; communicate via service interfaces). |
| **Hybrid agent workforce** | 19 logical roles implemented across deterministic workers (parsing, hashing, diffing, link checks), LLM-backed reasoning agents (research, conflict, review, drafting), and shared domain services (scoring, policy, persistence). |
| **Evidence before prose** | All agents read and write structured records in PostgreSQL (`findings`, `evidence_records`, `conflicts`, `gaps`) — never raw chat paragraphs treated as ground truth. |
| **Temporal & authority-aware truth** | Every document carries revision lineage, approval status, ownership, and effective date. Newer timestamps never silently override approved specifications. |
| **Untrusted data isolation** | All text ingested from Confluence, Jira, SharePoint, or uploads is wrapped as untrusted data with explicit delimiters and stripped/isolated before entering LLM prompts. |
| **Independent verification** | Reviewer and Fact Checker execute separate retrieval queries against the evidence store using distinct system policies and cannot simply approve Researcher output. |
| **Permission-aware retrieval** | Source ACL metadata is preserved on ingestion and enforced at query time, dossier generation time, and publication time. |
| **Human-governed authority** | Research, analysis, review, and draft creation run autonomously; authoritative publication to Confluence requires explicit human approval and RBAC checks. |

---

## 2. C4 System Context Diagram

```mermaid
flowchart TB
    subgraph USERS["Enterprise Users"]
        PO["Product Owners\n(Configure runs, review gaps, approve publishing)"]
        ARCH["Principal & Solution Architects\n(Inspect lineage, validate dossiers, resolve conflicts)"]
        ENG["Engineering Teams\n(Consume architecture, APIs, ADRs, drift alerts)"]
        ADMIN["Platform & Security Admins\n(Manage connectors, RBAC, policies, audit logs)"]
    end

    APILA["APILA Platform\nAutonomous Product Intelligence &\nLiving Architecture"]

    subgraph SOURCES["Enterprise Source Systems"]
        CONF["Atlassian Confluence\n(REST API v2 — read + governed publish)"]
        JIRA["Atlassian Jira\n(REST API v3 — read epics, stories, changelogs)"]
        SP["Microsoft SharePoint\n(Graph API — read sites, drives, versions)"]
        FILES["Approved Files & Internal APIs\n(Uploads, OpenAPI specs, approved docs)"]
    end

    subgraph ENTERPRISE["Enterprise Platform Services"]
        IDP["Enterprise OIDC / SSO\n(Entra ID / Okta)"]
        LLM["Approved LLM Gateway\n(Enterprise endpoint, zero-retention policy)"]
        SEC["Secrets Manager\n(Vault / Cloud Secret Manager)"]
        OTEL["Observability Stack\n(OpenTelemetry Collector)"]
    end

    PO --> APILA
    ARCH --> APILA
    ENG --> APILA
    ADMIN --> APILA

    APILA <--> CONF
    APILA --> JIRA
    APILA --> SP
    APILA --> FILES

    APILA --> IDP
    APILA --> LLM
    APILA --> SEC
    APILA --> OTEL
```

---

## 3. C4 Container Diagram

```mermaid
flowchart TB
    USER["Enterprise User\n(Browser)"]

    subgraph APILA_BOUNDARY["APILA Deployment Boundary (Modular Monolith + Async Workers)"]
        WEB["Web Command Centre\n(Next.js, React, TypeScript,\nshadcn/ui, React Flow, Recharts)"]
        API["Application API\n(Python FastAPI)\nAuth, REST, SSE Live Telemetry"]
        WORKER_ORCH["Workflow Worker\n(LangGraph Orchestrator)\nPlans, checkpoints, routes, retries"]
        WORKER_IO["Ingestion & Doc Worker\n(Docling, PyMuPDF, python-docx,\nPlaywright, Mermaid/PlantUML)"]
        REDIS[("Redis\nJob Queue, Pub/Sub,\nRate Limits & Run Locks")]
        PG[("PostgreSQL + pgvector\nStructured Entities, Lineage,\nEvidence Graph, Checkpoints, Vectors")]
        OBJ[("S3-Compatible Object Storage\nRaw Source Snapshots, Extracted JSON,\nRendered Diagrams, PDF/DOCX/HTML")]
    end

    CONF["Confluence REST v2"]
    JIRA["Jira REST v3"]
    SP["MS Graph / SharePoint"]
    LLM["Approved LLM Gateway"]
    OIDC["Enterprise OIDC"]

    USER -->|"HTTPS"| WEB
    WEB -->|"REST + SSE (JWT/Session)"| API
    API -->|"Enqueue jobs / subscribe events"| REDIS
    API -->|"Read / Write state"| PG
    API -->|"Signed asset download"| OBJ
    API -->|"Validate identity"| OIDC

    REDIS --> WORKER_ORCH
    REDIS --> WORKER_IO

    WORKER_ORCH <-->|"Checkpoints, findings, edges"| PG
    WORKER_ORCH <-->|"Publish live events"| REDIS
    WORKER_ORCH -->|"Policy-scoped calls"| LLM

    WORKER_IO -->|"Sync & attachments"| CONF
    WORKER_IO -->|"Projects, issues, changelogs"| JIRA
    WORKER_IO -->|"Drives, files, versions"| SP
    WORKER_IO -->|"Store raw & rendered artifacts"| OBJ
    WORKER_IO -->|"Write chunks, metadata, hashes"| PG

    WORKER_ORCH -->|"Governed draft/approved publish"| CONF
```

---

## 4. Internal Module Architecture (Modular Monolith Boundaries)

Inside `apps/api/app/modules/`, each domain owns its models, repositories, schemas, and service interfaces. Cross-module communication happens only through typed service methods or domain events.

| Module | Core Responsibility | Owns Tables |
| :--- | :--- | :--- |
| `identity` | OIDC authentication, JWT/session validation, RBAC, ACL intersection checks | `users`, `roles`, `role_bindings`, `api_audit_events` |
| `products` | Product portfolio, components, ownership, repository scope bindings | `products`, `components`, `product_source_bindings` |
| `connectors` | Connector registry, encrypted secret references, official API adapters, mock dev adapters, rate limiting, incremental sync cursors | `connectors`, `sync_jobs`, `sync_cursors` |
| `ingestion` | Downloading, content extraction (Docling/PyMuPDF/docx), normalisation, content hashing, chunking, embedding generation | `documents`, `document_versions`, `document_chunks`, `attachments` |
| `trace` *(Version & Evidence Engine)* | Duplicate detection, version lineage, authority classification, relational knowledge graph, hybrid retrieval (keyword + pgvector + metadata + authority + ACL) | `lineage_edges`, `entities`, `entity_relationships`, `evidence_records`, `findings` |
| `orchestration` | Research run lifecycle, LangGraph execution wrapper, checkpoints, Start/Pause/Resume/Cancel, cost budgets, dead-letter recovery | `research_runs`, `workflow_checkpoints`, `agent_executions`, `run_events` |
| `agents` | Configurable 19-role agent registry, prompt templates, tool allowlists, Pydantic input/output contracts, untrusted-data framing | `agent_definitions`, `agent_tool_policies` |
| `plumbline` *(Quality & Gap Engine)* | Conflict register, gap register, resolution proposals, 8-dimension scoring, mandatory quality gates, independent verification runners | `conflicts`, `gaps`, `resolution_proposals`, `quality_evaluations`, `quality_gate_results` |
| `studio` | 22-section dossier builder, section-level regeneration, Mermaid/PlantUML diagram rendering, HTML/PDF/DOCX/Markdown exports | `dossiers`, `dossier_sections`, `diagrams`, `export_artifacts` |
| `publishing` | Draft space auto-publish, authoritative approval workflows, Confluence page mapping, diff preview, rollback records | `publication_requests`, `publication_approvals`, `published_pages` |
| `monitoring` | Continuous Product Intelligence change triggers, impact mapping, targeted delta runs, owner notifications | `change_events`, `impact_assessments`, `notifications` |
| `audit` | Immutable append-only audit trail for runs, agent actions, evidence access, policy violations, and publications | `audit_logs` |

---

## 5. Hybrid Retrieval Pipeline (`APILA Trace`)

Every agent retrieval request passes through a single permission-aware, version-aware service rather than querying `pgvector` directly:

```mermaid
flowchart LR
    Q["Agent Retrieval Query\n(product_id, query, user_acl, mode)"] --> ACL["1. ACL & Scope Filter\n(Product + User Permissions)"]
    ACL --> VER["2. Version & Authority Filter\n(Current / Historical / Include Drafts)"]
    VER --> HYB["3. Parallel Candidate Fetch"]
    HYB --> KW["PostgreSQL Full-Text\n(tsvector / BM25-style rank)"]
    HYB --> VEC["pgvector Cosine Search\n(HNSW index)"]
    HYB --> GRAPH["Lineage & Entity Expansion\n(1-2 hop SQL CTE)"]
    KW --> RRF["4. Reciprocal Rank Fusion\n+ Authority Weighting"]
    VEC --> RRF
    GRAPH --> RRF
    RRF --> OUT["5. Grounded Evidence Bundle\n(with doc_id, version, hash, url, status)"]
```

**Why this prevents RAG failures:**
- A superseded V1 page cannot silently outrank an approved V4 specification solely because it has slightly higher vector similarity.
- Conflicting passages are returned **together** tagged with `status` and `effective_date` so downstream conflict detection can inspect both sides.
- Restricted SharePoint files never enter prompts or outputs for users lacking read permissions.

---

## 6. Deployment Topology

### Local Development (`docker compose`)
- `web` (Next.js dev server, port 3000)
- `api` (FastAPI + uvicorn reload, port 8000)
- `worker-orchestrator` (Python LangGraph worker)
- `worker-io` (Python extraction + Playwright/Mermaid worker)
- `postgres` (`pgvector/pgvector:pg16`, port 5432)
- `redis` (`redis:7-alpine`, port 6379)
- `minio` (S3-compatible object storage, ports 9000/9001)
- Optional: `plantuml` server container for PlantUML SVG rendering

### Enterprise Production (Single-Region Reference)
- Stateless `web` and `api` containers behind TLS ingress / enterprise reverse proxy.
- Horizontally scalable `worker-orchestrator` and `worker-io` pools (separating memory-heavy Docling/Playwright tasks from latency-sensitive orchestration).
- Managed PostgreSQL 16+ with `pgvector` and automated point-in-time recovery.
- Managed Redis with persistence enabled for queue reliability.
- Private S3/Blob bucket with encryption at rest, versioning, and lifecycle retention rules.
- External Secret Manager + Enterprise OIDC + OpenTelemetry Collector.

---

## 7. Security & Trust Boundaries

| Boundary | Threat | Mitigation |
| :--- | :--- | :--- |
| **External Sources → Ingestion** | Malicious prompt injection inside Confluence pages, Jira comments, or PDFs | Strict content sanitisation; retrieved text passed strictly inside delimited untrusted-data blocks; tool execution governed by deterministic allowlists — LLM output never triggers raw shell, arbitrary HTTP, or unapproved writes. |
| **API → Knowledge Store** | Cross-user data leakage (restricted SharePoint doc surfaced to unauthorised reader) | Source ACL tags synced and stored per document; intersection check enforced inside retrieval, dossier preview, export download, and publish approval. |
| **Connectors → Credentials** | Leaked API tokens in logs, DB dumps, or UI responses | DB stores only secret-manager URI references (or encrypted envelope keys in dev); structured logger automatically redacts secret patterns; credentials never returned from API endpoints. |
| **Publisher → Confluence** | Autonomous overwrite of approved authoritative enterprise page | Hard policy boundary: autonomous publishing targets designated draft spaces only. Promotion to authoritative pages requires an approved `publication_requests` record from an authorised role (`APPROVER` / `ARCH_OWNER`). |
| **Agent → LLM Gateway** | Excessive spend or runaway rework loops | Per-run token/cost budgets, per-agent step timeouts, max rework loop cap (default: 2), circuit breaker on consecutive LLM failures. |

---

## 8. Integration Constraints & Mock-First Rule

1. **Confluence REST API v2:** Primary source for spaces, pages, revisions, attachments, labels, and governed publishing. Note: v2 separates certain legacy endpoints (e.g., search/CQL may require v1 fallback inside the adapter behind the unified `ConfluenceConnector` interface).
2. **Jira REST API v3:** Cursor-based pagination for issues, comments, links, status transitions, and changelogs; respect Atlassian rate limits (`429 Retry-After`).
3. **Microsoft Graph (SharePoint):** Delta queries for incremental sync, version history via drive item versions API, and ACL extraction via permissions endpoints (`Sites.Selected` recommended over broad tenant permissions).
4. **Development Mock Adapters:** When live credentials are absent, APILA runs full-fidelity mock connectors seeded with realistic enterprise scenarios (multi-version conflicts, missing specs, contradictory Jira tickets, restricted files). Every UI badge, API response, and dossier manifest **explicitly marks `source_mode: "mock"`** — mock data is never presented as live data.
