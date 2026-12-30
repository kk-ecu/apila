# APILA — Application API Specification (FastAPI)

**Platform:** **APILA** (*Autonomous Product Intelligence & Living Architecture*)  
**Base URL:** `/api/v1`  
**Contract Source of Truth:** FastAPI OpenAPI 3.1 schema (auto-generated at `/openapi.json`, synced to TypeScript types in `apps/web`).  
**Authentication:** Bearer JWT (Enterprise OIDC/SSO). Every endpoint enforces RBAC and product-scoped ACLs.

---

## 1. Common Conventions

- **Pagination:** Cursor- or offset-based (`?limit=50&cursor=...`), returning `{ items, next_cursor, total }`.
- **Source transparency:** Responses containing repository data always include `source_mode: "live" | "mock" | "mixed"` so mock dev data is never misrepresented as live.
- **Error envelope:**
  ```json
  {
    "error": {
      "code": "CONFLICT_RESOLUTION_REQUIRED",
      "message": "Cannot promote dossier while critical conflict C-002 is unacknowledged.",
      "request_id": "req_...",
      "details": {}
    }
  }
  ```
- **Idempotency:** `Idempotency-Key` header supported on `POST /runs`, `POST /connectors/{id}/sync`, and `POST /publications`.

---

## 2. Endpoint Catalogue

### 2.1 Identity & Overview
| Method | Path | Role Required | Purpose |
| :---: | :--- | :--- | :--- |
| `GET` | `/me` | Authenticated | Current user profile, roles, ACL groups |
| `GET` | `/dashboard/overview` | `VIEWER` | Live executive KPIs (active runs, indexed docs, open gaps, critical conflicts, completed dossiers, connector health, cost & duration) |

### 2.2 Products & Components
| Method | Path | Role Required | Purpose |
| :---: | :--- | :--- | :--- |
| `GET` | `/products` | `VIEWER` | List products with latest dossier score, open gaps/conflicts, run status |
| `POST` | `/products` | `RESEARCHER` | Register a product and metadata |
| `GET` | `/products/{product_id}` | `VIEWER` | Product detail, components, source bindings, latest runs |
| `PATCH` | `/products/{product_id}` | `RESEARCHER` | Update ownership, description, status |
| `GET` | `/products/{product_id}/components` | `VIEWER` | List components and lifecycle status |
| `POST` | `/products/{product_id}/bindings` | `CONNECTOR_ADMIN` | Bind a Confluence space, Jira project, or SharePoint site/folder |
| `GET` | `/products/{product_id}/graph` | `VIEWER` | Relational knowledge graph neighbourhood (entities + edges + evidence counts) |

### 2.3 Connectors & Sync
| Method | Path | Role Required | Purpose |
| :---: | :--- | :--- | :--- |
| `GET` | `/connectors` | `VIEWER` | List connectors, health, `is_mock`, rate limits *(never returns secrets)* |
| `POST` | `/connectors` | `CONNECTOR_ADMIN` | Register connector (accepts `secret_ref` only) |
| `PATCH` | `/connectors/{connector_id}` | `CONNECTOR_ADMIN` | Update allowlist config, rate limits, status |
| `POST` | `/connectors/{connector_id}/test` | `CONNECTOR_ADMIN` | Execute live/mock connection test |
| `POST` | `/connectors/{connector_id}/sync` | `RESEARCHER` | Trigger `full` or `incremental` sync job |
| `GET` | `/sync-jobs` | `VIEWER` | List sync history, scanned/changed counts, errors |

### 2.4 Repositories, Documents & Version Lineage (`APILA Trace`)
| Method | Path | Role Required | Purpose |
| :---: | :--- | :--- | :--- |
| `GET` | `/documents` | `VIEWER` | Search/filter indexed documents (ACL-filtered) |
| `GET` | `/documents/{document_id}` | `VIEWER` | Document metadata + version timeline |
| `GET` | `/documents/{document_id}/versions` | `VIEWER` | Full revision list with `authority_class`, hashes, and extraction status |
| `GET` | `/versions/compare?left={v1}&right={v2}` | `VIEWER` | Structured semantic + text diff, metadata changes, authority explanation |
| `GET` | `/documents/{document_id}/lineage` | `VIEWER` | Lineage edges (`supersedes`, `duplicate_of`, `implements`, `conflicts_with`) |
| `POST` | `/uploads` | `RESEARCHER` | Upload approved PDF/DOCX/MD/OpenAPI file for ingestion |

