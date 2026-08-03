"""add metadata provenance

Revision ID: 91b3c7d4e5f6
Revises: 7c1f4e8a9d20
Create Date: 2026-07-16 12:00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "91b3c7d4e5f6"
down_revision: Union[str, Sequence[str], None] = "7c1f4e8a9d20"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("fund_cache", sa.Column("metadata_attempted_at", sa.DateTime(), nullable=True))
    op.add_column("fund_cache", sa.Column("metadata_refreshed_at", sa.DateTime(), nullable=True))
    op.add_column("fund_cache", sa.Column("metadata_provenance", sa.JSON(), nullable=True))
    op.add_column("fund_cache", sa.Column("amfi_last_seen_at", sa.DateTime(), nullable=True))
    op.add_column("fund_cache", sa.Column("amfi_scheme_type", sa.String(length=50), nullable=True))
    op.add_column("fund_cache", sa.Column("amfi_category", sa.String(length=200), nullable=True))
    op.create_index(
        op.f("ix_fund_cache_metadata_attempted_at"),
        "fund_cache",
        ["metadata_attempted_at"],
        unique=False,
    )
    op.create_index(
        op.f("ix_fund_cache_amfi_last_seen_at"),
        "fund_cache",
        ["amfi_last_seen_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_fund_cache_amfi_last_seen_at"), table_name="fund_cache")
    op.drop_index(op.f("ix_fund_cache_metadata_attempted_at"), table_name="fund_cache")
    op.drop_column("fund_cache", "amfi_category")
    op.drop_column("fund_cache", "amfi_scheme_type")
    op.drop_column("fund_cache", "amfi_last_seen_at")
    op.drop_column("fund_cache", "metadata_provenance")
    op.drop_column("fund_cache", "metadata_refreshed_at")
    op.drop_column("fund_cache", "metadata_attempted_at")
