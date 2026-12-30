"""Phase 6: agent_executions, findings, and evidence_records

Revision ID: 0003_agent_workforce
Revises: 0002_trace_graph
Create Date: 2026-12-27
"""
from typing import Sequence, Union

from alembic import op

from app.core.db import Base
import app.models  # noqa: F401

revision: str = "0003_agent_workforce"
down_revision: Union[str, None] = "0002_trace_graph"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS evidence_records;")
    op.execute("DROP TABLE IF EXISTS findings;")
    op.execute("DROP TABLE IF EXISTS agent_executions;")
