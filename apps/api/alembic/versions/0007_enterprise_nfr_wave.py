"""Wave A/B/C Enterprise NFRs: platform_configs, tenant_id, hash-chained audit, performance indexes

Revision ID: 0007_enterprise_nfr_wave
Revises: 0006_publisher_monitoring
Create Date: 2026-12-28
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0007_enterprise_nfr_wave"
down_revision: Union[str, None] = "0006_publisher_monitoring"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Multi-replica durable platform config table (model overrides, governance & escalation policy)
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS platform_configs (
            config_key TEXT PRIMARY KEY,
            value JSONB NOT NULL DEFAULT '{}'::jsonb,
            updated_by TEXT,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )

    # 2. Multi-tenant readiness columns (default='default', backward-compatible)
    for table in ("products", "documents", "research_runs", "audit_logs"):
        op.execute(
            f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS tenant_id TEXT NOT NULL DEFAULT 'default';"
        )
        op.execute(
            f"CREATE INDEX IF NOT EXISTS idx_{table}_tenant ON {table} (tenant_id);"
        )

    # 3. Cryptographic hash-chain columns for tamper-evident audit logs
    op.execute("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS prev_hash TEXT;")
    op.execute("ALTER TABLE audit_logs ADD COLUMN IF NOT EXISTS record_hash TEXT;")

    # 4. Performance indexes for high-volume search, telemetry & audit reads
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_audit_created_desc ON audit_logs (created_at DESC);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_agent_exec_run_status ON agent_executions (run_id, status);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_doc_chunks_ver_idx ON document_chunks (document_version_id, chunk_index);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_research_runs_prod_created ON research_runs (product_id, created_at DESC);"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_research_runs_prod_created;")
    op.execute("DROP INDEX IF EXISTS idx_doc_chunks_ver_idx;")
    op.execute("DROP INDEX IF EXISTS idx_agent_exec_run_status;")
    op.execute("DROP INDEX IF EXISTS idx_audit_created_desc;")
    op.execute("ALTER TABLE audit_logs DROP COLUMN IF EXISTS record_hash;")
    op.execute("ALTER TABLE audit_logs DROP COLUMN IF EXISTS prev_hash;")
    for table in ("audit_logs", "research_runs", "documents", "products"):
        op.execute(f"DROP INDEX IF EXISTS idx_{table}_tenant;")
        op.execute(f"ALTER TABLE {table} DROP COLUMN IF EXISTS tenant_id;")
    op.execute("DROP TABLE IF EXISTS platform_configs;")
