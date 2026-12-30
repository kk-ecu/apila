# APILA — Database Schema & ERD (PostgreSQL + pgvector)

**Platform:** **APILA** (*Autonomous Product Intelligence & Living Architecture*)  
**Engine:** PostgreSQL 16+ with `pgvector` and `pgcrypto`  
**Phase:** 1 — Architecture & Foundation

---

## 1. Entity-Relationship Diagram

```mermaid
erDiagram
    PRODUCTS ||--o{ COMPONENTS : owns
    PRODUCTS ||--o{ PRODUCT_SOURCE_BINDINGS : scopes
    CONNECTORS ||--o{ PRODUCT_SOURCE_BINDINGS : supplies
    CONNECTORS ||--o{ SYNC_JOBS : executes

    DOCUMENTS ||--o{ DOCUMENT_VERSIONS : tracks
    DOCUMENT_VERSIONS ||--o{ DOCUMENT_CHUNKS : splits_into
    DOCUMENT_VERSIONS ||--o{ LINEAGE_EDGES : source_or_target
    DOCUMENT_VERSIONS ||--o{ EVIDENCE_RECORDS : anchors

    PRODUCTS ||--o{ RESEARCH_RUNS : researched_by
    RESEARCH_RUNS ||--o{ WORKFLOW_CHECKPOINTS : checkpoints
    RESEARCH_RUNS ||--o{ AGENT_EXECUTIONS : runs
    AGENT_DEFINITIONS ||--o{ AGENT_EXECUTIONS : defines

    PRODUCTS ||--o{ ENTITIES : models
    ENTITIES ||--o{ ENTITY_RELATIONSHIPS : links

    RESEARCH_RUNS ||--o{ FINDINGS : produces
    FINDINGS ||--o{ EVIDENCE_RECORDS : supported_by
    FINDINGS ||--o{ CONFLICTS : triggers
    PRODUCTS ||--o{ GAPS : contains
    GAPS ||--o{ RESOLUTION_PROPOSALS : addressed_by

    RESEARCH_RUNS ||--o{ DOSSIERS : generates
    DOSSIERS ||--o{ DOSSIER_SECTIONS : contains
    DOSSIERS ||--o{ DIAGRAMS : embeds
    DOSSIERS ||--o{ EXPORT_ARTIFACTS : exports
    DOSSIERS ||--o{ QUALITY_EVALUATIONS : scored_by
    QUALITY_EVALUATIONS ||--o{ QUALITY_GATE_RESULTS : checks

    DOSSIERS ||--o{ PUBLICATION_REQUESTS : requests
    PUBLICATION_REQUESTS ||--o{ PUBLICATION_APPROVALS : reviewed_by
    PUBLICATION_REQUESTS ||--o{ PUBLISHED_PAGES : publishes

    USERS ||--o{ ROLE_BINDINGS : assigned
    PRODUCTS ||--o{ CHANGE_EVENTS : monitored_for
    CHANGE_EVENTS ||--o{ IMPACT_ASSESSMENTS : evaluates
    RESEARCH_RUNS ||--o{ AUDIT_LOGS : logs
```

---

## 2. Core DDL Specification

> Note: Production migrations will be managed via Alembic (`apps/api/alembic/versions/`). Vector dimensionality defaults to `1536` (configurable to match the enterprise-approved embedding model).

