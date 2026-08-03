"""add notification preferences

Revision ID: b7e4c12f9a31
Revises: ed55e03aba41
Create Date: 2026-07-14 12:55:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b7e4c12f9a31"
down_revision: Union[str, Sequence[str], None] = "ed55e03aba41"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("user_profiles") as batch_op:
        batch_op.add_column(
            sa.Column(
                "weekly_digest_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch_op.add_column(
            sa.Column(
                "nav_alerts_enabled",
                sa.Boolean(),
                nullable=False,
                server_default=sa.true(),
            )
        )
        batch_op.add_column(
            sa.Column("last_digest_sent_at", sa.DateTime(), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("user_profiles") as batch_op:
        batch_op.drop_column("last_digest_sent_at")
        batch_op.drop_column("nav_alerts_enabled")
        batch_op.drop_column("weekly_digest_enabled")
