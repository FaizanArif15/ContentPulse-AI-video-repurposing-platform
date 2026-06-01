"""move guest context to episode contexts

Revision ID: 20260601_0009
Revises: 20260601_0008
Create Date: 2026-06-01
"""

from collections.abc import Sequence
from datetime import UTC, datetime
import uuid

from loguru import logger
import sqlalchemy as sa
from alembic import op

revision: str = "20260601_0009"
down_revision: str | None = "20260601_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    logger.info("Moving guest fields into episode_contexts revision={}", revision)
    with op.batch_alter_table("episode_contexts") as batch_op:
        batch_op.add_column(sa.Column("guest_name", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("guest_role", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("guest_company", sa.String(length=255), nullable=True))

    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            """
            SELECT id, guest_name, guest_role, guest_company
            FROM episodes
            WHERE guest_name IS NOT NULL
               OR guest_role IS NOT NULL
               OR guest_company IS NOT NULL
            """
        )
    ).mappings()
    now = datetime.now(UTC)
    for row in rows:
        existing = connection.execute(
            sa.text("SELECT id FROM episode_contexts WHERE episode_id = :episode_id"),
            {"episode_id": row["id"]},
        ).scalar_one_or_none()
        values = {
            "episode_id": row["id"],
            "guest_name": row["guest_name"],
            "guest_role": row["guest_role"],
            "guest_company": row["guest_company"],
            "updated_at": now,
        }
        if existing:
            connection.execute(
                sa.text(
                    """
                    UPDATE episode_contexts
                    SET guest_name = :guest_name,
                        guest_role = :guest_role,
                        guest_company = :guest_company,
                        updated_at = :updated_at
                    WHERE episode_id = :episode_id
                    """
                ),
                values,
            )
        else:
            connection.execute(
                sa.text(
                    """
                    INSERT INTO episode_contexts (
                        id,
                        episode_id,
                        guest_name,
                        guest_role,
                        guest_company,
                        created_at,
                        updated_at
                    )
                    VALUES (
                        :id,
                        :episode_id,
                        :guest_name,
                        :guest_role,
                        :guest_company,
                        :created_at,
                        :updated_at
                    )
                    """
                ),
                {
                    **values,
                    "id": str(uuid.uuid4()),
                    "created_at": now,
                },
            )

    with op.batch_alter_table("episode_contexts") as batch_op:
        batch_op.drop_column("target_audience")
        batch_op.drop_column("audience_pain_points")
        batch_op.drop_column("business_objectives")
        batch_op.drop_column("editor_notes")

    with op.batch_alter_table("episodes") as batch_op:
        batch_op.drop_column("guest_name")
        batch_op.drop_column("guest_role")
        batch_op.drop_column("guest_company")
    logger.info("Moved guest fields into episode_contexts revision={}", revision)


def downgrade() -> None:
    logger.info("Moving guest fields back to episodes revision={}", revision)
    with op.batch_alter_table("episodes") as batch_op:
        batch_op.add_column(sa.Column("guest_name", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("guest_role", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("guest_company", sa.String(length=255), nullable=True))

    with op.batch_alter_table("episode_contexts") as batch_op:
        batch_op.add_column(sa.Column("target_audience", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("audience_pain_points", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("business_objectives", sa.Text(), nullable=True))
        batch_op.add_column(sa.Column("editor_notes", sa.Text(), nullable=True))

    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            """
            SELECT episode_id, guest_name, guest_role, guest_company
            FROM episode_contexts
            WHERE guest_name IS NOT NULL
               OR guest_role IS NOT NULL
               OR guest_company IS NOT NULL
            """
        )
    ).mappings()
    for row in rows:
        connection.execute(
            sa.text(
                """
                UPDATE episodes
                SET guest_name = :guest_name,
                    guest_role = :guest_role,
                    guest_company = :guest_company
                WHERE id = :episode_id
                """
            ),
            {
                "episode_id": row["episode_id"],
                "guest_name": row["guest_name"],
                "guest_role": row["guest_role"],
                "guest_company": row["guest_company"],
            },
        )

    with op.batch_alter_table("episode_contexts") as batch_op:
        batch_op.drop_column("guest_name")
        batch_op.drop_column("guest_role")
        batch_op.drop_column("guest_company")
    logger.info("Moved guest fields back to episodes revision={}", revision)
