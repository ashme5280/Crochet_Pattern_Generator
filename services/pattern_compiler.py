import re
from typing import Literal
from pydantic import BaseModel, Field

from schemas.pattern_ast import (
    CanonicalStitchCode,
    ColorSpec,
    ConstructionType,
    InstructionToken,
    LoopType,
    ParsedPatternDocument,
    RepeatToken,
    RowAST,
    SectionAST,
    StitchToken,
    Terminology,
)


Handedness = Literal["right", "left"]


class RenderConfig(BaseModel):
    """User customization parameters selected in the frontend UI."""
    terminology: Terminology = Terminology.US
    handedness: Handedness = "right"
    target_yarn_weight: str | None = Field(
        default=None,
        description="Fallback yarn weight if user does not enter a custom swatch gauge",
    )
    target_hook_mm: float | None = Field(default=None, gt=0)

    # Optional user-entered swatch gauge (overrides CYC defaults when provided)
    user_gauge_sts: float | None = Field(
        default=None,
        gt=0,
        description="User's measured stitches across swatch (leave None to use default)",
    )
    user_gauge_rows: float | None = Field(
        default=None,
        gt=0,
        description="User's measured rows across swatch (leave None to use default)",
    )
    user_swatch_size_inches: float = Field(
        default=4.0,
        gt=0,
        description="Width/height of the user's measured swatch in inches (default 4.0 in / 10 cm)",
    )


class RenderedRow(BaseModel):
    row_number: int
    row_label: str
    tokens: list[InstructionToken] = Field(default_factory=list)
    instruction_text: str
    expected_stitch_count: int | None
    directional_side: str
    notes: str | None = None
    parse_warning: str | None = None


class RenderedSection(BaseModel):
    name: str
    construction_type: ConstructionType
    make_quantity: int
    rows: list[RenderedRow]


class RenderedSupply(BaseModel):
    item_type: str
    name: str
    color_code: str | None
    pill_color: str | None = None
    yarn_weight: str | None
    original_quantity: float | None
    scaled_quantity: float | None
    unit: str | None


class CompiledPatternResponse(BaseModel):
    """Final output payload sent to the interactive frontend pattern viewer."""
    title: str
    designer: str | None
    default_stitch: str | None = None
    pattern_note: str | None = None
    colors: list[ColorSpec] = Field(default_factory=list)
    applied_terminology: Terminology
    applied_handedness: Handedness
    base_hook_mm: float | None
    target_hook_mm: float | None
    base_yarn_weight: str | None
    target_yarn_weight: str | None
    scale_factor: float = Field(description="Linear dimension multiplier (1.0 = original size)")
    scaling_summary: str
    supplies: list[RenderedSupply]
    sections: list[RenderedSection]


# ---------------------------------------------------------------------------
# 1. Terminology Dictionaries (Canonical US -> US / UK)
# ---------------------------------------------------------------------------

US_STITCH_LABELS: dict[CanonicalStitchCode, str] = {
    CanonicalStitchCode.MR: "MR",
    CanonicalStitchCode.CH: "ch",
    CanonicalStitchCode.SLST: "sl st",
    CanonicalStitchCode.SC: "sc",
    CanonicalStitchCode.HDC: "hdc",
    CanonicalStitchCode.DC: "dc",
    CanonicalStitchCode.TR: "tr",
    CanonicalStitchCode.DTR: "dtr",
    CanonicalStitchCode.INC: "inc",
    CanonicalStitchCode.INC3: "inc3",
    CanonicalStitchCode.DEC: "dec",
    CanonicalStitchCode.INVDEC: "invdec",
    CanonicalStitchCode.DEC3: "dec3",
    CanonicalStitchCode.SK: "sk",
    CanonicalStitchCode.BOBBLE: "bobble",
    CanonicalStitchCode.CLUSTER: "cluster",
    CanonicalStitchCode.VSTITCH: "v-stitch",
}