### 2.5 Research Runs & Live Workflow Control
| Method | Path | Role Required | Purpose |
| :---: | :--- | :--- | :--- |
| `GET` | `/runs` | `VIEWER` | List research runs with status, stage, cost, warnings |
| `POST` | `/runs` | `RESEARCHER` | Create & start a run (`product_id`, `operating_mode`, `scope_config`, budgets) |
| `GET` | `/runs/{run_id}` | `VIEWER` | Run detail, current stage, cost/token burn, quality summary |
| `POST` | `/runs/{run_id}/pause` | `RESEARCHER` | Request cooperative pause at next checkpoint |
| `POST` | `/runs/{run_id}/resume` | `RESEARCHER` | Resume paused or failed run from checkpoint (optionally raising budget) |
| `POST` | `/runs/{run_id}/cancel` | `RESEARCHER` | Cooperatively cancel run |
| `GET` | `/runs/{run_id}/workflow` | `VIEWER` | Node/edge graph state for React Flow canvas |
| `GET` | `/runs/{run_id}/agents` | `VIEWER` | Per-agent executions, tool calls, retries, latency, tokens, cost, handoffs |
| `GET` | `/runs/{run_id}/checkpoints` | `VIEWER` | Stage checkpoint history |
| `GET` | `/runs/{run_id}/events` | `VIEWER` | **Server-Sent Events (SSE)** live stream of node transitions, agent actions, findings, warnings, cost updates |

### 2.6 Evidence, Findings, Conflicts & Gaps (`APILA Trace` + `Plumbline`)
| Method | Path | Role Required | Purpose |
| :---: | :--- | :--- | :--- |
| `GET` | `/findings` | `VIEWER` | Filter by product, run, category, `evidence_status`, `review_status`, `validity` |
| `GET` | `/findings/{finding_id}` | `VIEWER` | Finding detail + linked evidence passages, source URLs, contradictions, reviewer notes |
| `GET` | `/evidence/search` | `VIEWER` | ACL-aware, version-aware hybrid retrieval test/explorer endpoint |
| `GET` | `/conflicts` | `VIEWER` | List conflicts with severity, both sides (`finding_a`, `finding_b`), status |
| `POST` | `/conflicts/{conflict_id}/decision` | `ARCHITECT_REVIEWER` | Acknowledge, resolve (with rationale), or escalate conflict |
| `GET` | `/gaps` | `VIEWER` | List gaps with category, severity, impact, missing evidence, resolution proposals |
| `POST` | `/gaps/{gap_id}/status` | `ARCHITECT_REVIEWER` | Accept, close, or mark `wont_fix` with rationale |

### 2.7 Quality Dashboard
| Method | Path | Role Required | Purpose |
| :---: | :--- | :--- | :--- |
| `GET` | `/quality/evaluations` | `VIEWER` | List evaluations across dossiers |
| `GET` | `/quality/evaluations/{id}` | `VIEWER` | 8-dimension scores, weights snapshot, mandatory gate checks, defects, limitations |
| `GET` | `/quality/profiles` | `VIEWER` | Configurable scoring weights and minimum thresholds |
| `PUT` | `/quality/profiles/{name}` | `PLATFORM_ADMIN` | Update quality profile weights/thresholds |

### 2.8 Document Studio & Exports
| Method | Path | Role Required | Purpose |
| :---: | :--- | :--- | :--- |
| `GET` | `/dossiers` | `VIEWER` | List generated product dossiers |
| `GET` | `/dossiers/{dossier_id}` | `VIEWER` | Dossier metadata, TOC, evidence manifest, latest quality score |
| `GET` | `/dossiers/{dossier_id}/sections/{num}` | `VIEWER` | Section markdown, cited finding IDs, inline evidence anchors |
| `POST` | `/dossiers/{dossier_id}/sections/{num}/regenerate` | `RESEARCHER` | Targeted regeneration of a single section (does not re-run whole dossier) |
| `GET` | `/dossiers/{dossier_id}/diagrams` | `VIEWER` | List diagrams with Mermaid/PlantUML source and SVG download URL |
| `POST` | `/dossiers/{dossier_id}/exports` | `VIEWER` | Generate export (`html`, `pdf`, `docx`, `markdown`, `diagram_bundle`) |
| `GET` | `/exports/{export_id}/download` | `VIEWER` | Signed object-storage download (ACL re-checked before issuing URL) |

