"""simplify clip candidates

Revision ID: 20260601_0012
Revises: 20260601_0011
Create Date: 2026-06-01
"""

from collections.abc import Sequence

from loguru import logger
import sqlalchemy as sa
from alembic import op

revision: str = "20260601_0012"
down_revision: str | None = "20260601_0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    logger.info("Simplifying clip candidates revision={}", revision)
    op.execute("UPDATE clip_candidates SET target_platform = 'highlights' WHERE target_platform = 'generic'")
    with op.batch_alter_table("clip_candidates") as batch_op:
        batch_op.drop_column("clip_type")
        batch_op.drop_column("purpose")
        batch_op.drop_column("moment_type")
        batch_op.drop_column("rank")
    logger.info("Simplified clip candidates revision={}", revision)


def downgrade() -> None:
    logger.info("Restoring clip candidate fields revision={}", revision)
    with op.batch_alter_table("clip_candidates") as batch_op:
        batch_op.add_column(sa.Column("clip_type", sa.String(length=64), nullable=False, server_default="short"))
        batch_op.add_column(sa.Column("purpose", sa.String(length=128), nullable=False, server_default="Generic"))
        batch_op.add_column(
            sa.Column("moment_type", sa.String(length=128), nullable=False, server_default="expert_insight")
        )
        batch_op.add_column(sa.Column("rank", sa.Integer(), nullable=False, server_default="0"))
    op.execute(
        """
        UPDATE clip_candidates
        SET clip_type = CASE WHEN target_platform = 'highlights' THEN 'highlight' ELSE 'short' END,
            purpose = CASE
                WHEN target_platform = 'tiktok' THEN 'TikTok'
                WHEN target_platform = 'instagram_reels' THEN 'Reels'
                WHEN target_platform = 'youtube_shorts' THEN 'YouTube Shorts'
                WHEN target_platform = 'linkedin' THEN 'LinkedIn'
                WHEN target_platform = 'highlights' THEN 'Highlight'
                ELSE 'Generic'
            END
        """
    )
    op.execute("UPDATE clip_candidates SET target_platform = 'generic' WHERE target_platform = 'highlights'")
    with op.batch_alter_table("clip_candidates") as batch_op:
        batch_op.alter_column("clip_type", server_default=None)
        batch_op.alter_column("purpose", server_default=None)
        batch_op.alter_column("moment_type", server_default=None)
        batch_op.alter_column("rank", server_default=None)
    logger.info("Restored clip candidate fields revision={}", revision)
