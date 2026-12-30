# APILA — Repository Structure

**Platform:** **APILA** (*Autonomous Product Intelligence & Living Architecture*)  
**Phase:** 1 — Architecture & Foundation  
**Pattern:** Modular monorepo (single web app, single modular FastAPI app, split async workers, shared schemas)

---

## 1. Directory Layout

```text
apila/
├── README.md                              # Platform identity, overview, and quickstart
├── docker-compose.yml                     # Local stack (postgres+pgvector, redis, minio, plantuml, apps)
├── .env.example                           # Non-secret environment template (no real credentials)
├── Makefile                               # Unified dev, lint, test, migrate, and seed commands
│
├── docs/
│   ├── ARCHITECTURE_BLUEPRINT.md          # Complete 16-section APILA reference blueprint
│   ├── architecture/                      # Phase 1 reviewable engineering artifacts
│   │   ├── README.md
│   │   ├── 01-solution-architecture.md
│   │   ├── 02-repository-structure.md
│   │   ├── 03-database-schema.md
│   │   ├── 04-agent-contracts.md
│   │   ├── 05-workflow-state-machine.md
│   │   ├── 06-api-specification.md
│   │   ├── 07-adrs.md
│   │   ├── 08-architecture-review-and-risks.md
│   │   ├── 09-ui-design-spec.md
│   │   └── 10-implementation-roadmap.md
│   └── runbooks/                          # Operational guides (added in Phase 9-10)
│
├── apps/
│   ├── web/                               # Next.js 15+ / React / TypeScript Command Centre
│   │   ├── package.json
│   │   ├── next.config.ts
│   │   ├── tailwind.config.ts
│   │   └── src/
│   │       ├── app/                       # App Router pages (19 page routes)
│   │       │   ├── (command)/
│   │       │   │   ├── page.tsx                       # Executive Dashboard
│   │       │   │   ├── products/page.tsx              # Product Portfolio (+ New Product presets)
│   │       │   │   ├── products/[productCode]/sources/page.tsx # 1-to-Many Sources & Era Configurator
│   │       │   │   ├── workspace/page.tsx             # Research Workspace
│   │       │   │   ├── runs/[runId]/page.tsx          # Live Agent Command Centre
│   │       │   │   ├── runs/[runId]/workflow/page.tsx # Workflow Visualisation (React Flow)
│   │       │   │   ├── repositories/page.tsx          # Repository Explorer
│   │       │   │   ├── evidence/page.tsx              # Evidence Explorer
│   │       │   │   ├── versions/page.tsx              # Document Version Comparison
│   │       │   │   ├── conflicts/page.tsx             # Conflict Management
│   │       │   │   ├── gaps/page.tsx                  # Gap Analysis
│   │       │   │   ├── quality/page.tsx               # Quality Dashboard
│   │       │   │   ├── studio/[dossierId]/page.tsx    # Document Studio
│   │       │   │   ├── publisher/page.tsx             # Confluence Publisher
│   │       │   │   ├── agents/page.tsx                # Agent Registry
│   │       │   │   ├── connectors/page.tsx            # Connector Management
│   │       │   │   ├── audit/page.tsx                 # Audit & Execution History
│   │       │   │   └── settings/page.tsx              # System Settings
│   │       │   └── layout.tsx             # Application Shell (nav + canvas + intel panel)
│   │       ├── components/
│   │       │   ├── ui/                    # shadcn/ui primitives
│   │       │   ├── shell/                 # Sidebar, TopBar, ContextPanel, SourceModeBadge
│   │       │   ├── workflow/              # React Flow custom nodes, edges, live inspector
│   │       │   ├── evidence/              # Claim cards, source viewer, version diff pane
│   │       │   ├── studio/                # Section editor, Mermaid/SVG viewer, export bar
│   │       │   └── charts/                # Recharts wrappers (quality radar, run cost, drift)
│   │       ├── lib/
│   │       │   ├── api-client.ts          # Typed OpenAPI-generated client
│   │       │   ├── sse-client.ts          # Real-time run event stream consumer
│   │       │   └── mock-data/             # Realistic illustrative enterprise dataset (Phase 2)
│   │       └── types/                     # Shared TypeScript contracts
│   │
│   └── api/                               # Python 3.12 FastAPI Modular Monolith + Workers
│       ├── pyproject.toml
│       ├── alembic.ini
│       ├── alembic/
│       │   └── versions/                  # SQL migrations (incl. pgvector extension)
│       ├── app/
│       │   ├── main.py                    # FastAPI app factory, middleware, OTel bootstrap
│       │   ├── core/
│       │   │   ├── config.py              # Pydantic settings (env-validated)
│       │   │   ├── db.py                  # SQLAlchemy async engine & session factory
│       │   │   ├── redis.py               # Redis client, lock helpers, pub/sub
│       │   │   ├── storage.py             # S3-compatible object storage adapter
│       │   │   ├── security.py            # OIDC verifier, RBAC guards, secret redactor
│       │   │   ├── llm.py                 # Policy-scoped LLM gateway client + cost tracker
│       │   │   └── telemetry.py           # OpenTelemetry + structured JSON logging
│       │   └── modules/
│       │       ├── identity/              # router.py, service.py, models.py, schemas.py
│       │       ├── products/
│       │       ├── connectors/
│       │       │   ├── adapters/
│       │       │   │   ├── base.py        # Abstract BaseConnector protocol
│       │       │   │   ├── confluence.py  # Official Confluence REST v2 adapter
│       │       │   │   ├── jira.py        # Official Jira REST v3 adapter
│       │       │   │   ├── sharepoint.py  # Official MS Graph adapter
│       │       │   │   ├── upload.py      # Approved uploaded files adapter
│       │       │   │   └── mock/          # Explicitly labelled dev mock adapters
│       │       ├── ingestion/             # Docling, PyMuPDF, python-docx, hashing, chunking
│       │       ├── trace/                 # APILA Trace: lineage, authority, graph, hybrid search
│       │       ├── orchestration/         # LangGraph graph definition, state, checkpoints, SSE
│       │       ├── agents/
│       │       │   ├── registry.py        # Config-driven 19-role registry loader
│       │       │   ├── contracts.py       # Shared Pydantic envelope & per-agent I/O schemas
│       │       │   ├── policies.py        # Tool allowlists, untrusted-data framing
│       │       │   ├── deterministic/     # Non-LLM workers (dedup, hash, diff, links)
│       │       │   ├── llm/               # LLM-backed reasoning/review/writing agents
│       │       │   └── prompts/           # Versioned prompt templates (YAML/MD)
│       │       ├── plumbline/             # APILA Plumbline: conflicts, gaps, scoring, gates
│       │       ├── studio/                # 22-section assembler, Mermaid/PlantUML, PDF/DOCX
│       │       ├── publishing/            # Draft auto-publish, approval workflow, Confluence sync
│       │       ├── monitoring/            # Continuous intelligence drift triggers & notifications
│       │       └── audit/                 # Append-only immutable audit logging
│       └── workers/
│           ├── orchestrator_worker.py     # Consumes LangGraph research run jobs
│           └── io_worker.py               # Consumes sync, extraction, embedding, export jobs
│
├── config/
│   ├── agents.yaml                        # Declarative definitions for all 19 roles
│   ├── quality_weights.yaml               # Configurable 8-dimension weights & gate thresholds
│   └── dossier_template.yaml              # 22-section structure and required evidence rules
│
├── seed/
│   └── enterprise_demo/                   # Curated mock product (V1-V4 docs, Jira conflicts, gaps)
│       ├── confluence/
│       ├── jira/
│       ├── sharepoint/
│       └── expected_eval/                 # Golden Q&A benchmark for quality testing (Sec 9.3)
│
└── tests/
    ├── unit/
    ├── integration/
    ├── contracts/                         # Agent & OpenAPI schema contract tests
    ├── connectors/                        # Adapter tests (recorded HTTP fixtures + mock)
    ├── recovery/                          # Checkpoint, pause/resume, timeout recovery tests
    ├── security/                          # RBAC leakage, prompt-injection, secret redaction tests
    └── e2e/                               # Playwright end-to-end command-centre tests
```

