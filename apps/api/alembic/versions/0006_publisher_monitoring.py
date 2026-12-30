"""Phase 9: Governed Confluence publisher & Continuous Product Intelligence monitoring

Revision ID: 0006_publisher_monitoring
Revises: 0005_document_studio
Create Date: 2026-12-27
"""
from typing import Sequence, Union

from alembic import op

from app.core.db import Base
import app.models  # noqa: F401

revision: str = "0006_publisher_monitoring"
down_revision: Union[str, None] = "0005_document_studio"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS impact_assessments;")
    op.execute("DROP TABLE IF EXISTS change_events;")
    op.execute("DROP TABLE IF EXISTS published_pages;")
    op.execute("DROP TABLE IF EXISTS publication_approvals;")
    op.execute("DROP TABLE IF EXISTS publication_requests;")
