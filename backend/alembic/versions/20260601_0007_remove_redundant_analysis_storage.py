"""remove redundant analysis storage

Revision ID: 20260601_0007
Revises: 20260531_0006
Create Date: 2026-06-01
"""

from collections.abc import Sequence

from loguru import logger
import sqlalchemy as sa
from alembic import op

revision: str = "20260601_0007"
down_revision: str | None = "20260531_0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    logger.info("Removing redundant analysis storage revision={}", revision)
    op.drop_table("clip_scores")
    with op.batch_alter_table("clip_candidates") as batch_op:
        batch_op.drop_column("analysis_run_id")
        batch_op.drop_column("duration_seconds")
    op.drop_table("analysis_runs")
    with op.batch_alter_table("assets") as batch_op:
        batch_op.drop_column("tags")
    with op.batch_alter_table("episode_contexts") as batch_op:
        batch_op.drop_column("preferred_platforms")
    logger.info("Removed redundant analysis storage revision={}", revision)


def downgrade() -> None:
    logger.info("Restoring redundant analysis storage revision={}", revision)
    with op.batch_alter_table("episode_contexts") as batch_op:
        batch_op.add_column(sa.Column("preferred_platforms", sa.JSON(), nullable=True))
    with op.batch_alter_table("assets") as batch_op:
        batch_op.add_column(sa.Column("tags", sa.JSON(), nullable=True))
    op.create_table(
        "analysis_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("episode_id", sa.String(length=36), nullable=False),
        sa.Column("mode", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=64), nullable=False),
        sa.Column("request", sa.JSON(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["episode_id"], ["episodes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("clip_candidates") as batch_op:
        batch_op.add_column(sa.Column("analysis_run_id", sa.String(length=36), nullable=True))
        batch_op.add_column(sa.Column("duration_seconds", sa.Float(), nullable=True))
        batch_op.create_foreign_key(
            "clip_candidates_analysis_run_id_fkey",
            "analysis_runs",
            ["analysis_run_id"],
            ["id"],
            ondelete="CASCADE",
        )
    op.create_table(
        "clip_scores",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("clip_id", sa.String(length=36), nullable=False),
        sa.Column("total_score", sa.Integer(), nullable=False),
        sa.Column("icp_relevance", sa.Integer(), nullable=False),
        sa.Column("tkxel_alignment", sa.Integer(), nullable=False),
        sa.Column("hook_strength", sa.Integer(), nullable=False),
        sa.Column("virality_potential", sa.Integer(), nullable=False),
        sa.Column("business_value", sa.Integer(), nullable=False),
        sa.Column("guest_authority", sa.Integer(), nullable=False),
        sa.Column("topic_fit", sa.Integer(), nullable=False),
        sa.Column("audio_confidence", sa.Integer(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["clip_id"], ["clip_candidates.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("clip_id"),
    )
    logger.info("Restored redundant analysis storage revision={}", revision)