UK_STITCH_LABELS: dict[CanonicalStitchCode, str] = {
    CanonicalStitchCode.MR: "MR",
    CanonicalStitchCode.CH: "ch",
    CanonicalStitchCode.SLST: "sl st",
    CanonicalStitchCode.SC: "dc",        # US sc -> UK dc
    CanonicalStitchCode.HDC: "htr",      # US hdc -> UK htr
    CanonicalStitchCode.DC: "tr",        # US dc -> UK tr
    CanonicalStitchCode.TR: "dtr",       # US tr -> UK dtr
    CanonicalStitchCode.DTR: "ttr",      # US dtr -> UK ttr
    CanonicalStitchCode.INC: "inc",
    CanonicalStitchCode.INC3: "inc3",
    CanonicalStitchCode.DEC: "dec",
    CanonicalStitchCode.INVDEC: "invdec",
    CanonicalStitchCode.DEC3: "dec3",
    CanonicalStitchCode.SK: "miss",      # US sk -> UK miss
    CanonicalStitchCode.BOBBLE: "bobble",
    CanonicalStitchCode.CLUSTER: "cluster",
    CanonicalStitchCode.VSTITCH: "v-stitch",
}

LOOP_LABELS: dict[LoopType, str] = {
    LoopType.BOTH: "",
    LoopType.BLO: "BLO",
    LoopType.FLO: "FLO",
    LoopType.TLO: "Third-Loop-Only",
    LoopType.POST_FRONT: "FP",
    LoopType.POST_BACK: "BP",
}

# Standard Craft Yarn Council (CYC) average stitches per 4 inches (10 cm)
CYC_DEFAULT_GAUGE_STS: dict[str, float] = {
    "lace": 34.0,
    "fingering": 28.0,
    "sport": 24.0,
    "dk": 21.0,
    "worsted": 17.0,
    "aran": 15.0,
    "bulky": 12.0,
    "super bulky": 8.0,
    "jumbo": 6.0,
}

CYC_DEFAULT_HOOK_MM: dict[str, float] = {
    "lace": 2.0,
    "fingering": 2.75,
    "sport": 3.5,
    "dk": 4.0,
    "worsted": 5.0,
    "aran": 5.5,
    "bulky": 6.5,
    "super bulky": 9.0,
    "jumbo": 15.0,
}


def _normalize_weight_key(weight_str: str | None) -> str | None:
    if not weight_str:
        return None
    lowered = weight_str.lower()
    for key in ("super bulky", "fingering", "worsted", "jumbo", "bulky", "sport", "lace", "aran", "dk"):
        if key in lowered:
            return key
    return None


def compute_gauge_scale_factor(
    pattern: ParsedPatternDocument,
    config: RenderConfig,
) -> tuple[float, float, str]:
    """
    Returns (width_scale_factor, height_scale_factor, summary_text).
    Prioritizes user-entered swatch gauge; falls back to CYC yarn/hook defaults if omitted.
    """
    base_sts = pattern.base_gauge_sts
    if base_sts is None:
        base_key = _normalize_weight_key(pattern.base_yarn_weight)
        base_sts = CYC_DEFAULT_GAUGE_STS.get(base_key or "", 17.0)

    base_rows = pattern.base_gauge_rows or round(base_sts * 1.15, 1)

    if config.user_gauge_sts is not None:
        norm_factor = 4.0 / config.user_swatch_size_inches
        target_sts = config.user_gauge_sts * norm_factor
        width_scale = round(base_sts / target_sts, 2)

        if config.user_gauge_rows is not None:
            target_rows = config.user_gauge_rows * norm_factor
            height_scale = round(base_rows / target_rows, 2)
            summary = (
                f"Custom swatch ({config.user_gauge_sts:g} sts x {config.user_gauge_rows:g} rows "
                f"per {config.user_swatch_size_inches:g}\"): "
                f"{round(width_scale * 100)}% width, {round(height_scale * 100)}% height"
            )
        else:
            height_scale = width_scale
            summary = (
                f"Custom stitch gauge ({config.user_gauge_sts:g} sts per {config.user_swatch_size_inches:g}\"): "
                f"~{round(width_scale * 100)}% of original size"
            )

        return width_scale, height_scale, summary

    target_key = _normalize_weight_key(config.target_yarn_weight)
    if target_key and target_key in CYC_DEFAULT_GAUGE_STS:
        target_sts = CYC_DEFAULT_GAUGE_STS[target_key]
        if config.target_hook_mm:
            default_hook = CYC_DEFAULT_HOOK_MM[target_key]
            hook_ratio = default_hook / config.target_hook_mm
            target_sts = round(target_sts * (hook_ratio ** 0.65), 1)
        scale = round(base_sts / target_sts, 2)
        return (
            scale,
            scale,
            f"Default {config.target_yarn_weight} estimate (~{target_sts:g} sts/4\"): ~{round(scale * 100)}% size",
        )

    if config.target_hook_mm and pattern.base_hook_mm:
        hook_ratio = config.target_hook_mm / pattern.base_hook_mm
        scale = round(hook_ratio ** 0.75, 2)
        return (
            scale,
            scale,
            f"Default hook scaling ({pattern.base_hook_mm}mm → {config.target_hook_mm}mm): ~{round(scale * 100)}% size",
        )

    return 1.0, 1.0, "Original pattern gauge (100% size)"


