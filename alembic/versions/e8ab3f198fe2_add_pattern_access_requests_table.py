"""add pattern_access_requests table

Revision ID: e8ab3f198fe2
Revises: 07c7c83447b5
Create Date: 2026-12-26 16:44:00.910438

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e8ab3f198fe2'
down_revision: Union[str, Sequence[str], None] = '07c7c83447b5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'pattern_access_requests',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('customer_id', sa.Integer(), nullable=True),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('email', sa.String(length=320), nullable=False),
        sa.Column('purchase_source', sa.String(length=64), nullable=False),
        sa.Column('order_number', sa.String(length=128), nullable=False),
        sa.Column('notes', sa.Text(), nullable=True),
        sa.Column('status', sa.String(length=32), server_default=sa.text("'unreviewed'"), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['customer_id'], ['shopify_customers.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_pattern_access_requests_customer_id'), 'pattern_access_requests', ['customer_id'], unique=False)
    op.create_index(op.f('ix_pattern_access_requests_email'), 'pattern_access_requests', ['email'], unique=False)
    op.create_index(op.f('ix_pattern_access_requests_status'), 'pattern_access_requests', ['status'], unique=False)
    op.create_index('ix_pattern_access_requests_status_created', 'pattern_access_requests', ['status', 'created_at'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_pattern_access_requests_status_created', table_name='pattern_access_requests')
    op.drop_index(op.f('ix_pattern_access_requests_status'), table_name='pattern_access_requests')
    op.drop_index(op.f('ix_pattern_access_requests_email'), table_name='pattern_access_requests')
    op.drop_index(op.f('ix_pattern_access_requests_customer_id'), table_name='pattern_access_requests')
    op.drop_table('pattern_access_requests')
