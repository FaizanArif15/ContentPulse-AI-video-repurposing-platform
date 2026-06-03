"""remove approval events table

Revision ID: 20260601_0015
Revises: 20260601_0014
Create Date: 2026-06-01
"""

from collections.abc import Sequence

from loguru import logger
import sqlalchemy as sa
from alembic import op

revision: str = "20260601_0015"
down_revision: str | None = "20260601_0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    logger.info("Removing approval events table revision={}", revision)
    op.drop_table("approval_events")
    logger.info("Removed approval events table revision={}", revision)


def downgrade() -> None:
    logger.info("Restoring approval events table revision={}", revision)
    op.create_table(
        "approval_events",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("clip_id", sa.String(length=36), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=False),
        sa.Column("user_name", sa.String(length=255), nullable=True),
        sa.Column("comments", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["clip_id"], ["clip_candidates.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    logger.info("Restored approval events table revision={}", revision)
