"""add original_pdf_key to patterns

Revision ID: 625be199d9e3
Revises: 6b649a53c2fe
Create Date: 2026-12-24 12:47:47.561083

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '625be199d9e3'
down_revision: Union[str, Sequence[str], None] = '6b649a53c2fe'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
