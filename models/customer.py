import enum
import uuid
from datetime import datetime, timezone
from typing import Any
from sqlalchemy import (
    Boolean,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from models.pattern import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PhotoVisibility(str, enum.Enum):
    PRIVATE = "private"
    PUBLIC = "public"


class PhotoKind(str, enum.Enum):
    PROGRESS = "progress"   # WIP / in-progress row snapshot
    FINISHED = "finished"   # Completed FO (Finished Object)


class ModerationStatus(str, enum.Enum):
    NOT_APPLICABLE = "not_applicable"  # Used when visibility == private
    PENDING = "pending"                # Default when visibility == public
    APPROVED = "approved"
    REJECTED = "rejected"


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
    community_nickname: Mapped[str | None] = mapped_column(String(80), nullable=True)
    show_nickname_in_gallery: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    is_admin: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=text("false"),
    )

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
    progress_photos: Mapped[list["ProgressPhoto"]] = relationship(
        back_populates="customer",
        foreign_keys="ProgressPhoto.customer_id",
        cascade="all, delete-orphan",
    )
    access_requests: Mapped[list["PatternAccessRequest"]] = relationship(
        back_populates="customer",
        foreign_keys="PatternAccessRequest.customer_id",
    )

    def gallery_byline(self, is_uploader_admin: bool = False) -> str:
        nickname = (self.community_nickname or "").strip()
        if self.show_nickname_in_gallery and nickname:
            return f"By {nickname}"
        if is_uploader_admin or self.is_admin:
            return "By Admin"
        return "By member"


class PatternAccessRequest(Base):
    __tablename__ = "pattern_access_requests"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    customer_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("shopify_customers.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(320), nullable=False, index=True)
    purchase_source: Mapped[str] = mapped_column(String(64), nullable=False)
    order_number: Mapped[str] = mapped_column(String(128), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="unreviewed",
        server_default=text("'unreviewed'"),
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        nullable=False,
    )

    customer: Mapped["ShopifyCustomer | None"] = relationship(
        back_populates="access_requests",
        foreign_keys=[customer_id],
    )

    __table_args__ = (
        Index("ix_pattern_access_requests_status_created", "status", "created_at"),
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


class ProgressPhoto(Base):
    __tablename__ = "progress_photos"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    pattern_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("patterns.id", ondelete="CASCADE"), nullable=False
    )
    customer_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("shopify_customers.id", ondelete="CASCADE"), nullable=False
    )

    # Private S3 / R2 object key (e.g., "progress/{pattern_id}/{customer_id}/{uuid}.webp")
    storage_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    caption: Mapped[str | None] = mapped_column(Text, nullable=True)
    photo_kind: Mapped[PhotoKind] = mapped_column(
        SAEnum(PhotoKind, name="photo_kind", values_callable=lambda e: [m.value for m in e]),
        default=PhotoKind.PROGRESS,
        server_default=PhotoKind.PROGRESS.value,
        nullable=False,
    )
    row_number: Mapped[int | None] = mapped_column(Integer, nullable=True)

    visibility: Mapped[PhotoVisibility] = mapped_column(
        SAEnum(
            PhotoVisibility,
            name="photo_visibility_enum",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        server_default=PhotoVisibility.PRIVATE.value,
    )
    moderation_status: Mapped[ModerationStatus] = mapped_column(
        SAEnum(
            ModerationStatus,
            name="photo_moderation_status_enum",
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        server_default=ModerationStatus.NOT_APPLICABLE.value,
    )

    # Admin audit / moderation fields
    reviewed_by_admin_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("shopify_customers.id", ondelete="SET NULL"), nullable=True
    )
    reviewed_by_admin: Mapped["ShopifyCustomer | None"] = relationship(
        foreign_keys=[reviewed_by_admin_id],
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    rejection_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        nullable=False,
    )

    pattern: Mapped["Pattern"] = relationship(back_populates="progress_photos")
    customer: Mapped["ShopifyCustomer"] = relationship(
        back_populates="progress_photos", foreign_keys=[customer_id]
    )

    __table_args__ = (
        Index("ix_progress_photos_pattern_customer", "pattern_id", "customer_id"),
        Index(
            "ix_progress_photos_community_approved",
            "pattern_id",
            "visibility",
            "moderation_status",
        ),
        Index("ix_progress_photos_moderation_queue", "moderation_status", "created_at"),
    )
