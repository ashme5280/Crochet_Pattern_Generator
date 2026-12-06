import hashlib
import os
import re
from pathlib import Path

import openai
import pymupdf
from dotenv import load_dotenv
from openai import AsyncOpenAI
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
    SupplyItem,
    Terminology,
)

load_dotenv()

openrouter_client = AsyncOpenAI(
    base_url=os.environ.get("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"),
    api_key=os.environ.get("OPENROUTER_API_KEY"),
)

SYSTEM_PROMPT = """You are an expert technical editor and crochet pattern parser.
Your job is to extract supplies, metadata, and every single row/round instruction from a raw crochet pattern into a strict canonical JSON AST.

CRITICAL RULES:
1. DEFAULT STITCH & GLOBAL NOTE:
   - Identify if the pattern specifies a uniform stitch across all rows (e.g., "all stitches are worked in BLO sc"). Store that in `default_stitch` (e.g., "BLO sc") and write a concise summary in `pattern_note` (e.g., "Unless otherwise noted, all stitches are worked in BLO sc.").
2. NORMALIZE TO US TERMINOLOGY:
   - Always output canonical US stitch codes (`sc`, `hdc`, `dc`, `tr`, `dtr`, `slst`, `ch`, `mr`, `inc`, `dec`, `invdec`, `sk`, `bobble`, `cluster`, `v-stitch`).
   - Set `source_terminology` to "UK" or "US" based on the source text.
3. EXPAND ROW RANGES:
   - If a pattern says "Rnd 4-7: sc in each st around (24)", emit 4 separate RowAST entries (`row_number` 4, 5, 6, 7) with `row_label` "Rnd 4", "Rnd 5", etc.
4. STITCH MATH ACCURACY:
   - Joining slip stitches: Emit `StitchToken(code="slst", count=1, is_join=True)` so it adds 0 to the stitch count.
   - Starting / turning chains: When a starting chain does NOT count as a stitch, set `turning_chain: 1` (or `2`) on RowAST and omit it from `tokens`.
   - Oval / Foundation chains in Rnd 1: Put the foundation chain instruction in `notes` and emit ONLY worked stitches in `tokens`.
   - Record the stated end-of-round stitch count in `expected_stitch_count`.
5. COLOR PALETTE & CONTRAST:
   - Extract every yarn color into `colors`. Set `name` to the exact short color label used in the rows, assign a realistic `bg_hex` for the shade, and choose `text_hex` (`#111827` for light backgrounds or `#FFFFFF` for dark backgrounds) so badge text is always readable.
6. OPTIONAL COLOR CUSTOMIZATION:
   - If a `TARGET PALETTE` is provided by the user, keep `name` as the original pattern label (or update `display_name` to the new color name) and set `bg_hex`, `text_hex`, and `yarn_code` to match the requested palette while preserving all stitch counts.
7. SUPPLIES & GAUGE:
   - Extract all yarns (including weight and yardage/grams if listed), hook sizes in mm, and notions.
"""


