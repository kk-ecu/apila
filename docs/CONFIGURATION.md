# APILA — Complete Configuration Reference & Copy-Paste Profiles

**Platform:** **APILA** (*Autonomous Product Intelligence & Living Architecture*)  
**Source of Truth:** Every key below is verified directly against [`apps/api/app/core/config.py`](../apps/api/app/core/config.py), [`apps/api/app/core/secrets.py`](../apps/api/app/core/secrets.py), [`apps/api/app/modules/trace/indexing.py`](../apps/api/app/modules/trace/indexing.py), [`apps/api/app/modules/connectors/sync_service.py`](../apps/api/app/modules/connectors/sync_service.py), and [`config/models.yaml`](../config/models.yaml).

> **Security rule:** Never commit `.env` or paste raw API keys into `config/models.yaml` or database rows. Always store secret **URIs** (`env://VAR`, `file:///abs/path`, or `vault://mount/path#field`).

---

## 1. Ready-to-Paste `.env` Profiles

### Profile A — Offline Dev / Zero Cost (Default)
```bash
APP_ENV=development
DATABASE_URL=postgresql+psycopg://apila:apila_dev_only@localhost:5432/apila
REDIS_URL=redis://localhost:6379/0
AUTH_MODE=dev_jwt
JWT_SECRET_KEY=replace-with-strong-secret-in-production-dev-only
SOURCE_MODE=mock
STORAGE_BACKEND=local
LLM_PROVIDER=deterministic
EMBEDDING_PROVIDER=hash
EMBEDDING_DIM=1536
LOG_LEVEL=INFO
NEXT_PUBLIC_APILA_API_URL=http://localhost:8000/api/v1
```

### Profile B — Local Ollama (Mac / Linux / Self-Hosted GPU)
```bash
APP_ENV=development
DATABASE_URL=postgresql+psycopg://apila:apila_dev_only@localhost:5432/apila
REDIS_URL=redis://localhost:6379/0
AUTH_MODE=dev_jwt
SOURCE_MODE=mock
STORAGE_BACKEND=local

# Chat / Reasoning LLM via config/models.yaml registry (select "ollama-local" in /models)
LLM_PROVIDER=registry

# Or single-endpoint Ollama LLM without registry:
# LLM_PROVIDER=openai_compatible
# LLM_BASE_URL=http://localhost:11434/v1
# LLM_API_KEY=ollama
# LLM_MODEL_DEFAULT=qwen2.5-coder:14b

# Embeddings — leave API key blank for local Ollama!
# If APILA runs INSIDE Docker while Ollama runs on the host machine, use:
#   http://host.docker.internal:11434/v1
EMBEDDING_PROVIDER=openai_compatible
EMBEDDING_BASE_URL=http://localhost:11434/v1
EMBEDDING_MODEL=nomic-embed-text
EMBEDDING_API_KEY_REF=
EMBEDDING_API_KEY=
EMBEDDING_DIM=1536
EMBEDDING_DIM_STRATEGY=pad_normalize
```

> **Ollama Dimension Support (`EMBEDDING_DIM_STRATEGY`):**  
> PostgreSQL's `document_chunks.embedding` column is **`Vector(1536)`** ([`models.py`](../apps/api/app/models.py#L232)). Keep `EMBEDDING_DIM_STRATEGY=strict` (default) for native 1536-dim models (`text-embedding-3-small`), or set **`EMBEDDING_DIM_STRATEGY=pad_normalize`** to L2-normalize & zero-pad smaller local Ollama models (`nomic-embed-text` `768d`, `bge-m3` `1024d`, `all-minilm` `384d`) cleanly with **zero schema migration**.

### Profile C — Real-Life Confluence-First Pilot (1 Product)
```bash
APP_ENV=development   # switch to production once OIDC is enabled
DATABASE_URL=postgresql+psycopg://apila:CHANGE_ME@localhost:5432/apila
REDIS_URL=redis://localhost:6379/0
SOURCE_MODE=mixed     # allows mock demo + live Confluence side by side; use "live" for live-only
STORAGE_BACKEND=local # or "s3"

# Live Confluence API token (referenced by connector secret_ref=env://CONFLUENCE_API_TOKEN)
CONFLUENCE_API_TOKEN=replace_with_read_only_atlassian_token

# Real semantic embeddings (1536-dim native endpoint)
EMBEDDING_PROVIDER=openai_compatible
EMBEDDING_BASE_URL=https://api.openai.com/v1
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_API_KEY_REF=env://EMBEDDING_API_KEY
EMBEDDING_API_KEY=replace_with_embedding_api_key
EMBEDDING_DIM=1536

# LLM routing via /models UI (OpenRouter, Azure AI Foundry, OpenAI, Ollama, etc.)
LLM_PROVIDER=registry
# OPENROUTER_API_KEY=...
# AZURE_FOUNDRY_API_KEY=...
# OPENAI_API_KEY=...
```

