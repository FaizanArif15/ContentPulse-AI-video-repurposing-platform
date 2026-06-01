"""remove transcript confidence field

Revision ID: 20260601_0008
Revises: 20260601_0007
Create Date: 2026-06-01
"""

from collections.abc import Sequence

from loguru import logger
import sqlalchemy as sa
from alembic import op

revision: str = "20260601_0008"
down_revision: str | None = "20260601_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    logger.info("Removing transcript confidence field revision={}", revision)
    with op.batch_alter_table("transcript_segments") as batch_op:
        batch_op.drop_column("confidence")
    logger.info("Removed transcript confidence field revision={}", revision)


def downgrade() -> None:
    logger.info("Restoring transcript confidence field revision={}", revision)
    with op.batch_alter_table("transcript_segments") as batch_op:
        batch_op.add_column(sa.Column("confidence", sa.Float(), nullable=True))
    logger.info("Restored transcript confidence field revision={}", revision)
