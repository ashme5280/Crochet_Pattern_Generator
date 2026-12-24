"""add original_pdf_key to patterns

Revision ID: 07c7c83447b5
Revises: 6b649a53c2fe
Create Date: 2026-12-24
"""
from alembic import op
import sqlalchemy as sa

revision = "07c7c83447b5"
down_revision = "6b649a53c2fe"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "patterns",
        sa.Column("original_pdf_key", sa.String(length=512), nullable=True),
    )
    op.execute(
        """
        UPDATE patterns
        SET original_pdf_key = admin_overrides->>'original_pdf_key'
        WHERE original_pdf_key IS NULL
          AND admin_overrides ? 'original_pdf_key'
          AND NULLIF(BTRIM(admin_overrides->>'original_pdf_key'), '') IS NOT NULL
        """
    )


def downgrade() -> None:
    op.drop_column("patterns", "original_pdf_key")