```sql
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS vector;

-- ─────────────────────────────────────────────────────────────
-- IDENTITY & RBAC
-- ─────────────────────────────────────────────────────────────
CREATE TABLE users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    external_sub    TEXT NOT NULL UNIQUE,           -- OIDC subject claim
    email           TEXT NOT NULL UNIQUE,
    display_name    TEXT NOT NULL,
    department      TEXT,
    acl_groups      TEXT[] NOT NULL DEFAULT '{}',   -- Mirror of IdP/source groups
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE role_bindings (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role            TEXT NOT NULL CHECK (role IN (
                        'VIEWER', 'RESEARCHER', 'ARCHITECT_REVIEWER',
                        'PUBLICATION_APPROVER', 'CONNECTOR_ADMIN', 'PLATFORM_ADMIN'
                    )),
    product_id      UUID NULL,                      -- NULL = department-wide
    granted_by      UUID REFERENCES users(id),
    granted_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ─────────────────────────────────────────────────────────────
-- PRODUCTS & CONNECTORS
-- ─────────────────────────────────────────────────────────────
CREATE TABLE products (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    code            TEXT NOT NULL UNIQUE,           -- e.g. 'PAY-CORE'
    name            TEXT NOT NULL,
    description     TEXT NOT NULL DEFAULT '',
    owner_user_id   UUID REFERENCES users(id),
    business_unit   TEXT,
    status          TEXT NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active', 'archived', 'pilot')),
    metadata        JSONB NOT NULL DEFAULT '{}',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE components (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id      UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    code            TEXT NOT NULL,
    name            TEXT NOT NULL,
    component_type  TEXT NOT NULL CHECK (component_type IN (
                        'service', 'api', 'ui', 'database', 'queue',
                        'external_system', 'library', 'pipeline', 'other'
                    )),
    description     TEXT NOT NULL DEFAULT '',
    owner_team      TEXT,
    lifecycle       TEXT NOT NULL DEFAULT 'unknown'
                        CHECK (lifecycle IN ('planned', 'active', 'deprecated', 'retired', 'unknown')),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (product_id, code)
);

CREATE TABLE connectors (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name            TEXT NOT NULL UNIQUE,
    connector_type  TEXT NOT NULL CHECK (connector_type IN (
                        'confluence', 'jira', 'sharepoint', 'upload', 'api'
                    )),
    base_url        TEXT,
    secret_ref      TEXT,                           -- Secret manager URI only (never raw token)
    is_mock         BOOLEAN NOT NULL DEFAULT FALSE, -- Must be explicit for dev adapters
    status          TEXT NOT NULL DEFAULT 'configured'
                        CHECK (status IN ('configured', 'healthy', 'degraded', 'error', 'disabled')),
    rate_limit_rpm  INT NOT NULL DEFAULT 120,
    config          JSONB NOT NULL DEFAULT '{}',    -- Allowlisted spaces/projects/sites
    last_health_at  TIMESTAMPTZ,
    last_error      TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE product_source_bindings (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id      UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    connector_id    UUID NOT NULL REFERENCES connectors(id) ON DELETE CASCADE,
    scope_type      TEXT NOT NULL,                  -- 'space', 'project', 'site', 'folder', 'label'
    scope_value     TEXT NOT NULL,
    is_authoritative BOOLEAN NOT NULL DEFAULT FALSE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (product_id, connector_id, scope_type, scope_value)
);

CREATE TABLE sync_jobs (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    connector_id    UUID NOT NULL REFERENCES connectors(id) ON DELETE CASCADE,
    product_id      UUID REFERENCES products(id) ON DELETE SET NULL,
    sync_mode       TEXT NOT NULL CHECK (sync_mode IN ('full', 'incremental')),
    cursor_state    JSONB NOT NULL DEFAULT '{}',
    status          TEXT NOT NULL CHECK (status IN ('queued', 'running', 'completed', 'failed', 'cancelled')),
    items_scanned   INT NOT NULL DEFAULT 0,
    items_changed   INT NOT NULL DEFAULT 0,
    error_summary   TEXT,
    started_at      TIMESTAMPTZ,
    finished_at     TIMESTAMPTZ,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ─────────────────────────────────────────────────────────────
-- DOCUMENTS, VERSION LINEAGE & CHUNKS (APILA TRACE)
-- ─────────────────────────────────────────────────────────────
CREATE TABLE documents (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    connector_id        UUID NOT NULL REFERENCES connectors(id),
    product_id          UUID REFERENCES products(id),
    external_id         TEXT NOT NULL,              -- Source system doc/page/issue ID
    source_type         TEXT NOT NULL,              -- 'confluence_page', 'jira_issue', 'sharepoint_file', 'upload'
    canonical_title     TEXT NOT NULL,
    canonical_url       TEXT NOT NULL,
    parent_external_id  TEXT,
    owner_name          TEXT,
    acl_principals      TEXT[] NOT NULL DEFAULT '{}', -- Groups/users allowed to read source
    is_mock             BOOLEAN NOT NULL DEFAULT FALSE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (connector_id, external_id)
);

CREATE TABLE document_versions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id         UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    version_label       TEXT NOT NULL,              -- e.g. 'v4', 'rev-12', '2026-04-01'
    revision_number     INT,
    content_hash        TEXT NOT NULL,              -- SHA-256 of normalised content
    raw_object_key      TEXT NOT NULL,              -- S3 key of raw snapshot
    extracted_object_key TEXT,                      -- S3 key of normalised markdown/JSON
    author_name         TEXT,
    approval_status     TEXT NOT NULL DEFAULT 'unknown'
                            CHECK (approval_status IN ('draft', 'approved', 'archived', 'superseded', 'unknown')),
    authority_class     TEXT NOT NULL DEFAULT 'unresolved'
                            CHECK (authority_class IN (
                                'current_approved', 'implemented_undocumented',
                                'proposed_change', 'historical', 'unresolved_contradiction',
                                'unresolved'
                            )),
    authority_rationale TEXT,
    source_created_at   TIMESTAMPTZ,
    source_modified_at  TIMESTAMPTZ,
    effective_date      DATE,
    extracted_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    extraction_status   TEXT NOT NULL DEFAULT 'pending'
                            CHECK (extraction_status IN ('pending', 'extracted', 'partial', 'failed')),
    extraction_error    TEXT,
    metadata            JSONB NOT NULL DEFAULT '{}',
    UNIQUE (document_id, version_label, content_hash)
);

CREATE INDEX idx_doc_versions_hash ON document_versions (content_hash);
CREATE INDEX idx_doc_versions_status ON document_versions (approval_status, authority_class);

CREATE TABLE lineage_edges (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    from_version_id     UUID NOT NULL REFERENCES document_versions(id) ON DELETE CASCADE,
    to_version_id       UUID NOT NULL REFERENCES document_versions(id) ON DELETE CASCADE,
    relation_type       TEXT NOT NULL CHECK (relation_type IN (
                            'revision_of', 'duplicate_of', 'supersedes',
                            'references', 'implements', 'derived_from', 'conflicts_with'
                        )),
    confidence          NUMERIC(4,3) CHECK (confidence >= 0 AND confidence <= 1),
    evidence_note       TEXT,
    detected_by         TEXT NOT NULL,              -- agent_id or 'deterministic_hash'
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (from_version_id, to_version_id, relation_type)
);

CREATE TABLE document_chunks (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_version_id UUID NOT NULL REFERENCES document_versions(id) ON DELETE CASCADE,
    chunk_index         INT NOT NULL,
    section_path        TEXT,                       -- e.g. '4.2 > Processing Architecture'
    anchor_ref          TEXT,                       -- Heading anchor / page number / comment ID
    content             TEXT NOT NULL,
    token_count         INT NOT NULL,
    search_tsv          TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', coalesce(section_path, '') || ' ' || content)) STORED,
    embedding           vector(1536),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (document_version_id, chunk_index)
);

CREATE INDEX idx_chunks_tsv ON document_chunks USING GIN (search_tsv);
CREATE INDEX idx_chunks_embedding ON document_chunks USING hnsw (embedding vector_cosine_ops);

-- ─────────────────────────────────────────────────────────────
-- KNOWLEDGE GRAPH (RELATIONAL)
-- ─────────────────────────────────────────────────────────────
CREATE TABLE entities (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id          UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    entity_type         TEXT NOT NULL CHECK (entity_type IN (
                            'product', 'component', 'api', 'requirement',
                            'adr', 'database', 'integration', 'team', 'risk', 'jira_epic'
                        )),
    canonical_key       TEXT NOT NULL,
    name                TEXT NOT NULL,
    attributes          JSONB NOT NULL DEFAULT '{}',
    first_seen_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_verified_at    TIMESTAMPTZ,
    UNIQUE (product_id, entity_type, canonical_key)
);

CREATE TABLE entity_relationships (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id          UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    from_entity_id      UUID NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
    to_entity_id        UUID NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
    relation_type       TEXT NOT NULL,              -- 'depends_on', 'exposes', 'implements', 'documents', etc.
    source_version_id   UUID REFERENCES document_versions(id),
    confidence          NUMERIC(4,3),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ─────────────────────────────────────────────────────────────
-- WORKFLOW, ORCHESTRATION & AGENT REGISTRY
-- ─────────────────────────────────────────────────────────────
CREATE TABLE agent_definitions (
    id                  TEXT PRIMARY KEY,           -- e.g. 'version_intelligence_v1'
    role_number         INT NOT NULL CHECK (role_number BETWEEN 1 AND 19),
    name                TEXT NOT NULL,
    execution_kind      TEXT NOT NULL CHECK (execution_kind IN ('deterministic', 'llm', 'hybrid', 'service')),
    version             TEXT NOT NULL,
    description         TEXT NOT NULL,
    input_schema_ref    TEXT NOT NULL,
    output_schema_ref   TEXT NOT NULL,
    allowed_tools       TEXT[] NOT NULL DEFAULT '{}',
    permission_scope    TEXT[] NOT NULL DEFAULT '{}',
    timeout_seconds     INT NOT NULL DEFAULT 180,
    max_retries         INT NOT NULL DEFAULT 2,
    model_profile       TEXT,                       -- e.g. 'reasoning_high', 'extraction_fast', NULL
    is_enabled          BOOLEAN NOT NULL DEFAULT TRUE,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE research_runs (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id          UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    triggered_by        UUID REFERENCES users(id),
    trigger_type        TEXT NOT NULL CHECK (trigger_type IN ('manual', 'scheduled', 'change_event', 'section_regen')),
    operating_mode      TEXT NOT NULL CHECK (operating_mode IN (
                            'assisted', 'autonomous_research', 'governed_autonomous_publishing'
                        )),
    scope_config        JSONB NOT NULL DEFAULT '{}', -- selected connectors, historical depth, objectives
    status              TEXT NOT NULL CHECK (status IN (
                            'pending', 'running', 'paused', 'awaiting_approval',
                            'completed', 'completed_with_warnings', 'failed', 'cancelled'
                        )),
    current_stage       TEXT NOT NULL DEFAULT 'init',
    rework_count        INT NOT NULL DEFAULT 0,
    max_rework_loops    INT NOT NULL DEFAULT 2,
    token_budget        INT,
    tokens_used         INT NOT NULL DEFAULT 0,
    cost_usd_budget     NUMERIC(10,4),
    cost_usd_actual     NUMERIC(10,4) NOT NULL DEFAULT 0,
    is_mock_data        BOOLEAN NOT NULL DEFAULT FALSE,
    error_summary       TEXT,
    started_at          TIMESTAMPTZ,
    paused_at           TIMESTAMPTZ,
    finished_at         TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE workflow_checkpoints (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id              UUID NOT NULL REFERENCES research_runs(id) ON DELETE CASCADE,
    thread_id           TEXT NOT NULL,
    stage_name          TEXT NOT NULL,
    checkpoint_seq      INT NOT NULL,
    state_snapshot      JSONB NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (run_id, checkpoint_seq)
);

CREATE TABLE agent_executions (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id              UUID NOT NULL REFERENCES research_runs(id) ON DELETE CASCADE,
    agent_id            TEXT NOT NULL REFERENCES agent_definitions(id),
    parent_exec_id      UUID REFERENCES agent_executions(id),
    stage_name          TEXT NOT NULL,
    status              TEXT NOT NULL CHECK (status IN (
                            'queued', 'running', 'succeeded', 'failed', 'retrying', 'skipped', 'cancelled'
                        )),
    attempt_number      INT NOT NULL DEFAULT 1,
    input_payload       JSONB NOT NULL DEFAULT '{}',
    output_payload      JSONB,
    input_tokens        INT NOT NULL DEFAULT 0,
    output_tokens       INT NOT NULL DEFAULT 0,
    cost_usd            NUMERIC(10,5) NOT NULL DEFAULT 0,
    latency_ms          INT,
    error_code          TEXT,
    error_message       TEXT,
    started_at          TIMESTAMPTZ,
    finished_at         TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_agent_exec_run ON agent_executions (run_id, created_at);

-- ─────────────────────────────────────────────────────────────
-- EVIDENCE, FINDINGS, CONFLICTS & GAPS (TRACE + PLUMBLINE)
-- ─────────────────────────────────────────────────────────────
CREATE TABLE findings (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    finding_code        TEXT NOT NULL,              -- e.g. 'F-001'
    run_id              UUID NOT NULL REFERENCES research_runs(id) ON DELETE CASCADE,
    product_id          UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    component_id        UUID REFERENCES components(id),
    category            TEXT NOT NULL,              -- 'architecture', 'requirement', 'integration', 'api', 'security', 'ops'
    claim               TEXT NOT NULL,
    is_material         BOOLEAN NOT NULL DEFAULT TRUE,
    evidence_status     TEXT NOT NULL CHECK (evidence_status IN (
                            'verified', 'partially_verified', 'inferred', 'historical',
                            'conflicting', 'unsupported', 'needs_human_validation'
                        )),
    validity            TEXT NOT NULL CHECK (validity IN (
                            'current', 'historical', 'proposed', 'undocumented_impl', 'unknown'
                        )),
    confidence          NUMERIC(4,3) CHECK (confidence >= 0 AND confidence <= 1),
    confidence_method   TEXT,                       -- calibration formula / verification Basis
    review_status       TEXT NOT NULL DEFAULT 'pending'
                            CHECK (review_status IN ('pending', 'approved', 'challenged', 'rejected')),
    reviewer_notes      TEXT,
    created_by_agent    TEXT REFERENCES agent_definitions(id),
    verified_by_agent   TEXT REFERENCES agent_definitions(id),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (run_id, finding_code)
);

CREATE TABLE evidence_records (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    finding_id          UUID NOT NULL REFERENCES findings(id) ON DELETE CASCADE,
    document_version_id UUID NOT NULL REFERENCES document_versions(id),
    chunk_id            UUID REFERENCES document_chunks(id),
    source_section      TEXT,
    excerpt             TEXT NOT NULL,
    stance              TEXT NOT NULL CHECK (stance IN ('supports', 'contradicts', 'contextualises')),
    source_url          TEXT NOT NULL,
    retrieved_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE conflicts (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    conflict_code       TEXT NOT NULL,              -- e.g. 'C-001'
    run_id              UUID NOT NULL REFERENCES research_runs(id) ON DELETE CASCADE,
    product_id          UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    component_id        UUID REFERENCES components(id),
    severity            TEXT NOT NULL CHECK (severity IN ('critical', 'high', 'medium', 'low')),
    summary             TEXT NOT NULL,
    finding_a_id        UUID NOT NULL REFERENCES findings(id),
    finding_b_id        UUID NOT NULL REFERENCES findings(id),
    resolution_status   TEXT NOT NULL DEFAULT 'open'
                            CHECK (resolution_status IN ('open', 'acknowledged', 'resolved', 'escalated')),
    resolution_note     TEXT,
    resolved_by         UUID REFERENCES users(id),
    resolved_at         TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (run_id, conflict_code)
);

CREATE TABLE gaps (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    gap_code            TEXT NOT NULL,              -- e.g. 'G-001'
    run_id              UUID NOT NULL REFERENCES research_runs(id) ON DELETE CASCADE,
    product_id          UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    component_id        UUID REFERENCES components(id),
    category            TEXT NOT NULL CHECK (category IN (
                            'functional_req', 'nfr', 'architecture_doc', 'interface',
                            'dependency', 'api_spec', 'operations', 'contradictory_req',
                            'unexplained_impl', 'outdated_diagram', 'unverified_assumption', 'security'
                        )),
    severity            TEXT NOT NULL CHECK (severity IN ('critical', 'high', 'medium', 'low')),
    description         TEXT NOT NULL,
    supporting_evidence JSONB NOT NULL DEFAULT '[]',
    missing_evidence    TEXT NOT NULL,
    business_impact     TEXT NOT NULL,
    technical_impact    TEXT NOT NULL,
    confidence          NUMERIC(4,3),
    resolution_status   TEXT NOT NULL DEFAULT 'open'
                            CHECK (resolution_status IN ('open', 'proposed', 'accepted', 'closed', 'wont_fix')),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (run_id, gap_code)
);

CREATE TABLE resolution_proposals (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    gap_id              UUID NOT NULL REFERENCES gaps(id) ON DELETE CASCADE,
    proposal_kind       TEXT NOT NULL CHECK (proposal_kind IN ('evidence_backed_conclusion', 'recommendation')),
    proposal_text       TEXT NOT NULL,
    supporting_refs     JSONB NOT NULL DEFAULT '[]',
    confidence          NUMERIC(4,3),
    created_by_agent    TEXT REFERENCES agent_definitions(id),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ─────────────────────────────────────────────────────────────
-- DOSSIERS, DIAGRAMS, EXPORTS & QUALITY
-- ─────────────────────────────────────────────────────────────
CREATE TABLE dossiers (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id              UUID NOT NULL REFERENCES research_runs(id) ON DELETE CASCADE,
    product_id          UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    version_number      INT NOT NULL DEFAULT 1,
    title               TEXT NOT NULL,
    status              TEXT NOT NULL CHECK (status IN ('draft', 'in_review', 'approved', 'published', 'superseded')),
    evidence_manifest   JSONB NOT NULL DEFAULT '{}', -- Exact doc_version IDs + hashes used
    is_mock_data        BOOLEAN NOT NULL DEFAULT FALSE,
    generated_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (product_id, version_number)
);

CREATE TABLE dossier_sections (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    dossier_id          UUID NOT NULL REFERENCES dossiers(id) ON DELETE CASCADE,
    section_number      INT NOT NULL CHECK (section_number BETWEEN 1 AND 22),
    title               TEXT NOT NULL,
    content_markdown    TEXT NOT NULL,
    cited_finding_ids   UUID[] NOT NULL DEFAULT '{}',
    regeneration_count  INT NOT NULL DEFAULT 0,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (dossier_id, section_number)
);

CREATE TABLE diagrams (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    dossier_id          UUID NOT NULL REFERENCES dossiers(id) ON DELETE CASCADE,
    diagram_key         TEXT NOT NULL,
    diagram_type        TEXT NOT NULL,              -- 'c4_context', 'c4_container', 'sequence', 'deployment', etc.
    engine              TEXT NOT NULL CHECK (engine IN ('mermaid', 'plantuml')),
    source_code         TEXT NOT NULL,
    svg_object_key      TEXT,
    source_finding_ids  UUID[] NOT NULL DEFAULT '{}',
    validation_status   TEXT NOT NULL CHECK (validation_status IN ('valid', 'invalid', 'warning')),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (dossier_id, diagram_key)
);

CREATE TABLE export_artifacts (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    dossier_id          UUID NOT NULL REFERENCES dossiers(id) ON DELETE CASCADE,
    format              TEXT NOT NULL CHECK (format IN ('html', 'pdf', 'docx', 'markdown', 'diagram_bundle')),
    object_key          TEXT NOT NULL,
    content_hash        TEXT NOT NULL,
    byte_size           BIGINT NOT NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE quality_evaluations (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    dossier_id          UUID NOT NULL REFERENCES dossiers(id) ON DELETE CASCADE,
    run_id              UUID NOT NULL REFERENCES research_runs(id) ON DELETE CASCADE,
    profile_name        TEXT NOT NULL DEFAULT 'default',
    weights_snapshot    JSONB NOT NULL,
    dimension_scores    JSONB NOT NULL,             -- 8 dimensions (0-100 each)
    weighted_score      NUMERIC(5,2) NOT NULL,
    gates_passed        BOOLEAN NOT NULL,           -- FALSE if ANY critical gate fails
    critical_defects    INT NOT NULL DEFAULT 0,
    limitations_note    TEXT NOT NULL DEFAULT '',
    evaluated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE quality_gate_results (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    evaluation_id       UUID NOT NULL REFERENCES quality_evaluations(id) ON DELETE CASCADE,
    gate_key            TEXT NOT NULL,              -- e.g. 'no_unsupported_critical_claims'
    is_critical         BOOLEAN NOT NULL DEFAULT TRUE,
    passed              BOOLEAN NOT NULL,
    detail              TEXT NOT NULL,
    affected_refs       JSONB NOT NULL DEFAULT '[]'
);

-- ─────────────────────────────────────────────────────────────
-- GOVERNED PUBLISHING, MONITORING & AUDIT
-- ─────────────────────────────────────────────────────────────
CREATE TABLE publication_requests (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    dossier_id          UUID NOT NULL REFERENCES dossiers(id) ON DELETE CASCADE,
    target_connector_id UUID NOT NULL REFERENCES connectors(id),
    target_space_key    TEXT NOT NULL,
    target_tier         TEXT NOT NULL CHECK (target_tier IN ('draft_space', 'authoritative_space')),
    target_page_id      TEXT,                       -- Existing Confluence page if updating
    status              TEXT NOT NULL CHECK (status IN (
                            'pending_approval', 'approved', 'rejected', 'published', 'failed'
                        )),
    requested_by        UUID REFERENCES users(id),
    requested_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE publication_approvals (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id          UUID NOT NULL REFERENCES publication_requests(id) ON DELETE CASCADE,
    approver_user_id    UUID NOT NULL REFERENCES users(id),
    decision            TEXT NOT NULL CHECK (decision IN ('approved', 'rejected')),
    comment             TEXT,
    decided_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE published_pages (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id          UUID NOT NULL REFERENCES publication_requests(id),
    dossier_id          UUID NOT NULL REFERENCES dossiers(id),
    confluence_page_id  TEXT NOT NULL,
    confluence_version  INT NOT NULL,
    published_url       TEXT NOT NULL,
    published_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE change_events (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    product_id          UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    connector_id        UUID NOT NULL REFERENCES connectors(id),
    document_id         UUID REFERENCES documents(id),
    event_type          TEXT NOT NULL,              -- 'page_updated', 'issue_changed', 'file_revised'
    detected_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    payload             JSONB NOT NULL DEFAULT '{}'
);

CREATE TABLE impact_assessments (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    change_event_id     UUID NOT NULL REFERENCES change_events(id) ON DELETE CASCADE,
    material_impact     BOOLEAN NOT NULL,
    affected_components UUID[] NOT NULL DEFAULT '{}',
    summary             TEXT NOT NULL,
    triggered_run_id    UUID REFERENCES research_runs(id),
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Append-only immutable audit log
CREATE TABLE audit_logs (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_type          TEXT NOT NULL CHECK (actor_type IN ('user', 'agent', 'system')),
    actor_id            TEXT NOT NULL,
    action              TEXT NOT NULL,              -- e.g. 'run.started', 'publish.approved', 'acl.denied'
    resource_type       TEXT NOT NULL,
    resource_id         TEXT NOT NULL,
    run_id              UUID REFERENCES research_runs(id),
    metadata            JSONB NOT NULL DEFAULT '{}', -- Must be secret-redacted before insert
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_audit_resource ON audit_logs (resource_type, resource_id, created_at DESC);
CREATE INDEX idx_audit_run ON audit_logs (run_id, created_at);
```

