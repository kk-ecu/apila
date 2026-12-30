# APILA — Phased Enterprise Rollout Guide (Pilot → Department → Company)

This guide defines exact **entry gates, exit KPIs, feedback loops, and rollback guardrails** for rolling out APILA safely from a small group of engineers to the entire organization.

---

## Stage 1 — Selective Engineering Pilot (5–10 Engineers · Weeks 1–2)

**Goal:** Validate real developer & architect productivity gains on **1–2 non-critical products** with zero risk to authoritative docs.

- **Stack:** `docker-compose.yml` + `docker-compose.prod.yml --profile worker` (single API + 1 worker + PostgreSQL + Redis + optional local Ollama).
- **Modes:** `AUTH_MODE=dev_jwt` (or SSO sandbox), `SOURCE_MODE=mock` → sandbox Confluence/Jira once credentials are approved, `operating_mode=autonomous_research` (draft spaces only — **no authoritative overwrite**).
- **What to Measure:**
  - Time to produce a baseline dossier (*manual hours vs. APILA + review minutes*)
  - Number of real contradictions / undocumented changes surfaced by **Trace** & **Plumbline**
  - False-positive conflict rate reported by engineers
  - Median run cost (USD) and `p95` API latency via `/metrics`
- **Exit Gate to Stage 2:**
  - ≥80% pilot engineer satisfaction ("would use on next design review")
  - Zero `5xx` errors or missed ACL `403` fail-closed events
  - `GET /api/v1/audit/verify` returns `"valid": true`
  - Documented productivity gain ≥2× on architecture discovery / review prep

---

## Stage 2 — Department Rollout (50–100 Engineers · Weeks 3–6)

**Goal:** Productionize operations, SSO, observability, and continuous drift monitoring across **5–15 products**.

- **Stack upgrades (turn on via Compose/K8s):**
  - `AUTH_MODE=oidc` (Entra ID / Okta JWKS + IdP group mapping to `acl_principals`)
  - Live Vault-backed connector credentials (`env://` / `vault://`, zero raw secrets)
  - `--profile observability` (OTel Collector + Prometheus + Grafana + [`apila-alerts.yml`](../infra/observability/apila-alerts.yml))
  - `ENABLE_PARALLEL_STAGES=true`, async worker execution (`async_mode=true` → HTTP `202`), S3-compatible object storage (`--profile s3`)
  - Configure golden-dataset evaluation checks before swapping LLM providers/models
- **Exit Gate to Stage 3:**
  - `k6` load test passes (`p95 < 250ms`, error rate `< 1%`)
  - `apila_worker_dlq_depth == 0` over 14 consecutive days
  - Authoritative publishing sign-off exercised cleanly by `PUBLICATION_APPROVER` roles
  - Backup/restore & worker `SIGTERM` drain drills verified

---

## Stage 3 — Company-Wide Rollout (All Engineering Orgs · Month 2+)

**Goal:** Multi-team, multi-tenant enterprise ecosystem with strict governance and zero single points of failure.

- **Stack upgrades:**
  - Deploy [`infra/k8s/apila-deployment.yaml`](../infra/k8s/apila-deployment.yaml) (multi-replica API + HPA + PDB, Worker Deployment + KEDA Redis scaler)
  - Enable **PgBouncer** (`--profile pgbouncer`) + PostgreSQL read replicas
  - Enable **PostgreSQL Row-Level Security** via [`infra/db/rls_multi_tenant.sql`](../infra/db/rls_multi_tenant.sql) with `SET LOCAL app.tenant_id`
  - Consider **Temporal** if workflows expand to multi-day human waits / complex cross-system sagas
  - Enable periodic export of hash-chained `audit_logs` to WORM storage (S3 Object Lock)
  - Publish internal **A2A Registry** (`/.well-known/agent.json`) and **MCP Server** (`/api/v1/mcp`) endpoints for engineering teams using Cursor / Copilot / Claude

---

## Rollback & Safety Guarantees at Every Stage

- Authoritative Confluence publishing **always** remains behind deterministic gates + human approval.
- Prompt-injection framing (`<untrusted_source_data>`) and SQL-level ACLs cannot be disabled via UI or prompt.
- To roll back a model provider instantly without redeploying, switch `default_provider` in `/models` (persists across replicas via PostgreSQL `platform_configs`).
- To pause all automated execution cleanly, stop `apila-worker` — queued jobs remain safely buffered in Redis `apila:jobs:runs`.

---

## Addendum — Multi-Source Legacy Estates & Model Benchmarking

- **Onboard 1-to-Many Legacy Products:** Use **`/products/{code}/sources`** (backed by `0008_legacy_multi_source_github`, `GitHubConnector`, persisted cursor resume, and `document_product_links`) to roll out from simple 1-source apps to 30+ year estates (`CORE-LEDGER` showcase).
- **Verify Agent Quality Before Each Rollout Wave:** Run `scripts/eval_agents.py --agent all --product all` (`39/39` deterministic CI gate) and `--mode live --provider <id> --model <name>` against real corporate LLMs, plus `scripts/eval_golden.py --product PAY-CORE` (`acl_leaks == 0`).
