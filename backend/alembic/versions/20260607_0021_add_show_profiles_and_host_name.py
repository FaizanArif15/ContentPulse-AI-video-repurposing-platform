"""add show_profiles table and host_name to episode_contexts

Revision ID: 20260607_0021
Revises: 20260607_0020
Create Date: 2026-06-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260607_0021"
down_revision: str | None = "20260607_0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "show_profiles",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), unique=True, nullable=False),
        sa.Column("show_name", sa.String(255), nullable=True),
        sa.Column("show_tagline", sa.Text(), nullable=True),
        sa.Column("show_mission", sa.Text(), nullable=True),
        sa.Column("persistent_icp", sa.Text(), nullable=True),
        sa.Column("brand_voice", sa.Text(), nullable=True),
        sa.Column("content_goals", sa.Text(), nullable=True),
        sa.Column("content_avoid", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_show_profiles_user_id", "show_profiles", ["user_id"])

    with op.batch_alter_table("episode_contexts") as batch_op:
        batch_op.add_column(sa.Column("host_name", sa.String(255), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("episode_contexts") as batch_op:
        batch_op.drop_column("host_name")

    op.drop_index("ix_show_profiles_user_id", table_name="show_profiles")
    op.drop_table("show_profiles")
