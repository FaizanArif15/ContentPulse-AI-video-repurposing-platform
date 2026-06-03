"""remove export manifest field

Revision ID: 20260601_0013
Revises: 20260601_0012
Create Date: 2026-06-01
"""

from collections.abc import Sequence

from loguru import logger
import sqlalchemy as sa
from alembic import op

revision: str = "20260601_0013"
down_revision: str | None = "20260601_0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    logger.info("Removing export manifest field revision={}", revision)
    with op.batch_alter_table("export_packs") as batch_op:
        batch_op.drop_column("manifest")
    logger.info("Removed export manifest field revision={}", revision)


def downgrade() -> None:
    logger.info("Restoring export manifest field revision={}", revision)
    with op.batch_alter_table("export_packs") as batch_op:
        batch_op.add_column(sa.Column("manifest", sa.JSON(), nullable=True))
    logger.info("Restored export manifest field revision={}", revision)
