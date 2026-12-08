from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ShopifyCustomer(Base):
    __tablename__ = "shopify_customers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # e.g. "gid://shopify/Customer/1234567890"
    shopify_customer_gid: Mapped[str] = mapped_column(String(128), unique=True, index=True, nullable=False)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    display_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_login_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    patterns: Mapped[list["PatternRecord"]] = relationship(
        back_populates="owner",
        cascade="all, delete-orphan",
    )
    progress_records: Mapped[list["PatternProgressRecord"]] = relationship(
        back_populates="customer",
        cascade="all, delete-orphan",
    )


class PatternRecord(Base):
    __tablename__ = "patterns"

    # Matches UUID/string IDs like "16409bd9-f229-428d-b034-cceba67c6e26"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_customer_id: Mapped[int] = mapped_column(
        ForeignKey("shopify_customers.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    source_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pattern_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )

    owner: Mapped["ShopifyCustomer"] = relationship(back_populates="patterns")
    progress_records: Mapped[list["PatternProgressRecord"]] = relationship(
        back_populates="pattern",
        cascade="all, delete-orphan",
    )


class PatternProgressRecord(Base):
    __tablename__ = "pattern_progress"
    __table_args__ = (
        UniqueConstraint("pattern_id", "customer_id", name="uq_pattern_progress_pattern_customer"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pattern_id: Mapped[str] = mapped_column(
        ForeignKey("patterns.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    customer_id: Mapped[int] = mapped_column(
        ForeignKey("shopify_customers.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )

    # e.g. {"Section Name:1": true, "Section Name:2": false}
    completed_rows: Mapped[dict[str, bool]] = mapped_column(JSONB, default=dict, nullable=False)
    # e.g. {"Section Name:1": 120} (stitches completed up to end_sts)
    row_stitches_done: Mapped[dict[str, int]] = mapped_column(JSONB, default=dict, nullable=False)
    # e.g. {"Black": {"bg": "#000000", "text": "#ffffff"}}
    custom_palette: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    # Optional last-viewed filter/jump state
    ui_state: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )

    pattern: Mapped["PatternRecord"] = relationship(back_populates="progress_records")
    customer: Mapped["ShopifyCustomer"] = relationship(back_populates="progress_records")
