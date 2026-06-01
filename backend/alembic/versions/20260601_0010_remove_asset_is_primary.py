"""remove asset is_primary field

Revision ID: 20260601_0010
Revises: 20260601_0009
Create Date: 2026-06-01
"""

from collections.abc import Sequence

from loguru import logger
import sqlalchemy as sa
from alembic import op

revision: str = "20260601_0010"
down_revision: str | None = "20260601_0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    logger.info("Removing asset is_primary field revision={}", revision)
    with op.batch_alter_table("assets") as batch_op:
        batch_op.drop_column("is_primary")
    logger.info("Removed asset is_primary field revision={}", revision)


def downgrade() -> None:
    logger.info("Restoring asset is_primary field revision={}", revision)
    with op.batch_alter_table("assets") as batch_op:
        batch_op.add_column(sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.false()))
    with op.batch_alter_table("assets") as batch_op:
        batch_op.alter_column("is_primary", server_default=None)
    logger.info("Restored asset is_primary field revision={}", revision)