METADATA_ONLY_PROMPT = """You are an expert crochet technical editor.
Extract ONLY the pattern title, designer, default stitch, global construction note, color palette with display hex codes, hook size (mm), yarn weight, gauge, and supplies list from the introductory pages of this tapestry crochet pattern.
Do not extract rows or sections.

RULES:
1. DEFAULT STITCH & NOTE: Identify the uniform stitch (e.g., "BLO sc") in `default_stitch` and summarize loop placement and working direction in `pattern_note`.
2. COLOR PALETTE & CONTRAST: Extract every yarn color referenced in the pattern into `colors`. Set `name` to match the exact short color label used in the written rows (e.g., "Lt Green", "Teal", "Neon", "Yellow", "Green", "Black"). Assign a realistic `bg_hex` and high-contrast `text_hex` (`#111827` or `#FFFFFF`).
3. SUPPLIES (BRAND, SKEINS, HOOK SIZE, PILL LINK):
   - For yarns: Put the yarn brand/line in `name` (e.g., "I Love This Yarn" or "Mainstays 100% Acrylic" — if no brand is stated, use "Worsted Weight Yarn"), the shade name in `color_code` (e.g., "BLACK", "ANTIQUETEAL", "BUTTERCUP"), the matching short row color label in `pill_color` (e.g., "Black", "Teal", "Yellow"), the skein count in `quantity` (e.g., 1, 2), and "skeins" in `unit`.
   - For hooks: Put the hook size in `name` (e.g., "3.0 mm Crochet Hook" or "H/8 (5.0 mm) Hook"), set `quantity` to the numeric mm size (e.g., 3.0) and `unit` to "mm".
   - For notions (scissors, tapestry needle, measuring tape): Set `quantity` to null and `unit` to null.
4. OPTIONAL COLOR CUSTOMIZATION: If a `TARGET PALETTE` is provided by the user, set `display_name`, `bg_hex`, `text_hex`, and `yarn_code` to match the requested palette while keeping `name` aligned with the original row labels."""

class _PatternMetadataOnly(BaseModel):
    """Lightweight schema used when tapestry rows are parsed deterministically in Python."""
    title: str
    designer: str | None = None
    source_terminology: Terminology = Terminology.US
    default_stitch: str | None = Field(
        default="BLO sc",
        description="Primary uniform stitch used throughout the pattern (e.g., 'BLO sc')",
    )
    pattern_note: str | None = Field(
        default=None,
        description="Global construction note shown above Row 1",
    )
    colors: list[ColorSpec] = Field(
        default_factory=list,
        description="Every yarn color in the pattern with badge bg_hex and text_hex",
    )
    base_hook_mm: float | None = None
    base_yarn_weight: str | None = None
    base_gauge_sts: float | None = Field(default=None, description="Stitches per 4 inches / 10 cm")
    base_gauge_rows: float | None = Field(default=None, description="Rows per 4 inches / 10 cm")
    supplies: list[SupplyItem]


_COMMON_YARN_HEX: dict[str, tuple[str, str]] = {
    "black": ("#1f2937", "#ffffff"),
    "white": ("#ffffff", "#111827"),
    "yellow": ("#fde047", "#111827"),
    "buttercup": ("#fde047", "#111827"),
    "lt green": ("#86efac", "#111827"),
    "light green": ("#86efac", "#111827"),
    "keylime": ("#a3e635", "#111827"),
    "neon": ("#bef264", "#111827"),
    "limelight": ("#bef264", "#111827"),
    "green": ("#22c55e", "#ffffff"),
    "jellybean": ("#16a34a", "#ffffff"),
    "dk green": ("#15803d", "#ffffff"),
    "dark green": ("#15803d", "#ffffff"),
    "teal": ("#0d9488", "#ffffff"),
    "antiqueteal": ("#0f766e", "#ffffff"),
    "blue": ("#3b82f6", "#ffffff"),
    "lt blue": ("#93c5fd", "#111827"),
    "navy": ("#1e3a8a", "#ffffff"),
    "red": ("#ef4444", "#ffffff"),
    "orange": ("#fb923c", "#111827"),
    "purple": ("#a855f7", "#ffffff"),
    "pink": ("#f472b6", "#111827"),
    "gray": ("#9ca3af", "#111827"),
    "grey": ("#9ca3af", "#111827"),
    "brown": ("#92400e", "#ffffff"),
    "tan": ("#d6d3d1", "#111827"),
    "cream": ("#fef3c7", "#111827"),
}

def _extract_unique_row_colors(sections: list[SectionAST]) -> list[str]:
    seen: list[str] = []
    seen_lower: set[str] = set()
    for sec in sections:
        for row in sec.rows:
            for tok in row.tokens:
                seq = tok.sequence if isinstance(tok, RepeatToken) else [tok]
                for st in seq:
                    if st.color and st.color.lower() not in seen_lower:
                        seen_lower.add(st.color.lower())
                        seen.append(st.color)
    return seen


