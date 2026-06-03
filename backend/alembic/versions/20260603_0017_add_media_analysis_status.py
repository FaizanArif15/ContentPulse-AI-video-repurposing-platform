"""add media_analysis_status to episodes

Revision ID: 20260603_0017
Revises: 20260601_0016
Create Date: 2026-06-03
"""

from collections.abc import Sequence

from loguru import logger
import sqlalchemy as sa
from alembic import op

revision: str = "20260603_0017"
down_revision: str | None = "20260601_0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    logger.info("Adding media_analysis_status to episodes revision={}", revision)
    with op.batch_alter_table("episodes") as batch_op:
        batch_op.add_column(
            sa.Column("media_analysis_status", sa.String(length=64), nullable=False, server_default="none")
        )
    logger.info("Added media_analysis_status to episodes revision={}", revision)


def downgrade() -> None:
    logger.info("Removing media_analysis_status from episodes revision={}", revision)
    with op.batch_alter_table("episodes") as batch_op:
        batch_op.drop_column("media_analysis_status")
    logger.info("Removed media_analysis_status from episodes revision={}", revision)
