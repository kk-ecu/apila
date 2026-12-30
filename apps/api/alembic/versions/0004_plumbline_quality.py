"""Phase 7: APILA Plumbline conflicts, gaps, resolution_proposals, quality_evaluations, quality_gate_results

Revision ID: 0004_plumbline_quality
Revises: 0003_agent_workforce
Create Date: 2026-12-27
"""
from typing import Sequence, Union

from alembic import op

from app.core.db import Base
import app.models  # noqa: F401

revision: str = "0004_plumbline_quality"
down_revision: Union[str, None] = "0003_agent_workforce"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS quality_gate_results;")
    op.execute("DROP TABLE IF EXISTS quality_evaluations;")
    op.execute("DROP TABLE IF EXISTS resolution_proposals;")
    op.execute("DROP TABLE IF EXISTS gaps;")
    op.execute("DROP TABLE IF EXISTS conflicts;")
