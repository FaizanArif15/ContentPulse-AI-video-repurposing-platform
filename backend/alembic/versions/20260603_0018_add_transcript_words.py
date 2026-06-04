"""add transcript_words table and speaker column to transcript_segments

Revision ID: 20260603_0018
Revises: 20260603_0017
Create Date: 2026-06-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from loguru import logger

revision: str = "20260603_0018"
down_revision: str | None = "20260603_0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    logger.info("Adding speaker column to transcript_segments revision={}", revision)
    with op.batch_alter_table("transcript_segments") as batch_op:
        batch_op.add_column(
            sa.Column("speaker", sa.String(length=255), nullable=True)
        )

    logger.info("Creating transcript_words table revision={}", revision)
    op.create_table(
        "transcript_words",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("episode_id", sa.String(length=36), sa.ForeignKey("episodes.id", ondelete="CASCADE"), nullable=False),
        sa.Column("segment_id", sa.String(length=36), sa.ForeignKey("transcript_segments.id", ondelete="SET NULL"), nullable=True),
        sa.Column("word", sa.String(length=512), nullable=False),
        sa.Column("start_seconds", sa.Float(), nullable=False),
        sa.Column("end_seconds", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_transcript_words_episode_id", "transcript_words", ["episode_id"])
    logger.info("Created transcript_words table revision={}", revision)


def downgrade() -> None:
    logger.info("Dropping transcript_words table revision={}", revision)
    op.drop_index("ix_transcript_words_episode_id", "transcript_words")
    op.drop_table("transcript_words")

    logger.info("Removing speaker column from transcript_segments revision={}", revision)
    with op.batch_alter_table("transcript_segments") as batch_op:
        batch_op.drop_column("speaker")
    logger.info("Downgrade complete revision={}", revision)