def _ensure_tapestry_defaults_and_colors(
    sections: list[SectionAST],
    meta: _PatternMetadataOnly,
) -> tuple[str, str, list[ColorSpec]]:
    """Ensures default_stitch, pattern_note, and hex colors exist for all row color labels."""
    is_blo = any(s.construction_type == ConstructionType.TAPESTRY_BLO for s in sections)
    default_st = meta.default_stitch or ("BLO sc" if is_blo else "sc")
    note = meta.pattern_note or (
        f"Unless otherwise specified, all stitches are worked in {default_st} (working right-to-left and carrying unused colors)."
    )

    existing_by_name = {c.name.lower(): c for c in meta.colors}
    if meta.colors:
        for c in meta.colors:
            if c.display_name:
                existing_by_name[c.display_name.lower()] = c

    # Collect every unique color label used in the parsed rows
    seen_colors: list[str] = []
    seen_lower: set[str] = set()
    for sec in sections:
        for row in sec.rows:
            for tok in row.tokens:
                seq = tok.sequence if isinstance(tok, RepeatToken) else [tok]
                for st in seq:
                    if st.color and st.color.lower() not in seen_lower:
                        seen_lower.add(st.color.lower())
                        seen_colors.append(st.color)

    final_colors: list[ColorSpec] = list(meta.colors)
    for raw_name in seen_colors:
        key = raw_name.lower()
        if key in existing_by_name:
            continue
        # Match exact or partial common yarn shade
        bg_hex, text_hex = _COMMON_YARN_HEX.get(key, ("#e5e7eb", "#111827"))
        if bg_hex == "#e5e7eb":
            for shade_key, pair in _COMMON_YARN_HEX.items():
                if shade_key in key:
                    bg_hex, text_hex = pair
                    break
        final_colors.append(
            ColorSpec(
                name=raw_name,
                bg_hex=bg_hex,
                text_hex=text_hex,
            )
        )

    return default_st, note, final_colors

# Matches row headers like: "Row 1:", "← Row 2:", "-> Row 103:"
_TAPESTRY_ROW_HEADER_RE = re.compile(
    r"(?:^|\n)\s*(?:[←→⬅➡<>\-]+\s*)?Row\s+(\d+)\s*:\s*",
    re.IGNORECASE,
)

# Matches either "[1 Lt Green, 2 Neon] 2 times" (or "x 2") OR a single color run "18 Yellow"
_TAPESTRY_TOKEN_RE = re.compile(
    r"\[\s*([^\]]+?)\s*\]\s*(?:(\d+)\s*times?|x\s*(\d+))|(\d+)\s+([A-Za-z][A-Za-z0-9\s\-]*?)(?=\s*(?:,|$|\(|\[))",
    re.IGNORECASE,
)

# Matches foundation row line like: "330 Foundation Stitch in Keylime/Lt Green"
_FOUNDATION_RE = re.compile(
    r"(\d+)\s+Foundation\s+Stitch(?:es)?(?:\s+in\s+([^\n]+))?",
    re.IGNORECASE,
)