### 2.9 Governed Confluence Publishing
| Method | Path | Role Required | Purpose |
| :---: | :--- | :--- | :--- |
| `GET` | `/publications` | `VIEWER` | List publication requests, approval status, published Confluence URLs |
| `POST` | `/publications` | `RESEARCHER` | Request publish (`draft_space` or `authoritative_space`) |
| `POST` | `/publications/{request_id}/approve` | `PUBLICATION_APPROVER` | Approve authoritative publish (blocked if critical gates failed) |
| `POST` | `/publications/{request_id}/reject` | `PUBLICATION_APPROVER` | Reject with feedback (optionally triggers targeted rework) |
| `GET` | `/publications/{request_id}/diff` | `VIEWER` | Preview diff against existing Confluence page before overwrite |

### 2.10 Agent Registry, Monitoring, Audit & Settings
| Method | Path | Role Required | Purpose |
| :---: | :--- | :--- | :--- |
| `GET` | `/agents` | `VIEWER` | List all 19 roles, execution kind, schemas, allowlists, enablement, metrics |
| `PATCH` | `/agents/{agent_id}` | `PLATFORM_ADMIN` | Toggle enabled state, update timeout/retries/model profile |
| `GET` | `/monitoring/changes` | `VIEWER` | Continuous intelligence change events & impact assessments |
| `GET` | `/audit` | `VIEWER` *(scoped)* | Search append-only audit trail (filters: actor, action, resource, run, date range) |
| `GET` | `/settings` / `PATCH /settings` | `PLATFORM_ADMIN` | Retention policies, budget defaults, approval policies, connector allowlists |

---

## 3. SSE Live Event Format (`/runs/{run_id}/events`)

```text
id: 42
event: agent.updated
data: {"run_id":"...","agent_id":"conflict_detector_agent","status":"running","stage":"detect_conflicts","message":"Comparing V4 Confluence spec against Jira PAY-482","tokens_used":28400,"cost_usd":0.18,"timestamp":"2026-12-27T09:10:12Z"}
```

Event types: `run.status`, `stage.changed`, `agent.updated`, `finding.created`, `conflict.detected`, `gap.detected`, `gate.evaluated`, `warning.raised`, `cost.updated`, `heartbeat`.

*(Use SSE over WebSockets for Release 1: unidirectional live telemetry works cleanly through corporate proxies, supports automatic browser reconnection via `Last-Event-ID`, and keeps control actions as explicit audited REST `POST` calls.)*

---

## Addendum — 1-to-Many Legacy Bindings, Eras & Shared Docs (`80` Total Paths / `76` `/api/v1/*`)

- `GET /api/v1/products/{ref}/bindings` — List all source bindings with era, priority, cursor, and sync stats.
- `POST /api/v1/products/{ref}/bindings/bulk` — Bind 1–200 Confluence spaces, Jira projects, SharePoint libraries, or GitHub repos in one call.
- `PATCH /api/v1/products/{ref}/bindings/{binding_id}` — Toggle `enabled`/`is_authoritative`, edit era/date/glob rules, or `reset_cursor: true`.
- `DELETE /api/v1/products/{ref}/bindings/{binding_id}` — Unlink binding.
- `POST /api/v1/products/{ref}/bindings/sync` — Priority-ordered fan-out sync (`only_authoritative`, `era_label`, `connector_types`, `resume_cursors`, `dry_run`).
- `GET /api/v1/products/{ref}/timeline` — Chronological era evolution view (docs, versions, shared docs, open conflicts).
- `GET /api/v1/products/{ref}/shared-documents` — ACL-filtered cross-product shared documents.
- `GET /api/v1/evidence/search` — Now supports optional `era_label`, `from_year`, and `to_year` filters and searches across `document_product_links`.
