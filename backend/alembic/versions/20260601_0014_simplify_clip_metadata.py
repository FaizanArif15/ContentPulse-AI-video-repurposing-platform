"""simplify clip metadata

Revision ID: 20260601_0014
Revises: 20260601_0013
Create Date: 2026-06-01
"""

from collections.abc import Sequence

from loguru import logger
import sqlalchemy as sa
from alembic import op

revision: str = "20260601_0014"
down_revision: str | None = "20260601_0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    logger.info("Simplifying clip metadata revision={}", revision)
    with op.batch_alter_table("clip_metadata") as batch_op:
        batch_op.drop_column("hook")
        batch_op.drop_column("soft_cta")
        batch_op.drop_column("business_cta")
        batch_op.drop_column("pinned_comment")
        batch_op.drop_column("thumbnail_concepts")
        batch_op.drop_column("risk_flags")
    logger.info("Simplified clip metadata revision={}", revision)


def downgrade() -> None:
    logger.info("Restoring clip metadata fields revision={}", revision)
    with op.batch_alter_table("clip_metadata") as batch_op:
        batch_op.add_column(sa.Column("hook", sa.Text(), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("soft_cta", sa.Text(), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("business_cta", sa.Text(), nullable=False, server_default=""))
        batch_op.add_column(sa.Column("pinned_comment", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("thumbnail_concepts", sa.JSON(), nullable=False, server_default="[]"))
        batch_op.add_column(sa.Column("risk_flags", sa.JSON(), nullable=False, server_default="[]"))
    logger.info("Restored clip metadata fields revision={}", revision)
