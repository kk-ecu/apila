"""Phase 8: Document Studio (dossiers, dossier_sections, diagrams, export_artifacts)

Revision ID: 0005_document_studio
Revises: 0004_plumbline_quality
Create Date: 2026-12-27
"""
from typing import Sequence, Union

from alembic import op

from app.core.db import Base
import app.models  # noqa: F401

revision: str = "0005_document_studio"
down_revision: Union[str, None] = "0004_plumbline_quality"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS export_artifacts;")
    op.execute("DROP TABLE IF EXISTS diagrams;")
    op.execute("DROP TABLE IF EXISTS dossier_sections;")
    op.execute("DROP TABLE IF EXISTS dossiers;")
