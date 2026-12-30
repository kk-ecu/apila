"""Initial APILA core platform schema with pgvector

Revision ID: 0001_initial_core
Revises:
Create Date: 2026-12-27
"""
from typing import Sequence, Union

from alembic import op

from app.core.db import Base
import app.models  # noqa: F401

revision: str = "0001_initial_core"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto;")
    op.execute("CREATE EXTENSION IF NOT EXISTS vector;")
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
