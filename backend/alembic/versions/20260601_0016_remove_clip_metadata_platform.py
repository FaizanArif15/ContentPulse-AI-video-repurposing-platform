"""remove clip metadata platform field

Revision ID: 20260601_0016
Revises: 20260601_0015
Create Date: 2026-06-01
"""

from collections.abc import Sequence

from loguru import logger
import sqlalchemy as sa
from alembic import op

revision: str = "20260601_0016"
down_revision: str | None = "20260601_0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    logger.info("Removing clip metadata platform field revision={}", revision)
    with op.batch_alter_table("clip_metadata") as batch_op:
        batch_op.drop_column("platform")
    logger.info("Removed clip metadata platform field revision={}", revision)


def downgrade() -> None:
    logger.info("Restoring clip metadata platform field revision={}", revision)
    with op.batch_alter_table("clip_metadata") as batch_op:
        batch_op.add_column(sa.Column("platform", sa.String(length=64), nullable=False, server_default=""))
    op.execute(
        """
        UPDATE clip_metadata
        SET platform = clip_candidates.target_platform
        FROM clip_candidates
        WHERE clip_metadata.clip_id = clip_candidates.id
        """
    )
    with op.batch_alter_table("clip_metadata") as batch_op:
        batch_op.alter_column("platform", server_default=None)
    logger.info("Restored clip metadata platform field revision={}", revision)
