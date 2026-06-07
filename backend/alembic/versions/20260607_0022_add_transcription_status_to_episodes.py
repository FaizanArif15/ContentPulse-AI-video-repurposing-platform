"""add transcription_status to episodes

Revision ID: 20260607_0022
Revises: 20260607_0021
Create Date: 2026-06-07
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260607_0022"
down_revision: str | None = "20260607_0021"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("episodes") as batch_op:
        batch_op.add_column(
            sa.Column("transcription_status", sa.String(64), nullable=False, server_default="idle")
        )


def downgrade() -> None:
    with op.batch_alter_table("episodes") as batch_op:
        batch_op.drop_column("transcription_status")
