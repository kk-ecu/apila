"""APILA Trace: lineage edges, knowledge graph entities, HNSW vector and FTS indexes

Revision ID: 0002_trace_graph
Revises: 0001_initial_core
Create Date: 2026-12-27
"""
from typing import Sequence, Union

from alembic import op

from app.core.db import Base
import app.models  # noqa: F401

revision: str = "0002_trace_graph"
down_revision: Union[str, None] = "0001_initial_core"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_name='document_chunks' AND column_name='search_tsv'
            ) THEN
                ALTER TABLE document_chunks
                ADD COLUMN search_tsv tsvector
                GENERATED ALWAYS AS (
                    to_tsvector('english', coalesce(section_path, '') || ' ' || content)
                ) STORED;
            END IF;
        END $$;
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS idx_chunks_tsv ON document_chunks USING GIN (search_tsv);")
    op.execute(
        "CREATE INDEX IF NOT EXISTS idx_chunks_embedding ON document_chunks USING hnsw (embedding vector_cosine_ops);"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS idx_chunks_embedding;")
    op.execute("DROP INDEX IF EXISTS idx_chunks_tsv;")
    op.execute("DROP TABLE IF EXISTS entity_relationships;")
    op.execute("DROP TABLE IF EXISTS entities;")
    op.execute("DROP TABLE IF EXISTS lineage_edges;")