def extract_clean_pdf_text(pdf_bytes: bytes) -> str:
    """
    Extracts text from a PDF using PyMuPDF while preserving multi-column reading order
    and stripping repeating header/footer margins.
    """
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    pages_output: list[str] = []

    for page_num, page in enumerate(doc, start=1):
        page_rect = page.rect
        page_width = page_rect.width
        page_height = page_rect.height
        midpoint_x = page_width / 2.0

        top_margin = page_height * 0.05
        bottom_margin = page_height * 0.95

        raw_blocks = page.get_text("blocks")
        text_blocks = []

        for b in raw_blocks:
            x0, y0, x1, y1, text, _, block_type = b
            if block_type != 0 or not text.strip():
                continue
            if y1 < top_margin or y0 > bottom_margin:
                continue
            text_blocks.append((x0, y0, x1, y1, text.strip()))

        if not text_blocks:
            continue

        spanning_blocks = [
            b for b in text_blocks if b[0] < (midpoint_x - 20) and b[2] > (midpoint_x + 20)
        ]
        is_two_column = len(spanning_blocks) <= (len(text_blocks) * 0.25) and len(text_blocks) >= 4

        if is_two_column:
            left_col = [b for b in text_blocks if ((b[0] + b[2]) / 2.0) < midpoint_x]
            right_col = [b for b in text_blocks if ((b[0] + b[2]) / 2.0) >= midpoint_x]
            left_col.sort(key=lambda b: b[1])
            right_col.sort(key=lambda b: b[1])
            ordered_blocks = left_col + right_col
        else:
            ordered_blocks = sorted(text_blocks, key=lambda b: (round(b[1], 1), round(b[0], 1)))

        page_text = "\n".join(b[4] for b in ordered_blocks)
        pages_output.append(f"--- PAGE {page_num} ---\n{page_text}")

    doc.close()
    return "\n\n".join(pages_output)


def _is_tapestry_color_pattern(cleaned_text: str) -> bool:
    """Detect whether the pattern contains color-count tapestry rows like 'Row 1: 18 Yellow, 13 Lt Green'."""
    matches = list(_TAPESTRY_ROW_HEADER_RE.finditer(cleaned_text))
    if len(matches) < 3:
        return False

    first = matches[0]
    second = matches[1]
    sample_body = cleaned_text[first.end() : second.start()]
    color_runs = _TAPESTRY_TOKEN_RE.findall(sample_body)
    return len(color_runs) >= 2


def _parse_single_color_run(count_str: str, raw_color: str, loop: LoopType) -> StitchToken:
    color_clean = " ".join(raw_color.split()).strip(" .;")
    return StitchToken(
        code=CanonicalStitchCode.SC,
        count=int(count_str),
        loop=loop,
        color=color_clean,
    )


def _parse_tapestry_row_body(body_text: str, loop: LoopType = LoopType.BLO) -> tuple[list[InstructionToken], int | None]:
    """Convert a cleaned tapestry row string into StitchToken and RepeatToken objects."""
    body_text = re.split(r"\n\s*Total\s*:", body_text, maxsplit=1, flags=re.IGNORECASE)[0]

    expected_count: int | None = None
    count_match = re.search(r"\((\d+)\s*(?:stitches|sts)?\s*\)\s*$", body_text.strip(), re.IGNORECASE)
    if count_match:
        expected_count = int(count_match.group(1))
        body_text = body_text[: count_match.start()]

    normalized = " ".join(body_text.split())
    tokens: list[InstructionToken] = []

    for match in _TAPESTRY_TOKEN_RE.finditer(normalized):
        repeat_inner, times_a, times_b, single_count, single_color = match.groups()
        if repeat_inner is not None:
            repeat_times = int(times_a or times_b)
            inner_tokens: list[StitchToken] = []
            for part in repeat_inner.split(","):
                part = part.strip()
                m = re.match(r"^(\d+)\s+(.+)$", part)
                if m:
                    inner_tokens.append(_parse_single_color_run(m.group(1), m.group(2), loop))
            if inner_tokens:
                tokens.append(RepeatToken(times=repeat_times, sequence=inner_tokens))
        elif single_count and single_color:
            tokens.append(_parse_single_color_run(single_count, single_color, loop))

    return tokens, expected_count


