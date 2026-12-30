# APILA — Architecture Decision Records (ADRs)

**Platform:** **APILA** (*Autonomous Product Intelligence & Living Architecture*)  
**Phase:** 1 — Architecture & Foundation

---

## ADR-001: Modular Monolith + Async Workers Over Microservices
- **Status:** Accepted
- **Context:** The blueprint defines 19 agent roles and 6 architectural layers. Deploying microservices, Kubernetes, or 19 separate LLM services in Release 1 creates massive operational overhead, distributed debugging pain, and slow iteration.
- **Decision:** Build one FastAPI modular monolith (`apps/api`) with strict internal module boundaries plus two specialised Python worker pools (`orchestrator_worker`, `io_worker`), coordinated by Redis and PostgreSQL.
- **Consequences:** Simple local `docker compose`, single migration pipeline, fast end-to-end testing. Revisit extraction to standalone services only if profiling proves a genuine bottleneck (e.g., high-concurrency Docling/Playwright farms).

## ADR-002: Hybrid 19-Role Workforce (Not 19 LLM Instances)
- **Status:** Accepted
- **Context:** Running every role through frontier LLMs wastes tokens and degrades determinism on parsing, hashing, diffing, link checks, scoring, and publishing.
- **Decision:** Implement deterministic roles as pure Python services/workers (`scraper`, `publisher`, `auditor`, hashing/diff/citation validators), reserving LLMs for interpretation, research, conflict/gap reasoning, review, and drafting — routed to tiered model profiles (`extraction_fast`, `reasoning_standard`, `reasoning_high`).
- **Consequences:** Lower cost, faster runtimes, reproducible hashing/publishing, zero LLM authority over Confluence overwrites.

## ADR-003: PostgreSQL + pgvector Before a Dedicated Graph Database
- **Status:** Accepted
- **Context:** APILA needs structured entities, temporal version lineage, semantic vector retrieval, checkpoints, and relational graph queries across components, APIs, requirements, and Jira changes.
- **Decision:** Store everything relational + graph (`lineage_edges`, `entity_relationships`) + vectors (`pgvector` HNSW) in PostgreSQL 16+, with raw files/diagrams/exports in S3-compatible object storage.
- **Consequences:** Atomic ACID transactions across findings, lineage, and checkpoints; fewer operational moving parts; ACL filtering executes cleanly inside the same SQL query as vector retrieval. Revisit Neo4j/Memgraph only if recursive CTEs exceed 250 ms p95 at real enterprise scale.

## ADR-004: LangGraph with PostgreSQL Checkpoints (Temporal Deferred)
- **Status:** Accepted
- **Context:** Research runs must be resumable, cancellable, observable, and recoverable after individual agent failures.
- **Decision:** Use LangGraph with reference-only state snapshots persisted to PostgreSQL (`workflow_checkpoints`) after every node. Do not introduce Temporal in Release 1.
- **Consequences:** Native Python integration with FastAPI and Pydantic agent contracts, clean fan-out/fan-in and rework loops. Temporal remains a documented future upgrade path if multi-day cross-system durable sagas outgrow LangGraph + Redis.

## ADR-005: Official APIs + Explicit Mock Adapters (No Scraping)
- **Status:** Accepted
- **Context:** Browser scraping breaks on UI changes, violates enterprise auth norms, and loses ACL/revision metadata.
- **Decision:** Integrate via Confluence REST API v2, Jira REST API v3, and Microsoft Graph (SharePoint). When credentials are absent, run dedicated mock adapters that explicitly tag every response and UI element with `is_mock: true` / `source_mode: "mock"`.
- **Consequences:** Reliable metadata, revision history, and permissions in production; honest, testable development workflows without pretending mock data is live.

## ADR-006: SSE for Live Telemetry, REST for Control Actions
- **Status:** Accepted
- **Context:** The Live Agent Command Centre needs real-time status updates while Start/Pause/Resume/Cancel actions require strong auth, idempotency, and auditing.
- **Decision:** Stream unidirectional telemetry via Server-Sent Events (SSE) backed by Redis pub/sub, and handle mutations via standard audited REST `POST` endpoints.
- **Consequences:** Works cleanly through corporate proxies/load balancers, trivial auto-reconnect via `Last-Event-ID`, clean separation of read stream vs. authenticated commands.

## ADR-007: Independent Retrieval for Reviewer & Fact Checker
- **Status:** Accepted
- **Context:** If the Reviewer/Fact Checker only critiques the Researcher's summary, confirmation bias and hallucinations pass straight through into published dossiers.
- **Decision:** Grant `reviewer_agent` and `fact_checker_agent` direct, isolated read access to `trace.hybrid_search` and `plumbline.check_citations`, withholding the Researcher's internal reasoning chain.
- **Consequences:** Higher token cost during verification, offset by dramatically higher defect detection and genuine claim-to-source integrity.

## ADR-008: Strict Untrusted-Data Isolation & Non-LLM Publishing Gate
- **Status:** Accepted
- **Context:** Enterprise Confluence pages, Jira comments, and uploaded PDFs can contain accidental or adversarial prompt instructions. Autonomous agents writing to authoritative wiki pages pose severe reputational and compliance risk.
- **Decision:** Wrap all retrieved content inside delimited `<untrusted_source_data>` blocks, disallow arbitrary tool execution from source text, validate outputs strictly with Pydantic schemas, and enforce deterministic approval-record checks inside `publisher_agent` before writing to any authoritative Confluence space.
- **Consequences:** Eliminates silent overwrites and drastically reduces prompt-injection blast radius.

## ADR-009: Platform Branding — `APILA` (Retiring `ORACLE`)
- **Status:** Accepted
- **Context:** Working title *Enterprise Agentic Product Research Platform* is unwieldy, while ideation codename *ORACLE* collides with Oracle Corp and implies an unchallengeable black-box oracle rather than an evidence-backed engineering system.
- **Decision:** Adopt **APILA** (*Autonomous Product Intelligence & Living Architecture*, pronounced `ah-PEE-lah`) as the umbrella platform name, avoiding OpenTelemetry *traces* terminology clashes. Optional internal engine labels: **APILA Trace** (evidence/lineage) and **APILA Plumbline** (quality gates).
- **Consequences:** Distinctive, futuristic, accurate identity aligned with continuous intelligence and verifiable living architecture. *(Run formal legal/trademark clearance before any external/commercial distribution.)*
