import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.pattern import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ShopifyCustomer(Base):
    __tablename__ = "shopify_customers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # e.g. "gid://shopify/Customer/1234567890"
    shopify_customer_gid: Mapped[str] = mapped_column(
        String(128),
        unique=True,
        index=True,
        nullable=False,
    )
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    display_name: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Appstle membership tracking
    is_active_member: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    membership_tier: Mapped[str | None] = mapped_column(String(128), nullable=True)
    membership_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        nullable=False,
    )
    last_login_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        nullable=False,
    )

    progress_records: Mapped[list["PatternProgress"]] = relationship(
        back_populates="customer",
        cascade="all, delete-orphan",
    )


class PatternProgress(Base):
    __tablename__ = "pattern_progress"
    __table_args__ = (
        UniqueConstraint("pattern_id", "customer_id", name="uq_pattern_progress_pattern_customer"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pattern_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("patterns.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    customer_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("shopify_customers.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    # Matches data-row-key format: "{pattern_id}:{sec.name}:{row.row_number}"
    completed_rows: Mapped[dict[str, bool]] = mapped_column(JSONB, default=dict, nullable=False)
    # Per-row completed stitch counts up to end_sts
    row_stitches_done: Mapped[dict[str, int]] = mapped_column(JSONB, default=dict, nullable=False)
    # Custom yarn swatch overrides per color key
    custom_palette: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    # Optional filter / chart / jump state
    ui_state: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        onupdate=_utcnow,
        nullable=False,
    )

    pattern: Mapped["Pattern"] = relationship(back_populates="progress_records")
    customer: Mapped["ShopifyCustomer"] = relationship(back_populates="progress_records")
