"""remove transcript speaker field

Revision ID: 20260601_0011
Revises: 20260601_0010
Create Date: 2026-06-01
"""

from collections.abc import Sequence

from loguru import logger
import sqlalchemy as sa
from alembic import op

revision: str = "20260601_0011"
down_revision: str | None = "20260601_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    logger.info("Removing transcript speaker field revision={}", revision)
    with op.batch_alter_table("transcript_segments") as batch_op:
        batch_op.drop_column("speaker")
    logger.info("Removed transcript speaker field revision={}", revision)


def downgrade() -> None:
    logger.info("Restoring transcript speaker field revision={}", revision)
    with op.batch_alter_table("transcript_segments") as batch_op:
        batch_op.add_column(sa.Column("speaker", sa.String(length=255), nullable=True))
    logger.info("Restored transcript speaker field revision={}", revision)