### Profile D — Enterprise Production (OIDC + Vault + S3 + RLS + OTel)
Install extras first:
```bash
pip install -e ".[prod]"   # installs OIDC/JWKS cryptography + boto3 S3 support
```
```bash
APP_ENV=production
DATABASE_URL=postgresql+psycopg://apila_app:CHANGE_ME@pg-prod.internal:5432/apila?sslmode=require
REDIS_URL=rediss://redis-prod.internal:6379/0
CORS_ORIGINS=https://apila.your-corp.com

# Enterprise OIDC / SSO (dev-token endpoint automatically returns HTTP 403 when APP_ENV=production)
AUTH_MODE=oidc
OIDC_ISSUER=https://login.microsoftonline.com/<tenant-id>/v2.0
OIDC_AUDIENCE=api://apila-enterprise
OIDC_JWKS_URL=https://login.microsoftonline.com/<tenant-id>/discovery/v2.0/keys
OIDC_ALGORITHMS=RS256,ES256
OIDC_GROUPS_CLAIM=groups
OIDC_ROLE_MAPPING_JSON={"apila-admins":["PLATFORM_ADMIN"],"apila-architects":["ARCHITECT_REVIEWER","RESEARCHER"],"apila-approvers":["PUBLICATION_APPROVER"]}
OIDC_JWKS_CACHE_TTL_SECONDS=3600

# HashiCorp Vault KV v2 secrets resolver
VAULT_ADDR=https://vault.your-corp.com
VAULT_TOKEN_ENV=VAULT_TOKEN
VAULT_MOUNT=secret
VAULT_NAMESPACE=
SECRET_CACHE_TTL_SECONDS=300

# Storage (S3-compatible)
STORAGE_BACKEND=s3
S3_ENDPOINT_URL=https://s3.amazonaws.com
S3_BUCKET=apila-prod-artifacts
S3_REGION=us-east-1
S3_ACCESS_KEY_REF=vault://apila/s3#access_key
S3_SECRET_KEY_REF=vault://apila/s3#secret_key

# Live-only sources, embeddings & LLM
SOURCE_MODE=live
EMBEDDING_PROVIDER=openai_compatible
EMBEDDING_BASE_URL=https://api.openai.com/v1
EMBEDDING_MODEL=text-embedding-3-small
EMBEDDING_API_KEY_REF=vault://apila/embeddings#api_key
EMBEDDING_DIM=1536
LLM_PROVIDER=registry

# Scale, governance & observability
DB_POOL_SIZE=20
DB_MAX_OVERFLOW=40
REDIS_MAX_CONNECTIONS=100
ENABLE_PARALLEL_STAGES=true
AUDIT_HASH_CHAIN_ENABLED=true
RLS_ENFORCE_TENANT=true
METRICS_ENABLED=true
OTEL_EXPORTER_OTLP_ENDPOINT=https://otel-collector.internal:4317
OTEL_SERVICE_NAME=apila-api
LOG_LEVEL=INFO
```

---

## 2. Complete Environment Variable Reference

