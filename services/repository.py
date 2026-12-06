import uuid

from pydantic import TypeAdapter
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from models.pattern import Pattern, PatternSection
from schemas.pattern_ast import (
    ColorSpec,
    InstructionToken,
    ParsedPatternDocument,
    RowAST,
    SectionAST,
    SupplyItem,
)

_token_list_adapter = TypeAdapter(list[InstructionToken])
_color_list_adapter = TypeAdapter(list[ColorSpec])


async def get_pattern_ast(
    db: AsyncSession,
    pattern_id: uuid.UUID,
) -> ParsedPatternDocument | None:
    """Fetch a pattern with its supplies, sections, and rows, returning a ParsedPatternDocument AST."""
    stmt = (
        select(Pattern)
        .where(Pattern.id == pattern_id)
        .options(
            selectinload(Pattern.supplies),
            selectinload(Pattern.sections).selectinload(PatternSection.rows),
        )
    )
    result = await db.execute(stmt)
    db_pattern = result.scalar_one_or_none()
    if db_pattern is None:
        return None

    supplies = [
        SupplyItem(
            item_type=sup.item_type,  # type: ignore[arg-type]
            name=sup.name,
            color_code=sup.color_code,
            yarn_weight=sup.yarn_weight,
            quantity=sup.quantity,
            unit=sup.unit,
        )
        for sup in db_pattern.supplies
    ]

    sections = [
        SectionAST(
            name=sec.name,
            construction_type=sec.construction_type,
            make_quantity=sec.make_quantity,
            rows=[
                RowAST(
                    row_number=row.row_number,
                    row_label=row.row_label,
                    tokens=_token_list_adapter.validate_python(row.instructions_ast),
                    expected_stitch_count=row.expected_stitch_count,
                    turning_chain=row.turning_chain,
                    directional_side=row.directional_side,  # type: ignore[arg-type]
                    notes=row.notes,
                    parse_warning=row.parse_warning,
                )
                for row in sec.rows
            ],
        )
        for sec in db_pattern.sections
    ]

    return ParsedPatternDocument(
        title=db_pattern.title,
        designer=db_pattern.designer,
        source_terminology=db_pattern.source_terminology,
        default_stitch=db_pattern.default_stitch,
        pattern_note=db_pattern.pattern_note,
        colors=_color_list_adapter.validate_python(db_pattern.colors or []),
        base_hook_mm=db_pattern.base_hook_mm,
        base_yarn_weight=db_pattern.base_yarn_weight,
        base_gauge_sts=db_pattern.base_gauge_sts,
        base_gauge_rows=db_pattern.base_gauge_rows,
        supplies=supplies,
        sections=sections,
    )
