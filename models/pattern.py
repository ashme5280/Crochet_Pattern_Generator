import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from schemas.pattern_ast import ConstructionType, ParsedPatternDocument, Terminology

if TYPE_CHECKING:
    from models.customer import PatternProgress


class Base(DeclarativeBase):
    pass


class Pattern(Base):
    __tablename__ = "patterns"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    designer: Mapped[str | None] = mapped_column(String(255), nullable=True)

    # Catalog visibility & optional Appstle tier gating (None = any active Appstle member)
    is_published: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False, index=True)
    required_tier: Mapped[str | None] = mapped_column(String(128), nullable=True)

    source_terminology: Mapped[Terminology] = mapped_column(
        SAEnum(Terminology, name="terminology_enum"),
        default=Terminology.US,
        nullable=False,
    )
    base_hook_mm: Mapped[float | None] = mapped_column(Float, nullable=True)
    base_yarn_weight: Mapped[str | None] = mapped_column(String(64), nullable=True)
    base_gauge_sts: Mapped[float | None] = mapped_column(Float, nullable=True)
    base_gauge_rows: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_pdf_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    progress_records: Mapped[list["PatternProgress"]] = relationship(
        back_populates="pattern",
        cascade="all, delete-orphan",
    )
    supplies: Mapped[list["PatternSupply"]] = relationship(
        back_populates="pattern", cascade="all, delete-orphan"
    )
    sections: Mapped[list["PatternSection"]] = relationship(
        back_populates="pattern",
        cascade="all, delete-orphan",
        order_by="PatternSection.sort_order",
    )
    default_stitch: Mapped[str | None] = mapped_column(String(100), nullable=True)
    pattern_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    colors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)


class PatternSupply(Base):
    __tablename__ = "pattern_supplies"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    pattern_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patterns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    item_type: Mapped[str] = mapped_column(String(32), nullable=False)  # yarn | hook | notion
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    color_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    pill_color: Mapped[str | None] = mapped_column(String(64), nullable=True)
    yarn_weight: Mapped[str | None] = mapped_column(String(64), nullable=True)
    quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str | None] = mapped_column(String(32), nullable=True)

    pattern: Mapped["Pattern"] = relationship(back_populates="supplies")


class PatternSection(Base):
    __tablename__ = "pattern_sections"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    pattern_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("patterns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    construction_type: Mapped[ConstructionType] = mapped_column(
        SAEnum(ConstructionType, name="construction_type_enum"),
        default=ConstructionType.IN_THE_ROUND,
        nullable=False,
    )
    make_quantity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    pattern: Mapped["Pattern"] = relationship(back_populates="sections")
    rows: Mapped[list["PatternRow"]] = relationship(
        back_populates="section",
        cascade="all, delete-orphan",
        order_by="PatternRow.row_number",
    )


class PatternRow(Base):
    __tablename__ = "pattern_rows"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    section_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("pattern_sections.id", ondelete="CASCADE"), nullable=False, index=True
    )
    row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    row_label: Mapped[str] = mapped_column(String(64), nullable=False)
    expected_stitch_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    turning_chain: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    directional_side: Mapped[str] = mapped_column(String(16), default="neutral", nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    parse_warning: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Stores serialized list[InstructionToken] dicts
    instructions_ast: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)

    section: Mapped["PatternSection"] = relationship(back_populates="rows")


def build_pattern_orm(
    parsed: ParsedPatternDocument,
    source_filename: str | None = None,
) -> Pattern:
    db_pattern = Pattern(
        title=parsed.title,
        designer=parsed.designer,
        source_terminology=parsed.source_terminology,
        default_stitch=parsed.default_stitch,
        pattern_note=parsed.pattern_note,
        colors=[c.model_dump(mode="json") for c in parsed.colors],
        base_hook_mm=parsed.base_hook_mm,
        base_yarn_weight=parsed.base_yarn_weight,
        base_gauge_sts=parsed.base_gauge_sts,
        base_gauge_rows=parsed.base_gauge_rows,
        source_pdf_filename=source_filename,
    )

    for sup in parsed.supplies:
        db_pattern.supplies.append(
            PatternSupply(
                item_type=sup.item_type,
                name=sup.name,
                color_code=sup.color_code,
                pill_color=sup.pill_color,
                yarn_weight=sup.yarn_weight,
                quantity=sup.quantity,
                unit=sup.unit,
            )
        )

    for idx, sec in enumerate(parsed.sections):
        db_section = PatternSection(
            name=sec.name,
            construction_type=sec.construction_type,
            make_quantity=sec.make_quantity,
            sort_order=idx,
        )
        for row in sec.rows:
            db_section.rows.append(
                PatternRow(
                    row_number=row.row_number,
                    row_label=row.row_label,
                    expected_stitch_count=row.expected_stitch_count,
                    turning_chain=row.turning_chain,
                    directional_side=row.directional_side,
                    notes=row.notes,
                    parse_warning=row.parse_warning,
                    instructions_ast=[t.model_dump(mode="json") for t in row.tokens],
                )
            )
        db_pattern.sections.append(db_section)

    return db_pattern
