"""add_auth_columns_to_user_profile

Revision ID: 0d1da3824ba5
Revises: 2a327f0e53fa
Create Date: 2026-02-22 04:29:42.009653

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0d1da3824ba5'
down_revision: Union[str, Sequence[str], None] = '2a327f0e53fa'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('user_profiles') as batch_op:
        batch_op.add_column(sa.Column('firebase_uid', sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column('display_name', sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column('email', sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column('photo_url', sa.String(length=500), nullable=True))
        batch_op.create_index('ix_user_profiles_firebase_uid', ['firebase_uid'], unique=True)


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('user_profiles') as batch_op:
        batch_op.drop_index('ix_user_profiles_firebase_uid')
        batch_op.drop_column('photo_url')
        batch_op.drop_column('email')
        batch_op.drop_column('display_name')
        batch_op.drop_column('firebase_uid')