def _parse_tapestry_sections(cleaned_text: str) -> tuple[str, list[SectionAST]]:
    """
    Deterministically parses all tapestry rows in Python for $0.00.
    Returns (intro_text_for_metadata_llm, parsed_sections).
    """
    row_matches = list(_TAPESTRY_ROW_HEADER_RE.finditer(cleaned_text))
    first_row_idx = row_matches[0].start()
    intro_text = cleaned_text[:first_row_idx]

    loop_mode = (
        LoopType.BLO
        if re.search(r"back\s+loop\s+only|\bBLO\b", intro_text, re.IGNORECASE)
        else LoopType.BOTH
    )

    rows: list[RowAST] = []

    foundation_match = _FOUNDATION_RE.search(intro_text)
    has_foundation = False
    if foundation_match:
        has_foundation = True
        f_count = int(foundation_match.group(1))
        f_color = foundation_match.group(2).strip() if foundation_match.group(2) else None
        rows.append(
            RowAST(
                row_number=1,
                row_label="Foundation",
                tokens=[
                    StitchToken(
                        code=CanonicalStitchCode.CH,
                        count=f_count,
                        loop=LoopType.BOTH,
                        color=f_color,
                    )
                ],
                expected_stitch_count=f_count,
                directional_side="RS",
            )
        )

    inferred_row_total: int | None = rows[0].expected_stitch_count if has_foundation else None

    for idx, match in enumerate(row_matches):
        orig_row_num = int(match.group(1))
        body_start = match.end()
        body_end = row_matches[idx + 1].start() if idx + 1 < len(row_matches) else len(cleaned_text)
        raw_body = cleaned_text[body_start:body_end]

        clean_body = re.sub(r"---\s*PAGE\s+\d+\s*---", " ", raw_body)
        clean_body = re.sub(r"\bPage\s+\d+\s+of\s+\d+\b", " ", clean_body, flags=re.IGNORECASE)

        tokens, explicit_count = _parse_tapestry_row_body(clean_body, loop=loop_mode)
        if explicit_count is not None:
            inferred_row_total = explicit_count

        db_row_num = orig_row_num + (1 if has_foundation else 0)
        rows.append(
            RowAST(
                row_number=db_row_num,
                row_label=f"Row {orig_row_num}",
                tokens=tokens,
                expected_stitch_count=explicit_count or inferred_row_total,
                directional_side="RS",
            )
        )

    section = SectionAST(
        name="Graphgan Panel",
        construction_type=ConstructionType.TAPESTRY_BLO if loop_mode == LoopType.BLO else ConstructionType.TURNED_ROWS,
        make_quantity=1,
        rows=rows,
    )
    return intro_text, [section]


def _apply_palette_display_names(sections: list[SectionAST], colors: list[ColorSpec]) -> None:
    """If a custom target_palette renamed colors via display_name, update token.color in place."""
    rename_map = {
        c.name.lower(): c.display_name
        for c in colors
        if c.display_name and c.display_name.strip() and c.display_name != c.name
    }
    if not rename_map:
        return

    for section in sections:
        for row in section.rows:
            for tok in row.tokens:
                if isinstance(tok, StitchToken) and tok.color:
                    mapped = rename_map.get(tok.color.lower())
                    if mapped:
                        tok.color = mapped
                elif isinstance(tok, RepeatToken):
                    for inner in tok.sequence:
                        if inner.color:
                            mapped = rename_map.get(inner.color.lower())
                            if mapped:
                                inner.color = mapped