Every setting below maps 1-to-1 to [`Settings`](../apps/api/app/core/config.py#L11-L96) (loaded from repo-root `.env` — **no** `APILA_` prefix).

### Core, Database & Redis
| Variable | Default | Notes |
| :--- | :--- | :--- |
| `APP_ENV` | `development` | Set `production` to disable `/auth/dev-token` (returns `403`) |
| `APP_NAME` | `APILA — Autonomous Product Intelligence & Living Architecture` | Display name in API metadata |
| `API_PREFIX` | `/api/v1` | Base path for REST routes |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | Comma-separated allowed browser origins |
| `DATABASE_URL` | `postgresql+psycopg://apila:apila_dev_only@localhost:5432/apila` | PostgreSQL 16 + `pgvector` DSN |
| `DB_POOL_SIZE` | `10` | SQLAlchemy persistent pool size |
| `DB_MAX_OVERFLOW` | `20` | Burst connections above pool size |
| `DB_POOL_RECYCLE_SECONDS` | `1800` | Connection recycle age |
| `DB_POOL_TIMEOUT_SECONDS` | `30` | Wait timeout before pool error |
| `REDIS_URL` | `redis://localhost:6379/0` | Use `rediss://` for TLS in prod |
| `REDIS_MAX_CONNECTIONS` | `50` | Redis connection pool cap |
| `LOG_LEVEL` | `INFO` | Structured JSON log level |
| `NEXT_PUBLIC_APILA_API_URL` | `http://localhost:8000/api/v1` | Frontend build/runtime API base URL |

### Authentication & OIDC/SSO
| Variable | Default | Notes |
| :--- | :--- | :--- |
| `AUTH_MODE` | `dev_jwt` | `dev_jwt` (local) or `oidc` (enterprise SSO) |
| `JWT_SECRET_KEY` | `replace-with-strong-secret-in-production-dev-only` | HS256 secret for `dev_jwt` |
| `JWT_ALGORITHM` | `HS256` | Used by `dev_jwt` |
| `JWT_EXPIRE_MINUTES` | `480` | Dev token TTL |
| `OIDC_ISSUER` | `""` | Exact `iss` claim expected |
| `OIDC_AUDIENCE` | `""` | Exact `aud` claim expected |
| `OIDC_JWKS_URL` | `""` | Public JWKS endpoint (RS256/ES256) |
| `OIDC_ALGORITHMS` | `RS256,ES256,HS256` | Comma-separated allowed algorithms |
| `OIDC_GROUPS_CLAIM` | `groups` | Claim name carrying IdP groups |
| `OIDC_ROLE_MAPPING_JSON` | `"{}"` | JSON map of IdP group → APILA roles |
| `OIDC_JWKS_CACHE_TTL_SECONDS` | `3600` | JWKS public key cache TTL |
| `OIDC_HS_SECRET_REF` | `""` | Optional `env://` or `vault://` secret URI for HS256 OIDC |

### Secrets Resolver (`env://`, `file://`, `vault://`)
| Variable | Default | Notes |
| :--- | :--- | :--- |
| `VAULT_ADDR` | `""` | HashiCorp Vault base URL |
| `VAULT_TOKEN_ENV` | `VAULT_TOKEN` | Name of env var holding Vault token |
| `VAULT_MOUNT` | `secret` | KV v2 mount name |
| `VAULT_NAMESPACE` | `""` | Optional Vault Enterprise namespace |
| `SECRET_CACHE_TTL_SECONDS` | `300` | In-memory cache TTL for resolved secrets |

### Sources, Embeddings & Object Storage
| Variable | Default | Notes |
| :--- | :--- | :--- |
| `SOURCE_MODE` | `mock` | `mock`, `live`, or `mixed` |
| `EMBEDDING_PROVIDER` | `hash` | `hash` (offline dev) or `openai_compatible` |
| `EMBEDDING_BASE_URL` | `""` | Must include `/v1` — code posts to `{base_url}/embeddings` |
| `EMBEDDING_MODEL` | `text-embedding-3-small` | Model ID sent in `{"model": ..., "input": ...}` |
| `EMBEDDING_API_KEY_REF` | `""` | Secret URI (`env://...`, `file://...`, `vault://...`); blank = no auth header (unless `LLM_API_KEY` is set) |
| `EMBEDDING_DIM` | `1536` | Must match `document_chunks.embedding` `Vector(1536)` column |
| `STORAGE_BACKEND` | `local` | `local` or `s3` (all text snapshots and binary Studio exports `HTML`/`PDF`/`DOCX`/`MD` route through `get_artifact_store().put_bytes()`/`get_bytes()`) |
| `STORAGE_LOCAL_DIR` | `<repo>/.apila_storage` | Local mirror root when `STORAGE_BACKEND=local` |
| `S3_ENDPOINT_URL` | `""` | AWS S3, SeaweedFS, MinIO, or Azure/GCS S3-compatible URL |
| `S3_BUCKET` | `""` | Target private bucket |
| `S3_REGION` | `us-east-1` | Bucket region |
| `S3_ACCESS_KEY_REF` | `""` | Secret URI for access key (omit for IAM role) |
| `S3_SECRET_KEY_REF` | `""` | Secret URI for secret key (omit for IAM role) |

### LLM Gateway, Caching, Observability & Governance
| Variable | Default | Notes |
| :--- | :--- | :--- |
| `LLM_PROVIDER` | `deterministic` | `deterministic`, `openai_compatible`, or `registry` (`config/models.yaml`) |
| `LLM_BASE_URL` | `""` | Used only when `LLM_PROVIDER=openai_compatible` (also fallback for embeddings) |
| `LLM_API_KEY` | `""` | Bearer token for `LLM_PROVIDER=openai_compatible` |
| `LLM_MODEL_DEFAULT` | `gpt-4o-mini` | Default model for `LLM_PROVIDER=openai_compatible` |
| `LLM_TIMEOUT_SECONDS` | `60` | Per-request LLM timeout |
| `METRICS_ENABLED` | `true` | Exposes Prometheus `/metrics` |
| `OTEL_EXPORTER_OTLP_ENDPOINT` | `""` | Optional OTLP trace exporter URL |
| `OTEL_SERVICE_NAME` | `apila-api` | OpenTelemetry service name |
| `EMBEDDING_CACHE_TTL_SECONDS` | `3600` | Redis cache TTL for embeddings |
| `SEARCH_CACHE_TTL_SECONDS` | `60` | Redis cache TTL for hybrid search |
| `DASHBOARD_CACHE_TTL_SECONDS` | `15` | Redis cache TTL for executive dashboard |
| `INDEX_BATCH_DOCS` | `100` | Batch size during Trace indexing |
| `INDEX_CHUNK_MAX_CHARS` | `1200` | Chunk max width |
| `INDEX_CHUNK_OVERLAP_CHARS` | `150` | Overlap between adjacent chunks |
| `ENABLE_PARALLEL_STAGES` | `false` | Enables parallel stage fan-out on Postgres |
| `AUDIT_HASH_CHAIN_ENABLED` | `true` | SHA-256 tamper-evident `audit_logs` chain |
| `WORKER_MAX_JOB_RETRIES` | `2` | Worker retry ceiling |
| `DEFAULT_TENANT_ID` | `default` | Tenant ID assigned to new records |
| `RLS_ENFORCE_TENANT` | `false` | Activates PostgreSQL Row-Level Security tenant context |

---

## 3. Secret URI Schemes (`core/secrets.py`)

APILA resolves secret references fail-closed using three schemes:

| Scheme | Example | Behavior |
| :--- | :--- | :--- |
| `env://VAR` | `env://CONFLUENCE_API_TOKEN` | Reads `os.environ["CONFLUENCE_API_TOKEN"]` |
| `file:///abs/path` | `file:///run/secrets/confluence_token` | Reads UTF-8 file contents (whitespace trimmed) |
| `vault://path#field` | `vault://apila/confluence#api_token` | Reads field from HashiCorp Vault KV v2 using `VAULT_ADDR`, `VAULT_MOUNT`, `VAULT_TOKEN_ENV` |

Any other scheme raises `SecretResolutionError` immediately — plaintext tokens are rejected.

---

## 4. Embedding Providers & Dimension Compatibility

APILA sends:
```http
POST {EMBEDDING_BASE_URL}/embeddings
Authorization: Bearer <api_key>   # omitted if no api key is set
Content-Type: application/json

{"model": "<EMBEDDING_MODEL>", "input": "<text>"}
```

| Provider | `EMBEDDING_BASE_URL` | `EMBEDDING_MODEL` | Native Dims | API Key Needed? | Fits Default `Vector(1536)`? |
| :--- | :--- | :--- | :---: | :---: | :---: |
| Local hash (default) | *(empty)* | *(ignored)* | `1536` | No | **Yes** (offline dev) |
| OpenAI | `https://api.openai.com/v1` | `text-embedding-3-small` | `1536` | Yes (`env://OPENAI_API_KEY`) | **Yes** |
| Azure / LiteLLM gateway | `https://<gateway>/v1` | `text-embedding-3-small` | `1536` | Yes | **Yes** |
| Ollama (`nomic-embed-text`) | `http://localhost:11434/v1` | `nomic-embed-text` | `768` | No | **No** (dimension mismatch unless schema/padding updated) |
| Ollama (`mxbai-embed-large` / `bge-m3`) | `http://localhost:11434/v1` | `bge-m3` | `1024` | No | **No** (dimension mismatch) |
| Ollama (`all-minilm`) | `http://localhost:11434/v1` | `all-minilm` | `384` | No | **No** (dimension mismatch) |

> **Docker networking tip:** When APILA runs in a container and Ollama runs on your host Mac/PC, replace `localhost` with `host.docker.internal` in **both** `EMBEDDING_BASE_URL` and `config/models.yaml` (`ollama-local.base_url`).

---

## 5. Connector Payloads (Confluence, Jira, SharePoint, GitHub)

Configure in **`/connectors` → `+ Add Connector`** or `POST /api/v1/connectors` (exact mapping in [`sync_service.py`](../apps/api/app/modules/connectors/sync_service.py#L31-L76)):

| `connector_type` | `base_url` Example | `secret_ref` Example | `config` JSON |
| :--- | :--- | :--- | :--- |
| **`confluence`** *(Cloud)* | `https://your-org.atlassian.net` | `env://CONFLUENCE_API_TOKEN` | `{"email": "apila-bot@your-org.com"}` *(or `email_secret_ref`)* |
| **`confluence`** *(Bearer / DC)* | `https://confluence.your-org.com` | `env://CONFLUENCE_API_TOKEN` | `{}` *(omit `email` → Bearer header)* |
| **`jira`** *(Cloud)* | `https://your-org.atlassian.net` | `env://JIRA_API_TOKEN` | `{"email": "apila-bot@your-org.com"}` |
| **`sharepoint`** *(Graph)* | `https://graph.microsoft.com/v1.0` | `env://MSGRAPH_ACCESS_TOKEN` | `{}` *(use `Sites.Selected` least-privilege app permission)* |
| **`github`** | `https://api.github.com` *(or GHES `/api/v3`)* | `env://GITHUB_TOKEN` | `{"include_patterns": ["docs/**", "*.md", "openapi/**"], "exclude_patterns": ["node_modules/**", "vendor/**"]}` |

---

## 6. Confluence-First → Multi-Source Expansion

You do **not** need all four connectors on day 1:
1. Create your product in **`/products`** and open **`/products/<CODE>/sources`**.
2. Bind **1 or more Confluence spaces** (`is_authoritative: true` on the canonical architecture space).
3. Click **`Preview Sync Plan`** (dry run — zero DB writes), then **Sync**.
4. Run research in **`/workspace`**. While single-source:
   - Intra-Confluence contradictions are detected (`Intra-source contradiction: ...`).
   - Product-scoped quality gates ignore failed/restricted docs from other products (like `PAY-CORE`).
   - APILA emits one non-blocking `medium` **`corroboration`** gap noting Confluence-only coverage.
5. Later, add Jira, SharePoint, or GitHub bindings in **`/products/<CODE>/sources`** (or `POST /api/v1/products/<CODE>/bindings/bulk`). Persisted cursors sync only the new bindings, keep existing Confluence history intact, and automatically clear the `corroboration` gap on the next run.

---

## 7. Quick Verification Commands

```bash
# 1. Verify API health & dependencies
curl -s http://localhost:8000/api/v1/health | jq
curl -s http://localhost:8000/api/v1/ready | jq

# 2. Verify Ollama OpenAI-compatible embeddings endpoint directly
curl -s http://localhost:11434/v1/embeddings \
  -H "Content-Type: application/json" \
  -d '{"model":"nomic-embed-text","input":"test"}' | jq '.data[0].embedding | length'

# 3. Verify Confluence auth before syncing
curl -s -u "apila-bot@your-org.com:$CONFLUENCE_API_TOKEN" \
  "https://your-org.atlassian.net/wiki/api/v2/spaces?limit=1" | jq '.results[0].key'

# 4. Run APILA multi-product evals & golden baseline
cd apps/api
.venv/bin/python scripts/eval_agents.py --agent all --product all
.venv/bin/python scripts/eval_golden.py --product PAY-CORE
```

---

## Related Documents
- [360° Setup Guide](Setup.md)
- [Pilot Onboarding Runbook](runbooks/PILOT_ONBOARDING.md)
- [Operations Runbook](runbooks/OPERATIONS.md)
- [`.env.example`](../.env.example)