# ---------------------------------------------------------------------------
# 2. Text & Token Formatters
# ---------------------------------------------------------------------------

def _translate_prose_terms(text: str, terminology: Terminology, handedness: Handedness) -> str:
    """Translates stitch words/abbreviations in free-text notes and mirrors Left/Right cues."""
    result = text

    if terminology == Terminology.UK:
        uk_prose_swaps = [
            (r"\bdouble treble(s)?\b", r"triple treble\1"),
            (r"\btreble crochet(s)?\b", r"double treble\1"),
            (r"\bhalf double crochet(s)?\b", r"half treble\1"),
            (r"\bdouble crochet(s)?\b", r"treble\1"),
            (r"\bsingle crochet(s)?\b", r"double crochet\1"),
            (r"\bBLO sc\b", "BLO dc"),
            (r"\bFLO sc\b", "FLO dc"),
            (r"\bgauge\b", "tension"),
        ]
        for pattern_re, replacement in uk_prose_swaps:
            result = re.sub(pattern_re, replacement, result, flags=re.IGNORECASE)

    if handedness == "left":
        def _swap_direction(match: re.Match[str]) -> str:
            word = match.group(0)
            lower = word.lower()
            swapped = "left" if lower == "right" else "right"
            return swapped.capitalize() if word[0].isupper() else swapped

        result = re.sub(
            r"\b(right|left)\b(?!\s+side\b)",
            _swap_direction,
            result,
            flags=re.IGNORECASE,
        )

    return result


def _translate_token_for_display(token: StitchToken, terminology: Terminology) -> StitchToken:
    """Maps canonical US StitchToken codes to UK codes when UK terminology is active."""
    if terminology == Terminology.US:
        return token
    uk_code_map = {
        CanonicalStitchCode.SC: CanonicalStitchCode.DC,
        CanonicalStitchCode.DC: CanonicalStitchCode.TR,
        CanonicalStitchCode.TR: CanonicalStitchCode.DTR,
        CanonicalStitchCode.SK: CanonicalStitchCode.SK,
    }
    mapped_code = uk_code_map.get(token.code, token.code)
    return token.model_copy(update={"code": mapped_code})


def _format_stitch_token(token: StitchToken, terminology: Terminology) -> str:
    label_map = UK_STITCH_LABELS if terminology == Terminology.UK else US_STITCH_LABELS
    stitch_str = label_map[token.code]

    loop_prefix = LOOP_LABELS[token.loop]
    if loop_prefix:
        stitch_str = f"{loop_prefix} {stitch_str}"

    if token.code == CanonicalStitchCode.MR:
        core = stitch_str
    elif token.count == 1:
        core = f"1 {stitch_str}" if token.code in (CanonicalStitchCode.INC, CanonicalStitchCode.DEC, CanonicalStitchCode.INVDEC) else stitch_str
    else:
        core = f"{stitch_str} {token.count}"

    if token.color:
        core = f"[{token.color}] {core}"

    return core


def _render_row_tokens(
    row: RowAST,
    construction_type: ConstructionType,
    terminology: Terminology,
    handedness: Handedness,
) -> tuple[list[InstructionToken], str]:
    """Returns (display_tokens_for_badges, plain_text_fallback)."""
    tokens: list[InstructionToken] = list(row.tokens)

    is_colorwork = any(
        (isinstance(t, StitchToken) and t.color is not None)
        or (isinstance(t, RepeatToken) and any(st.color is not None for st in t.sequence))
        for t in tokens
    )
    if (
        handedness == "left"
        and is_colorwork
        and (construction_type == ConstructionType.TAPESTRY_BLO or row.directional_side == "RS")
    ):
        tokens.reverse()
        reversed_tokens: list[InstructionToken] = []
        for t in tokens:
            if isinstance(t, RepeatToken):
                reversed_tokens.append(
                    RepeatToken(times=t.times, sequence=list(reversed(t.sequence)))
                )
            else:
                reversed_tokens.append(t)
        tokens = reversed_tokens

    parts: list[str] = []
    display_tokens: list[InstructionToken] = []
    for token in tokens:
        if isinstance(token, StitchToken):
            parts.append(_format_stitch_token(token, terminology))
            display_tokens.append(_translate_token_for_display(token, terminology))
        elif isinstance(token, RepeatToken):
            inner = ", ".join(_format_stitch_token(st, terminology) for st in token.sequence)
            parts.append(f"[{inner}] x {token.times}")
            display_tokens.append(
                RepeatToken(
                    times=token.times,
                    sequence=[_translate_token_for_display(st, terminology) for st in token.sequence],
                )
            )

    instruction = ", ".join(parts)

    if row.turning_chain > 0:
        instruction += f", ch {row.turning_chain} and turn"

    return display_tokens, instruction