async def parse_pattern_to_ast(
    cleaned_text: str,
    model: str = "openai/gpt-4o-mini",
    target_palette: str | None = None,
) -> ParsedPatternDocument:
    palette_prompt_addon = (
        f"\n\nTARGET PALETTE OVERRIDE: Map the pattern colors to: {target_palette}"
        if target_palette and target_palette.strip()
        else ""
    )

    try:
        if _is_tapestry_color_pattern(cleaned_text):
            intro_text, sections = _parse_tapestry_sections(cleaned_text)
            row_color_labels = _extract_unique_row_colors(sections)
            trimmed_intro = intro_text[:6000]

            row_labels_hint = (
                f"\n\nEXACT ROW PILL LABELS IN THIS PATTERN: {row_color_labels}\n"
                "CRITICAL: Every entry in `colors` MUST use one of these exact strings as `name`. "
                "Map any brand colorway names from the supplies list (e.g. 'ANTIQUETEAL' -> 'Teal', 'Light Taupe' -> 'Tan') "
                "into that color's `aliases` list AND set `pill_color` on each yarn SupplyItem to the matching exact row pill label."
                if row_color_labels
                else ""
            )

            completion = await openrouter_client.beta.chat.completions.parse(
                model=model,
                temperature=0.0,
                messages=[
                    {"role": "system", "content": METADATA_ONLY_PROMPT},
                    {"role": "user", "content": f"{trimmed_intro}{row_labels_hint}{palette_prompt_addon}"},
                ],
                response_format=_PatternMetadataOnly,
                extra_headers={
                    "HTTP-Referer": "https://ashme5280.com",
                    "X-Title": "Crochet Pattern Customizer",
                },
            )
            meta = completion.choices[0].message.parsed
            if meta is None:
                raise RuntimeError("LLM failed to extract tapestry pattern metadata.")

            _apply_palette_display_names(sections, meta.colors)
            default_st, note, final_colors = _ensure_tapestry_defaults_and_colors(sections, meta)

            return ParsedPatternDocument(
                title=meta.title,
                designer=meta.designer,
                source_terminology=meta.source_terminology,
                default_stitch=default_st,
                pattern_note=note,
                colors=final_colors,
                base_hook_mm=meta.base_hook_mm,
                base_yarn_weight=meta.base_yarn_weight,
                base_gauge_sts=meta.base_gauge_sts,
                base_gauge_rows=meta.base_gauge_rows,
                supplies=meta.supplies,
                sections=sections,
            )

        schema = ParsedPatternDocument.model_json_schema()
        completion = await openrouter_client.chat.completions.create(
            model=model,
            temperature=0.0,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": f"Parse the following crochet pattern PDF text into the canonical schema:{palette_prompt_addon}\n\n{cleaned_text}",
                },
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "parsed_pattern_document",
                    "strict": False,
                    "schema": schema,
                },
            },
            extra_headers={
                "HTTP-Referer": "https://ashme5280.com",
                "X-Title": "Crochet Pattern Customizer",
            },
        )

        raw_content = completion.choices[0].message.content
        if not raw_content:
            raise RuntimeError("LLM returned empty content for pattern AST.")

        return ParsedPatternDocument.model_validate_json(raw_content)

    except openai.APIStatusError as exc:
        detail = getattr(exc, "body", None) or str(exc)
        raise RuntimeError(f"OpenRouter API error ({exc.status_code}): {detail}") from exc


CACHE_DIR = Path(".cache/parsed_patterns")


def get_pdf_cache_path(pdf_bytes: bytes, model: str, target_palette: str | None = None) -> Path:
    palette_tag = (target_palette or "default").strip().lower().encode("utf-8")
    digest = hashlib.sha256(pdf_bytes + b":" + palette_tag).hexdigest()[:16]
    safe_model = model.replace("/", "_")
    return CACHE_DIR / f"{digest}_{safe_model}.json"


async def parse_pdf_with_cache(
    pdf_bytes: bytes,
    model: str = "openai/gpt-4o-mini",
    target_palette: str | None = None,
    force_refresh: bool = False,
) -> ParsedPatternDocument:
    cache_path = get_pdf_cache_path(pdf_bytes, model, target_palette=target_palette)

    if not force_refresh and cache_path.exists():
        raw_json = cache_path.read_text(encoding="utf-8")
        return ParsedPatternDocument.model_validate_json(raw_json)

    cleaned_text = extract_clean_pdf_text(pdf_bytes)
    parsed_doc = await parse_pattern_to_ast(
        cleaned_text,
        model=model,
        target_palette=target_palette,
    )

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(parsed_doc.model_dump_json(indent=2), encoding="utf-8")
    return parsed_doc
