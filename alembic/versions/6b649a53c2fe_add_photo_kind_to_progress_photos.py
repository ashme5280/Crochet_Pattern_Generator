"""add photo_kind to progress_photos

Revision ID: 6b649a53c2fe
Revises: 32c81bdc1f87
Create Date: 2026-12-23 14:50:17.514498

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '6b649a53c2fe'
down_revision: Union[str, Sequence[str], None] = '32c81bdc1f87'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    photo_kind_enum = sa.Enum("progress", "finished", name="photo_kind")
    photo_kind_enum.create(op.get_bind(), checkfirst=True)
    op.add_column(
        "progress_photos",
        sa.Column(
            "photo_kind",
            sa.Enum("progress", "finished", name="photo_kind", create_type=False),
            server_default="progress",
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("progress_photos", "photo_kind")
    photo_kind_enum = sa.Enum("progress", "finished", name="photo_kind")
    photo_kind_enum.drop(op.get_bind(), checkfirst=True)
