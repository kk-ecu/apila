# APILA — Operations Runbook

**Platform:** **APILA** (*Autonomous Product Intelligence & Living Architecture*)  
**Release:** 1.0 (Modular Monolith + PostgreSQL 16/`pgvector` + Redis 7)

---

## 1. Startup & Verification

```bash
# 1. Start core infrastructure
docker compose up -d

# 2. Apply all Alembic migrations (0001 -> 0008, 38 tables)
cd apps/api && .venv/bin/alembic upgrade head

# 3. Idempotent bootstrap (19 agents, default quality profile, optional demo & legacy showcase seed)
.venv/bin/python -m app.seed
# Optional 25-yr legacy multi-source + GitHub showcase:
# .venv/bin/python scripts/seed_legacy_showcase.py

# 4. Run API & verify readiness
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
curl -sf http://localhost:8000/ready

# 5. Build & start Command Centre UI
npm --prefix apps/web run build && npm --prefix apps/web run start
```

---

## 2. Health, Readiness & Observability

| Endpoint | Purpose | Expected |
| :--- | :--- | :--- |
| `GET /health` | Liveness + dependency summary (`postgres`, `redis`, `source_mode`, `auth_mode`) | HTTP `200`, `status: "ok"` |
| `GET /ready` | Traffic readiness probe (DB connectivity check) | HTTP `200` (`503` if Postgres down) |
| `GET /api/v1/runs/{run_code}/events` | Live SSE run telemetry (`text/event-stream`) | Streaming events + 15s heartbeats |
| `GET /api/v1/audit` | Append-only, secret-redacted audit history | Filterable by `severity`, `action` |

Every API response carries `X-Request-ID`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and `Cache-Control: no-store`.

---

## 3. Database Backup & Recovery

```bash
# Logical backup (includes pgvector embeddings & audit logs)
docker exec apila-postgres pg_dump -U apila -d apila -Fc > apila_$(date +%Y%m%d).dump

# Restore
docker exec -i apila-postgres pg_restore -U apila -d apila --clean --if-exists < apila_YYYYMMDD.dump
```

- **Redis outage recovery:** Redis carries transient pub/sub telemetry only. All run states, checkpoints (`workflow_checkpoints`), findings, and audit logs live in PostgreSQL. Restarting Redis restores SSE fan-out with zero lost research state.
- **Run pause / budget-exhausted recovery:** Raise budget and resume cleanly from the last completed checkpoint:
  `POST /api/v1/runs/{run_code}/resume` (`{"cost_usd_budget": 10.0}`) → `POST /api/v1/runs/{run_code}/execute`.

---

## 4. Production Deployment Checklist

- [ ] Set `APP_ENV=production`, `AUTH_MODE=oidc`, `OIDC_ISSUER`, `OIDC_AUDIENCE`, `OIDC_JWKS_URL`.
- [ ] Replace `JWT_SECRET_KEY` and DB passwords via enterprise Secrets Manager.
- [ ] Verify `POST /api/v1/auth/dev-token` returns **`403 Forbidden`**.
- [ ] Set `STORAGE_BACKEND=s3` (`docker compose --profile s3 up -d` or managed S3/Blob bucket with encryption at rest).
- [ ] Grant the application PostgreSQL role `INSERT, SELECT` only on `audit_logs` (no `UPDATE`/`DELETE`).
- [ ] Configure TLS ingress and restrict `CORS_ORIGINS` strictly to the Command Centre origin.
