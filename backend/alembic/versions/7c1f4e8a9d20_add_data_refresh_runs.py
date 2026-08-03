"""add data refresh runs

Revision ID: 7c1f4e8a9d20
Revises: b7e4c12f9a31
Create Date: 2026-07-15 19:15:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7c1f4e8a9d20"
down_revision: Union[str, Sequence[str], None] = "b7e4c12f9a31"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "data_refresh_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("source", sa.String(length=50), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("official_nav_date", sa.DateTime(), nullable=True),
        sa.Column("funds_in_db", sa.Integer(), nullable=True),
        sa.Column("funds_matched", sa.Integer(), nullable=True),
        sa.Column("funds_updated", sa.Integer(), nullable=True),
        sa.Column("coverage_pct", sa.Float(), nullable=True),
        sa.Column("details", sa.JSON(), nullable=True),
        sa.Column("error", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_data_refresh_runs_source"),
        "data_refresh_runs",
        ["source"],
        unique=False,
    )
    op.create_index(
        op.f("ix_data_refresh_runs_status"),
        "data_refresh_runs",
        ["status"],
        unique=False,
    )
    op.create_index(
        op.f("ix_data_refresh_runs_started_at"),
        "data_refresh_runs",
        ["started_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_data_refresh_runs_started_at"), table_name="data_refresh_runs")
    op.drop_index(op.f("ix_data_refresh_runs_status"), table_name="data_refresh_runs")
    op.drop_index(op.f("ix_data_refresh_runs_source"), table_name="data_refresh_runs")
    op.drop_table("data_refresh_runs")
