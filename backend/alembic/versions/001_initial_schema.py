"""initial schema

Revision ID: 001_initial
Revises: 
Create Date: 2026-02-21 15:42:36.168127

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '001_initial'
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Create user_profiles table
    op.create_table(
        'user_profiles',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('monthly_salary', sa.Float(), nullable=False),
        sa.Column('monthly_commitment', sa.Float(), nullable=False),
        sa.Column('risk_tolerance', sa.String(50), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )

    # Create user_goals table
    op.create_table(
        'user_goals',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('goal_type', sa.String(50), nullable=False),
        sa.Column('target_amount', sa.Float(), nullable=False),
        sa.Column('timeline_years', sa.Integer(), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['user_profiles.id'], ),
        sa.PrimaryKeyConstraint('id')
    )

    # Create portfolio_holdings table
    op.create_table(
        'portfolio_holdings',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('scheme_code', sa.String(20), nullable=False),
        sa.Column('scheme_name', sa.String(500), nullable=False),
        sa.Column('units', sa.Float(), nullable=False),
        sa.Column('purchase_date', sa.DateTime(), nullable=True),
        sa.Column('purchase_nav', sa.Float(), nullable=True),
        sa.Column('invested_amount', sa.Float(), nullable=False),
        sa.Column('is_sip', sa.Boolean(), nullable=False),
        sa.Column('sip_amount', sa.Float(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['user_profiles.id'], ),
        sa.PrimaryKeyConstraint('id')
    )

    # Create fund_cache table
    op.create_table(
        'fund_cache',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('scheme_code', sa.String(20), nullable=False),
        sa.Column('scheme_name', sa.String(500), nullable=False),
        sa.Column('amc', sa.String(200), nullable=True),
        sa.Column('category', sa.String(100), nullable=True),
        sa.Column('sub_category', sa.String(100), nullable=True),
        sa.Column('scheme_type', sa.String(50), nullable=True),
        sa.Column('latest_nav', sa.Float(), nullable=True),
        sa.Column('nav_date', sa.DateTime(), nullable=True),
        sa.Column('return_1y', sa.Float(), nullable=True),
        sa.Column('return_3y', sa.Float(), nullable=True),
        sa.Column('return_5y', sa.Float(), nullable=True),
        sa.Column('return_10y', sa.Float(), nullable=True),
        sa.Column('expense_ratio', sa.Float(), nullable=True),
        sa.Column('aum_cr', sa.Float(), nullable=True),
        sa.Column('sharpe_ratio', sa.Float(), nullable=True),
        sa.Column('sortino_ratio', sa.Float(), nullable=True),
        sa.Column('std_deviation', sa.Float(), nullable=True),
        sa.Column('beta', sa.Float(), nullable=True),
        sa.Column('alpha', sa.Float(), nullable=True),
        sa.Column('max_drawdown', sa.Float(), nullable=True),
        sa.Column('treynor_ratio', sa.Float(), nullable=True),
        sa.Column('information_ratio', sa.Float(), nullable=True),
        sa.Column('r_squared', sa.Float(), nullable=True),
        sa.Column('upside_capture', sa.Float(), nullable=True),
        sa.Column('downside_capture', sa.Float(), nullable=True),
        sa.Column('tracking_error', sa.Float(), nullable=True),
        sa.Column('fund_manager', sa.String(200), nullable=True),
        sa.Column('fund_manager_tenure_years', sa.Float(), nullable=True),
        sa.Column('fund_manager_num_funds', sa.Integer(), nullable=True),
        sa.Column('fund_manager_change_count', sa.Integer(), nullable=True),
        sa.Column('portfolio_turnover', sa.Float(), nullable=True),
        sa.Column('exit_load', sa.String(200), nullable=True),
        sa.Column('lock_in_period', sa.String(100), nullable=True),
        sa.Column('expense_ratio_category_avg', sa.Float(), nullable=True),
        sa.Column('style_drift_score', sa.Float(), nullable=True),
        sa.Column('consistency_metrics', sa.JSON(), nullable=True),
        sa.Column('rating_value_research', sa.Integer(), nullable=True),
        sa.Column('rating_moneycontrol', sa.Float(), nullable=True),
        sa.Column('risk_grade', sa.String(50), nullable=True),
        sa.Column('return_grade', sa.String(50), nullable=True),
        sa.Column('top_holdings', sa.JSON(), nullable=True),
        sa.Column('sector_allocation', sa.JSON(), nullable=True),
        sa.Column('market_cap_allocation', sa.JSON(), nullable=True),
        sa.Column('historical_nav', sa.JSON(), nullable=True),
        sa.Column('last_refreshed', sa.DateTime(), nullable=False),
        sa.Column('data_sources', sa.JSON(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('scheme_code')
    )
    op.create_index('ix_fund_cache_scheme_code', 'fund_cache', ['scheme_code'], unique=False)

    # Create analysis_history table
    op.create_table(
        'analysis_history',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('analysis_type', sa.String(50), nullable=False),
        sa.Column('scheme_code', sa.String(20), nullable=True),
        sa.Column('input_data', sa.JSON(), nullable=True),
        sa.Column('result', sa.JSON(), nullable=False),
        sa.Column('ai_provider', sa.String(50), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id')
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('analysis_history')
    op.drop_table('fund_cache')
    op.drop_table('portfolio_holdings')
    op.drop_table('user_goals')
    op.drop_table('user_profiles')
