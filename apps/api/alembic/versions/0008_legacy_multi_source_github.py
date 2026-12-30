"""Legacy multi-source 1-to-many bindings, era controls, persisted cursors & shared document links

Revision ID: 0008_legacy_multi_source_github
Revises: 0007_enterprise_nfr_wave
Create Date: 2026-12-30
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0008_legacy_multi_source_github"
down_revision: Union[str, None] = "0007_enterprise_nfr_wave"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Highly configurable ProductSourceBinding columns (all optional/defaulted for 1-to-many & 30+ yr estates)
    op.execute(
        """
        ALTER TABLE product_source_bindings
            ADD COLUMN IF NOT EXISTS era_label TEXT,
            ADD COLUMN IF NOT EXISTS priority_weight NUMERIC(4,2) NOT NULL DEFAULT 1.00,
            ADD COLUMN IF NOT EXISTS since_date DATE,
            ADD COLUMN IF NOT EXISTS until_date DATE,
            ADD COLUMN IF NOT EXISTS max_revisions INTEGER,
            ADD COLUMN IF NOT EXISTS include_patterns TEXT[] NOT NULL DEFAULT '{}'::text[],
            ADD COLUMN IF NOT EXISTS exclude_patterns TEXT[] NOT NULL DEFAULT '{}'::text[],
            ADD COLUMN IF NOT EXISTS enabled BOOLEAN NOT NULL DEFAULT TRUE,
            ADD COLUMN IF NOT EXISTS cursor_state JSONB NOT NULL DEFAULT '{}'::jsonb,
            ADD COLUMN IF NOT EXISTS last_synced_at TIMESTAMPTZ,
            ADD COLUMN IF NOT EXISTS last_sync_status TEXT,
            ADD COLUMN IF NOT EXISTS docs_indexed INTEGER NOT NULL DEFAULT 0;
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_bindings_product_enabled ON product_source_bindings (product_id, enabled, priority_weight DESC);"
    )

    # 2. Many-to-many join table so shared platform/security docs link to 1..N products without duplicating storage
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS document_product_links (
            id UUID PRIMARY KEY,
            document_id UUID NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
            product_id UUID NOT NULL REFERENCES products(id) ON DELETE CASCADE,
            binding_id UUID REFERENCES product_source_bindings(id) ON DELETE SET NULL,
            link_reason TEXT NOT NULL DEFAULT 'primary',
            is_shared BOOLEAN NOT NULL DEFAULT FALSE,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT uq_doc_product_link UNIQUE (document_id, product_id)
        );
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_doc_prod_links_product ON document_product_links (product_id);"
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_doc_prod_links_document ON document_product_links (document_id);"
    )

    # 3. Backfill existing documents into document_product_links idempotently
    op.execute(
        """
        INSERT INTO document_product_links (id, document_id, product_id, link_reason, is_shared)
        SELECT gen_random_uuid(), d.id, d.product_id, 'primary', FALSE
        FROM documents d
        WHERE d.product_id IS NOT NULL
        ON CONFLICT (document_id, product_id) DO NOTHING;
        """
    )

    # 4. Tag document_versions with optional era_label & source_binding_id for instant era timeline queries
    op.execute(
        """
        ALTER TABLE document_versions
            ADD COLUMN IF NOT EXISTS era_label TEXT,
            ADD COLUMN IF NOT EXISTS source_binding_id UUID REFERENCES product_source_bindings(id) ON DELETE SET NULL;
        """
    )
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_doc_versions_era ON document_versions (era_label);"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_doc_versions_era;")
    op.execute("ALTER TABLE document_versions DROP COLUMN IF EXISTS source_binding_id;")
    op.execute("ALTER TABLE document_versions DROP COLUMN IF EXISTS era_label;")
    op.execute("DROP TABLE IF EXISTS document_product_links;")
    op.execute("DROP INDEX IF EXISTS idx_bindings_product_enabled;")
    for col in (
        "era_label",
        "priority_weight",
        "since_date",
        "until_date",
        "max_revisions",
        "include_patterns",
        "exclude_patterns",
        "enabled",
        "cursor_state",
        "last_synced_at",
        "last_sync_status",
        "docs_indexed",
    ):
        op.execute(f"ALTER TABLE product_source_bindings DROP COLUMN IF EXISTS {col};")