---

## 2. Boundary Enforcement Rules

1. **No direct cross-module table writes.** Only the owning module's `repository.py` / `service.py` may mutate its tables. Read queries spanning modules go through service facades or dedicated read views in `trace` / `audit`.
2. **Contract-first API sync.** FastAPI generates `openapi.json`; `apps/web` generates TypeScript API types via `openapi-typescript` so frontend and backend cannot drift silently.
3. **Worker isolation.** Heavy extraction (`Docling`, `PyMuPDF`) and headless rendering (`Playwright`) execute exclusively inside `io_worker.py`, never inside FastAPI request threads or the orchestrator loop.
4. **Configuration over hardcoding.** Agent definitions (`config/agents.yaml`), quality weights (`config/quality_weights.yaml`), and dossier section schemas (`config/dossier_template.yaml`) are version-controlled data, validated at startup with Pydantic.
5. **Mock data quarantine.** All illustrative demo files live under `seed/enterprise_demo/` or `apps/web/src/lib/mock-data/` and carry explicit `is_mock: true` metadata.

---

## 3. Initial Environment Note

At the end of Phase 1, **no application directories (`apps/`, `workers/`, etc.) have been scaffolded yet** so the architecture can be reviewed before code generation begins in Phase 2 (UI foundation with mock data) and Phase 3 (core backend).
