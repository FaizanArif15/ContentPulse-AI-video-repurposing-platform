"""add whisperx_segments table and migrate transcript_words FK

WhisperX output now writes to whisperx_segments instead of transcript_segments.
transcript_words.segment_id is replaced with whisperx_segment_id pointing at
the new table.

Revision ID: 20260604_0019
Revises: 20260603_0018
Create Date: 2026-06-04
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from loguru import logger

revision: str = "20260604_0019"
down_revision: str | None = "20260603_0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    logger.info("Creating whisperx_segments table revision={}", revision)
    op.create_table(
        "whisperx_segments",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "episode_id",
            sa.String(length=36),
            sa.ForeignKey("episodes.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("start_seconds", sa.Float(), nullable=False),
        sa.Column("end_seconds", sa.Float(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("speaker", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_whisperx_segments_episode_id", "whisperx_segments", ["episode_id"])
    logger.info("Created whisperx_segments table revision={}", revision)

    # Add new FK column on transcript_words pointing at whisperx_segments
    logger.info("Adding whisperx_segment_id column to transcript_words revision={}", revision)
    with op.batch_alter_table("transcript_words") as batch_op:
        batch_op.add_column(
            sa.Column(
                "whisperx_segment_id",
                sa.String(length=36),
                sa.ForeignKey("whisperx_segments.id", ondelete="SET NULL"),
                nullable=True,
            )
        )
        # Drop the old segment_id column that pointed at transcript_segments
        batch_op.drop_column("segment_id")
    logger.info("Migrated transcript_words FK revision={}", revision)


def downgrade() -> None:
    logger.info("Reverting transcript_words FK revision={}", revision)
    with op.batch_alter_table("transcript_words") as batch_op:
        batch_op.add_column(
            sa.Column(
                "segment_id",
                sa.String(length=36),
                sa.ForeignKey("transcript_segments.id", ondelete="SET NULL"),
                nullable=True,
            )
        )
        batch_op.drop_column("whisperx_segment_id")

    logger.info("Dropping whisperx_segments table revision={}", revision)
    op.drop_index("ix_whisperx_segments_episode_id", "whisperx_segments")
    op.drop_table("whisperx_segments")
    logger.info("Downgrade complete revision={}", revision)
