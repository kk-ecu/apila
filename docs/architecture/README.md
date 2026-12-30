# APILA — Phase 1 Architecture & Foundation Artifacts

**Platform:** **APILA** (*Autonomous Product Intelligence & Living Architecture*, pronounced `ah-PEE-lah`)  
**Phase Status:** Complete — Ready for Review

| # | Document | Summary |
| :-: | :--- | :--- |
| 01 | [Solution Architecture](01-solution-architecture.md) | Architectural principles, C4 System Context & Container diagrams, modular monolith boundaries, hybrid retrieval pipeline, deployment topology, and security boundaries |
| 02 | [Repository Structure](02-repository-structure.md) | Monorepo layout (`apps/web`, `apps/api`, workers, config, seed, tests) and boundary enforcement rules |
| 03 | [Database Schema & ERD](03-database-schema.md) | PostgreSQL 16+ / `pgvector` Mermaid ERD, full DDL (identity, connectors, lineage, vectors, graph, runs, findings, conflicts, gaps, dossiers, quality, publishing, audit) |
| 04 | [Agent Contracts](04-agent-contracts.md) | Shared JSON task/response envelope, hybrid registry for all 19 roles, independence guarantees, prompt-injection framing, and tool allowlists |
| 05 | [Workflow State Machine](05-workflow-state-machine.md) | Lifecycle states, LangGraph stage DAG, `ResearchRunState`, operating modes, checkpoint/pause/resume/recovery semantics, and delta monitoring triggers |
| 06 | [API Specification](06-api-specification.md) | FastAPI `/api/v1` REST endpoint catalogue across all modules + SSE live event contract |
| 07 | [Architecture Decision Records](07-adrs.md) | ADR-001 through ADR-009 (modular monolith, hybrid workforce, pgvector, LangGraph, API-first + mocks, SSE, independent review, untrusted-data isolation, APILA branding) |
| 08 | [Architecture Review & Risks](08-architecture-review-and-risks.md) | Critical self-challenge, cost/SPOF/version traps, security threat matrix (`SEC-01`–`SEC-07`), open questions, and mandatory failure-simulation checklist |
| 09 | [UI Design Specification](09-ui-design-spec.md) | Dark-mode palette/typography tokens, 3-zone Command Centre shell, initial 17-screen spec (live app now has 19 page routes incl. `/models` and `/products/[productCode]/sources`), accessibility & responsive rules |
| 10 | [Implementation Roadmap](10-implementation-roadmap.md) | Gated 10-phase delivery roadmap (Phase 1 → Phase 10) and single-product pilot acceptance benchmark |

---

## Parent Documents
- [Workspace README](../../README.md)
- [Master Architecture Blueprint](../ARCHITECTURE_BLUEPRINT.md)