---

## 3. Key Indexing & Retention Notes

- **ACL enforcement:** Every retrieval query includes `acl_principals && :user_principals OR cardinality(acl_principals) = 0` *(configurable default-deny policy for SharePoint/Confluence restricted items)*.
- **Append-only audit:** In production, grant `INSERT, SELECT` only (no `UPDATE`/`DELETE`) on `audit_logs` to the application DB role.
- **Temporal safety:** `document_versions` is never overwritten in place; new content hashes create new immutable version rows linked via `lineage_edges`.
- **Graph scale trigger:** Use PostgreSQL recursive CTEs on `lineage_edges` and `entity_relationships` for Release 1. Re-evaluate a dedicated graph store only if multi-hop traversals exceed ~250 ms at p95 under real production load.

---

## Addendum — Migration `0008_legacy_multi_source_github` (38 Tables Total)

- **`product_source_bindings` extensions:** `era_label`, `priority_weight` (default `1.00`), `since_date`, `until_date`, `max_revisions`, `include_patterns[]`, `exclude_patterns[]`, `enabled` (default `true`), `cursor_state` (`JSONB` per-binding resume cursor), `last_synced_at`, `last_sync_status`, `docs_indexed`.
- **`document_product_links` (new join table):** `(id, document_id FK, product_id FK, binding_id FK, link_reason, is_shared, created_at)` with `UNIQUE (document_id, product_id)` so shared enterprise docs link across 1..N products with zero duplicate storage.
- **`document_versions` extensions:** `era_label`, `source_binding_id` FK.
- Live PostgreSQL count: **37 domain tables + `alembic_version` = 38 tables**.
