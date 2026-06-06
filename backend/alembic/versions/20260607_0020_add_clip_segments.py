"""add segments column to clip_candidates

Allows LLM to select non-contiguous clip segments that are stitched
together at render time via FFmpeg concat filter.

Revision ID: 20260607_0020
Revises: 20260604_0019
Create Date: 2026-06-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260607_0020"
down_revision: str | None = "20260604_0019"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("clip_candidates") as batch_op:
        batch_op.add_column(sa.Column("segments", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("clip_candidates") as batch_op:
        batch_op.drop_column("segments")