# ---------------------------------------------------------------------------
# 3. Main Entrypoint
# ---------------------------------------------------------------------------

def compile_pattern(
    pattern: ParsedPatternDocument,
    config: RenderConfig,
) -> CompiledPatternResponse:
    """
    Compiles a canonical ParsedPatternDocument into a customized electronic pattern
    adapted for US/UK terminology, Left/Right handedness, and scaled yarn/hook gauge.
    """
    width_scale, height_scale, scaling_summary = compute_gauge_scale_factor(pattern, config)
    area_multiplier = round(width_scale * height_scale, 2)

    # 1. Transform Supplies
    compiled_supplies: list[RenderedSupply] = []
    for sup in pattern.supplies:
        scaled_qty = sup.quantity
        yarn_weight = sup.yarn_weight
        unit = sup.unit

        if sup.item_type == "yarn":
            if config.target_yarn_weight:
                yarn_weight = config.target_yarn_weight
            if sup.quantity is not None:
                scaled_qty = round(sup.quantity * area_multiplier, 1)
        elif sup.item_type == "hook":
            effective_hook = config.target_hook_mm or pattern.base_hook_mm or sup.quantity
            if effective_hook is not None:
                scaled_qty = effective_hook
                unit = "mm"

        compiled_supplies.append(
            RenderedSupply(
                item_type=sup.item_type,
                name=sup.name,
                color_code=sup.color_code,
                pill_color=sup.pill_color,
                yarn_weight=yarn_weight,
                original_quantity=sup.quantity,
                scaled_quantity=scaled_qty,
                unit=sup.unit,
            )
        )

    # 2. Transform Sections & Rows
    compiled_sections: list[RenderedSection] = []
    for sec in pattern.sections:
        sec_name = _translate_prose_terms(sec.name, config.terminology, config.handedness)
        compiled_rows: list[RenderedRow] = []

        for row in sec.rows:
            display_tokens, rendered_text = _render_row_tokens(
                row=row,
                construction_type=sec.construction_type,
                terminology=config.terminology,
                handedness=config.handedness,
            )
            translated_notes = (
                _translate_prose_terms(row.notes, config.terminology, config.handedness)
                if row.notes
                else None
            )

            compiled_rows.append(
                RenderedRow(
                    row_number=row.row_number,
                    row_label=row.row_label,
                    tokens=display_tokens,
                    instruction_text=rendered_text,
                    expected_stitch_count=row.expected_stitch_count,
                    directional_side=row.directional_side,
                    notes=translated_notes,
                    parse_warning=row.parse_warning,
                )
            )

        compiled_sections.append(
            RenderedSection(
                name=sec_name,
                construction_type=sec.construction_type,
                make_quantity=sec.make_quantity,
                rows=compiled_rows,
            )
        )

    translated_default_stitch = (
        _translate_prose_terms(pattern.default_stitch, config.terminology, config.handedness)
        if pattern.default_stitch
        else None
    )
    translated_pattern_note = (
        _translate_prose_terms(pattern.pattern_note, config.terminology, config.handedness)
        if pattern.pattern_note
        else None
    )

    return CompiledPatternResponse(
        title=pattern.title,
        designer=pattern.designer,
        default_stitch=translated_default_stitch,
        pattern_note=translated_pattern_note,
        colors=pattern.colors,
        applied_terminology=config.terminology,
        applied_handedness=config.handedness,
        base_hook_mm=pattern.base_hook_mm,
        target_hook_mm=config.target_hook_mm or pattern.base_hook_mm,
        base_yarn_weight=pattern.base_yarn_weight,
        target_yarn_weight=config.target_yarn_weight or pattern.base_yarn_weight,
        scale_factor=width_scale,
        scaling_summary=scaling_summary,
        supplies=compiled_supplies,
        sections=compiled_sections,
    )
