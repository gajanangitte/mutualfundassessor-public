"""add transactions snapshots and sip fields

Revision ID: 2a327f0e53fa
Revises: 44bde1287a15
Create Date: 2026-02-21 23:43:53.158948

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '2a327f0e53fa'
down_revision: Union[str, Sequence[str], None] = '44bde1287a15'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # New tables
    op.create_table('transactions',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('holding_id', sa.Integer(), nullable=False),
        sa.Column('txn_date', sa.Date(), nullable=False),
        sa.Column('txn_type', sa.String(length=10), nullable=False),
        sa.Column('amount', sa.Float(), nullable=False),
        sa.Column('nav', sa.Float(), nullable=True),
        sa.Column('units', sa.Float(), nullable=True),
        sa.Column('is_auto', sa.Boolean(), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['holding_id'], ['portfolio_holdings.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_table('portfolio_snapshots',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('snapshot_date', sa.Date(), nullable=False),
        sa.Column('total_invested', sa.Float(), nullable=False),
        sa.Column('total_current_value', sa.Float(), nullable=False),
        sa.Column('total_gain', sa.Float(), nullable=False),
        sa.Column('total_gain_pct', sa.Float(), nullable=False),
        sa.Column('num_holdings', sa.Integer(), nullable=False),
        sa.Column('per_fund', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['user_profiles.id']),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_portfolio_snapshots_snapshot_date'), 'portfolio_snapshots', ['snapshot_date'], unique=False)
    # New columns on portfolio_holdings
    op.add_column('portfolio_holdings', sa.Column('sip_day', sa.Integer(), nullable=True))
    op.add_column('portfolio_holdings', sa.Column('sip_active', sa.Boolean(), nullable=True))
    op.add_column('portfolio_holdings', sa.Column('sip_start_date', sa.DateTime(), nullable=True))
    op.add_column('portfolio_holdings', sa.Column('sip_end_date', sa.DateTime(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('portfolio_holdings', 'sip_end_date')
    op.drop_column('portfolio_holdings', 'sip_start_date')
    op.drop_column('portfolio_holdings', 'sip_active')
    op.drop_column('portfolio_holdings', 'sip_day')
    op.drop_index(op.f('ix_portfolio_snapshots_snapshot_date'), table_name='portfolio_snapshots')
    op.drop_table('portfolio_snapshots')
    op.drop_table('transactions')
