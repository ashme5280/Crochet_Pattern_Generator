import hashlib
import os
import re
from pathlib import Path
from typing import Any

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

SYSTEM_PROMPT = """You are an expert technical editor and crochet pattern parser.\nYour job is to extract supplies, metadata, and every single row/round instruction from a raw crochet pattern into a strict canonical JSON AST.\n\nCRITICAL RULES:\n1. DEFAULT STITCH & GLOBAL NOTE:\n   - Identify if the pattern specifies a uniform stitch across all rows (e.g., "all stitches are worked in BLO sc"). Store that in `default_stitch` (e.g., "BLO sc") and write a concise summary in `pattern_note` (e.g., "Unless otherwise noted, all stitches are worked in BLO sc.").\n2. NORMALIZE TO US TERMINOLOGY:\n   - Always output canonical US stitch codes (`sc`, `hdc`, `dc`, `tr`, `dtr`, `slst`, `ch`, `mr`, `inc`, `dec`, `invdec`, `sk`, `bobble`, `cluster`, `v-stitch`).\n   - Set `source_terminology` to "UK" or "US" based on the source text.\n3. EXPAND ROW RANGES:\n   - If a pattern says "Rnd 4-7: sc in each st around (24)", emit 4 separate RowAST entries (`row_number` 4, 5, 6, 7) with `row_label` "Rnd 4", "Rnd 5", etc.\n4. STITCH MATH ACCURACY:\n   - Joining slip stitches: Emit `StitchToken(code="slst", count=1, is_join=True)` so it adds 0 to the stitch count.\n   - Starting / turning chains: When a starting chain does NOT count as a stitch, set `turning_chain: 1` (or `2`) on RowAST and omit it from `tokens`.\n   - Oval / Foundation chains in Rnd 1: Put the foundation chain instruction in `notes` and emit ONLY worked stitches in `tokens`.\n   - Record the stated end-of-round stitch count in `expected_stitch_count`.\n5. COLOR PALETTE & CONTRAST:\n   - Extract every yarn color into `colors`. Set `name` to the exact short color label used in the rows, assign a realistic `bg_hex` for the shade, and choose `text_hex` (`#111827` for light backgrounds or `#FFFFFF` for dark backgrounds) so badge text is always readable.\n6. OPTIONAL COLOR CUSTOMIZATION:\n   - If a `TARGET PALETTE` is provided by the user, keep `name` as the original pattern label (or update `display_name` to the new color name) and set `bg_hex`, `text_hex`, and `yarn_code` to match the requested palette while preserving all stitch counts.\n7. SUPPLIES & GAUGE:\n   - Extract all yarns (including weight and yardage/grams if listed), hook sizes in mm, and notions.\n"""


METADATA_ONLY_PROMPT = """You are an expert crochet technical editor.\nExtract ONLY the pattern title, designer, default stitch, global construction note, color palette with display hex codes, hook size (mm), yarn weight, gauge, and supplies list from the introductory pages of this tapestry crochet pattern.\nDo not extract rows or sections.\n\nRULES:\n1. DEFAULT STITCH & NOTE: Identify the uniform stitch (e.g., "BLO sc") in `default_stitch` and summarize loop placement and working direction in `pattern_note`.\n2. COLOR PALETTE & CONTRAST: Extract every yarn color referenced in the pattern into `colors`. Set `name` to match the exact short color label used in the written rows (e.g., "Lt Green", "Teal", "Neon", "Yellow", "Green", "Black"). Assign a realistic `bg_hex` and high-contrast `text_hex` (`#111827` or `#FFFFFF`).\n3. SUPPLIES (BRAND, SKEINS, HOOK SIZE, PILL LINK):\n   - For yarns: Put the yarn brand/line in `name` (e.g., "I Love This Yarn" or "Mainstays 100% Acrylic" — if no brand is stated, use "Worsted Weight Yarn"), the shade name in `color_code` (e.g., "BLACK", "ANTIQUETEAL", "BUTTERCUP"), the matching short row color label in `pill_color` (e.g., "Black", "Teal", "Yellow"), the skein count in `quantity` (e.g., 1, 2), and "skeins" in `unit`.\n   - For hooks: Put the hook size in `name` (e.g., "3.0 mm Crochet Hook" or "H/8 (5.0 mm) Hook"), set `quantity` to the numeric mm size (e.g., 3.0) and `unit` to "mm".\n   - For notions (scissors, tapestry needle, measuring tape): Set `quantity` to null and `unit` to null.\n4. OPTIONAL COLOR CUSTOMIZATION: If a `TARGET PALETTE` is provided by the user, set `display_name`, `bg_hex`, `text_hex`, and `yarn_code` to match the requested palette while keeping `name` aligned with the original row labels."""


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
    "spa": ("#67e8f9", "#111827"),
    "lt blue": ("#93c5fd", "#111827"),
    "navy": ("#1e3a8a", "#ffffff"),
    "red": ("#ef4444", "#ffffff"),
    "orange": ("#fb923c", "#111827"),
    "toasted almond": ("#d97706", "#ffffff"),
    "purple": ("#a855f7", "#ffffff"),
    "pink": ("#f472b6", "#111827"),
    "lt gray": ("#d1d5db", "#111827"),
    "light gray": ("#d1d5db", "#111827"),
    "grey beard": ("#d1d5db", "#111827"),
    "dk gray": ("#4b5563", "#ffffff"),
    "dark gray": ("#4b5563", "#ffffff"),
    "graphite": ("#4b5563", "#ffffff"),
    "gray": ("#9ca3af", "#111827"),
    "grey": ("#9ca3af", "#111827"),
    "brown": ("#92400e", "#ffffff"),
    "cinnamon": ("#9a3412", "#ffffff"),
    "tan": ("#d6d3d1", "#111827"),
    "light taupe": ("#c4b5a5", "#111827"),
    "linen": ("#f5f5dc", "#111827"),
    "antique white": ("#faf5eb", "#111827"),
    "cream": ("#fef3c7", "#111827"),
}

_COLOR_TYPO_MAP: dict[str, str] = {
    "back": "Black",
}


def _relative_luminance(hex_color: str) -> float:
    clean = (hex_color or "").strip().lstrip("#")
    if len(clean) != 6 or not re.fullmatch(r"[0-9a-fA-F]{6}", clean):
        return 1.0

    def _channel(idx: int) -> float:
        c = int(clean[idx : idx + 2], 16) / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = _channel(0), _channel(2), _channel(4)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _pick_darkest_color_name(colors: list[ColorSpec]) -> str | None:
    candidates = [c for c in colors if c.name and c.bg_hex]
    if not candidates:
        return None
    darkest = min(candidates, key=lambda c: _relative_luminance(c.bg_hex))
    return darkest.name


def _populate_missing_foundation_color(
    sections: list[SectionAST],
    colors: list[ColorSpec],
) -> None:
    darkest_name = _pick_darkest_color_name(colors)
    if not darkest_name:
        return

    for sec in sections:
        for row in sec.rows:
            if row.row_label.strip().lower() != "foundation":
                continue
            for tok in row.tokens:
                if isinstance(tok, StitchToken) and tok.code == CanonicalStitchCode.CH and not tok.color:
                    tok.color = darkest_name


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

    seen_colors = _extract_unique_row_colors(sections)

    final_colors: list[ColorSpec] = list(meta.colors)
    for raw_name in seen_colors:
        key = raw_name.lower()
        if key in existing_by_name:
            continue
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


# --- Tapestry Regexes & Line Cleaners ---

_TAPESTRY_ROW_HEADER_RE = re.compile(
    r"(?:^|[\n\n]|☐\s*|☑\s*)\s*(?:[←→⬅➡<>\-]+\s*)?Row\s+(\d+)\s*:\s*",
    re.IGNORECASE,
)

_REPEAT_BLOCK_RE = re.compile(
    r"\[\s*(?P<inner>[^\]]+?)\s*\]\s*(?:(?P<times_a>\d+)\s*times?|(?:x|×|\*)\s*(?P<times_b>\d+))",
    re.IGNORECASE,
)

_SINGLE_COLOR_RUN_RE = re.compile(
    r"^(?:(?P<count>\d+)\s*)?(?:(?P<stitch>sc|hdc|dc|tr|sl\s*st)\s+)?(?P<color>[A-Za-z][A-Za-z0-9\s\-/]*?)(?:\s*\((?P<qualifier>(?:blo|flo|tbl)(?:\s+(?:sc|hdc|dc|tr))?|(?:sc|hdc|dc|tr))\))?[.;]*$",
    re.IGNORECASE,
)

_TRAILING_QUALIFIER_RE = re.compile(
    r"\s*\((?:(?:blo|flo|tbl)(?:\s+(?:sc|hdc|dc|tr))?|(?:sc|hdc|dc|tr))\)\s*$",
    re.IGNORECASE,
)

_STANDALONE_QUALIFIER_RE = re.compile(
    r"^(?:blo|flo|tbl)?\s*(?:sc|hdc|dc|tr|sl\s*st)$",
    re.IGNORECASE,
)

_FOUNDATION_RE = re.compile(
    r"(?:MAKE\s+)?(\d+)\s+(?:stitches?\s+)?Foundation\s+(?:Stitch(?:es)?|Chain|Row)(?:\s+in\s+([^\n,.]+))?",
    re.IGNORECASE,
)

_GRID_DIMENSIONS_RE = re.compile(
    r"(\d+)\s*sts\s*(?:x|×)\s*(\d+)\s*rows",
    re.IGNORECASE,
)

_EMPTY_FILLIN_RE = re.compile(r"^[A-Za-z][A-Za-z0-9\s/-]{1,30}=\s*$")

_NOISE_LINE_RE = re.compile(
    r"^(?:[☐☑✓\s]+|ashme|5280|52\.80|Skulls\s*&\s*Snake|Page|of)$",
    re.IGNORECASE,
)

_PAGE_FOOTER_RE = re.compile(
    r"(?:^|\s+)Page\s+(?:of\s+\d+\s+\d+|\d+\s+of\s+\d+|\d+)\s*$",
    re.IGNORECASE,
)

_COLOR_SWAP_PROSE_RE = re.compile(
    r"(?:^|\n)\s*(?:OPTIONAL\s+FOR\s+)?COLOR\s+OPTIONS?\b.*?(?=(?:\n\s*(?:[←→⬅➡<>\-]+\s*)?Row\s+\d+\s*:)|\Z)",
    re.IGNORECASE | re.DOTALL,
)

_PROSE_SWAP_LINE_RE = re.compile(
    r"\b(?:instead\s+of|keep\s+.{0,30}\s+color|swap\s+.{0,30}\s+for|color\s+options?)\b",
    re.IGNORECASE,
)


def _strip_color_option_prose(text: str) -> str:
    """Remove color-swap prose sections and sentences that can pollute tapestry row streams."""
    text = _COLOR_SWAP_PROSE_RE.sub("\n", text)
    kept: list[str] = []
    for line in text.splitlines():
        if not _TAPESTRY_ROW_HEADER_RE.match(line) and _PROSE_SWAP_LINE_RE.search(line):
            if "," not in line or re.search(r";|\binstead\s+of\b", line, re.IGNORECASE):
                continue
        kept.append(line)
    return "\n".join(kept)


def _strip_pdf_noise_and_empty_forms(text: str) -> str:
    """Remove page markers, checkbox glyphs, watermark fragments, blank form lines, and color-swap prose."""
    text = _strip_color_option_prose(text)
    cleaned_lines: list[str] = []
    for raw_line in text.splitlines():
        line = _PAGE_FOOTER_RE.sub("", raw_line).strip()
        if not line:
            continue
        if re.match(r"^---\s*PAGE\s+\d+\s*---$", line, re.IGNORECASE):
            continue
        if _NOISE_LINE_RE.match(line):
            continue
        if _EMPTY_FILLIN_RE.match(line):
            continue
        cleaned_lines.append(line)
    return "\n".join(cleaned_lines)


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

        top_margin = page_height * 0.025
        bottom_margin = page_height * 0.975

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
    """Detect whether the pattern contains color-count tapestry rows (numbered or bare single-stitch colors)."""
    matches = list(_TAPESTRY_ROW_HEADER_RE.finditer(cleaned_text))
    if len(matches) < 3:
        return False

    valid_runs_total = 0
    rows_checked = 0
    for i in range(min(5, len(matches) - 1)):
        body = _strip_pdf_noise_and_empty_forms(cleaned_text[matches[i].end() : matches[i + 1].start()])
        parts = [p.strip() for p in body.split(",") if p.strip()]
        valid_runs_total += sum(1 for p in parts if _SINGLE_COLOR_RUN_RE.match(p))
        rows_checked += 1

    return valid_runs_total >= max(2, rows_checked)


def _parse_single_color_run(
    count_str: str | None,
    raw_color: str,
    loop: LoopType,
    stitch_code: CanonicalStitchCode = CanonicalStitchCode.SC,
    qualifier: str | None = None,
) -> StitchToken:
    color_clean = _TRAILING_QUALIFIER_RE.sub("", raw_color or "")
    color_clean = re.sub(r"\s*\([^)]*\)\s*$", "", color_clean)
    color_clean = re.sub(
        r"\b(?:blo|flo|tbl)\s+(?:sc|hdc|dc|tr|sl\s*st)\b",
        "",
        color_clean,
        flags=re.IGNORECASE,
    )
    color_clean = " ".join(color_clean.split()).strip(" .;-/")
    color_clean = _COLOR_TYPO_MAP.get(color_clean.lower(), color_clean)
    count = int(count_str) if count_str else 1

    resolved_loop = loop
    if qualifier and re.search(r"\bblo\b", qualifier, re.IGNORECASE):
        resolved_loop = LoopType.BLO
    elif qualifier and re.search(r"\bflo\b", qualifier, re.IGNORECASE):
        resolved_loop = LoopType.FLO

    return StitchToken(
        code=stitch_code,
        count=count,
        loop=resolved_loop,
        color=color_clean,
    )


def _parse_tapestry_row_body(
    body_text: str,
    loop: LoopType = LoopType.BLO,
    row_num: int | None = None,
    expected_row_stitches: int | None = None,
    strict: bool = True,
    warnings: list[str] | None = None,
) -> tuple[list[InstructionToken], int | None]:
    """
    Convert a multi-page merged tapestry row string into StitchToken and RepeatToken objects.
    Handles both explicit counts ('11 Dark Gray') and bare single-stitch runs ('Dark Gray', 'Blue').
    """
    body_text = re.split(r"(?:^|\n)\s*Total\s*:", body_text, maxsplit=1, flags=re.IGNORECASE)[0]
    body_text = _strip_pdf_noise_and_empty_forms(body_text)

    body_text = re.sub(
        r"\bPage\s+(?:of\s+\d+\s+\d+|\d+\s+of\s+\d+|\d+)\b",
        " ",
        body_text,
        flags=re.IGNORECASE,
    )

    explicit_count: int | None = None
    count_match = re.search(r"\((\d+)\s*(?:stitches|sts)?\s*\)\s*$", body_text.strip(), re.IGNORECASE)
    if count_match:
        explicit_count = int(count_match.group(1))
        body_text = body_text[: count_match.start()]

    normalized = re.sub(r"\s+", " ", body_text).replace(" ,", ",").strip()

    tokens: list[InstructionToken] = []
    pos = 0
    segments: list[tuple[bool, Any]] = []

    for rep_match in _REPEAT_BLOCK_RE.finditer(normalized):
        before = normalized[pos : rep_match.start()]
        if before.strip():
            segments.append((False, before))
        repeat_times = int(rep_match.group("times_a") or rep_match.group("times_b"))
        segments.append((True, (repeat_times, rep_match.group("inner"))))
        pos = rep_match.end()

    tail = normalized[pos:]
    if tail.strip():
        segments.append((False, tail))

    def _parse_comma_runs(chunk: str, is_final_chunk: bool = False) -> list[StitchToken]:
        out: list[StitchToken] = []
        chunk = re.sub(r"\.\s+(?=(?:\d+\s*)?[A-Za-z])", ", __ROW_BREAK__ ", chunk)
        parts = [p.strip() for p in chunk.split(",") if p.strip()]
        for i, part in enumerate(parts):
            if part.startswith("__ROW_BREAK__"):
                part = part.replace("__ROW_BREAK__", "", 1).strip()
            if _STANDALONE_QUALIFIER_RE.match(part):
                continue
            m = _SINGLE_COLOR_RUN_RE.match(part)
            if not m:
                if is_final_chunk and i == len(parts) - 1 and re.fullmatch(r"\d+[.;]*", part):
                    count_val = int(re.sub(r"\D", "", part))
                    target_for_row = explicit_count or expected_row_stitches
                    if target_for_row is not None:
                        so_far = sum(
                            (t.times * sum(s.count for s in t.sequence))
                            if isinstance(t, RepeatToken)
                            else t.count
                            for t in (tokens + out)
                        )
                        if target_for_row - so_far > 0:
                            count_val = target_for_row - so_far
                    border_color = next(
                        (
                            t.color
                            for t in (tokens + out)
                            if isinstance(t, StitchToken) and t.color
                        ),
                        "Black",
                    )
                    out.append(
                        StitchToken(
                            code=CanonicalStitchCode.SC,
                            count=count_val,
                            loop=loop,
                            color=border_color,
                        )
                    )
                    continue
                if not strict:
                    if warnings is not None:
                        warnings.append(
                            f"Row {row_num or '?'}: skipped unparsed token {part!r} in context {normalized!r}"
                        )
                    continue
                raise ValueError(
                    f"Row {row_num or '?'}: could not parse tapestry token {part!r} in context {normalized!r}"
                )
            if m.group("count") is None and warnings is not None:
                warnings.append(f"Row {row_num or '?'}: assumed count=1 for bare color {part!r}")
            out.append(
                _parse_single_color_run(
                    m.group("count"),
                    m.group("color"),
                    loop,
                    qualifier=m.groupdict().get("qualifier"),
                )
            )
        return out

    for idx, (is_repeat, payload) in enumerate(segments):
        is_last_segment = idx == len(segments) - 1
        if is_repeat:
            repeat_times, inner_str = payload
            inner_tokens = _parse_comma_runs(inner_str, is_final_chunk=False)
            if inner_tokens:
                tokens.append(RepeatToken(times=repeat_times, sequence=inner_tokens))
        else:
            tokens.extend(_parse_comma_runs(payload, is_final_chunk=is_last_segment))

    target_total = explicit_count or expected_row_stitches
    parsed_total = sum(
        (tok.times * sum(s.count for s in tok.sequence))
        if isinstance(tok, RepeatToken)
        else tok.count
        for tok in tokens
    )
    if target_total is not None and parsed_total != target_total:
        msg = (
            f"Row {row_num or '?'} stitch count mismatch: "
            f"parsed {parsed_total} sts, expected {target_total} sts."
        )
        if strict:
            raise ValueError(msg)
        if warnings is not None:
            warnings.append(msg)

    return tokens, explicit_count


def _parse_tapestry_sections(
    cleaned_text: str,
    strict: bool = True,
    warnings: list[str] | None = None,
) -> tuple[str, list[SectionAST]]:
    """
    Deterministically parses all tapestry rows in Python for $0.00, merging rows split
    across page breaks and validating per-row stitch totals.
    Returns (cleaned_intro_text_for_metadata_llm, parsed_sections).
    """
    row_matches = list(_TAPESTRY_ROW_HEADER_RE.finditer(cleaned_text))
    first_row_idx = row_matches[0].start()
    raw_intro_text = cleaned_text[:first_row_idx]
    clean_intro_text = _strip_pdf_noise_and_empty_forms(raw_intro_text)

    loop_mode = (
        LoopType.BLO
        if re.search(r"back\s+loop\s+only|\bBLO\b", clean_intro_text, re.IGNORECASE)
        else LoopType.BOTH
    )

    rows: list[RowAST] = []

    foundation_match = _FOUNDATION_RE.search(clean_intro_text)
    grid_match = _GRID_DIMENSIONS_RE.search(clean_intro_text)
    has_foundation = False
    inferred_row_total: int | None = None

    if foundation_match:
        has_foundation = True
        f_count = int(foundation_match.group(1))
        f_color = foundation_match.group(2).strip() if foundation_match.group(2) else None
        inferred_row_total = f_count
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
    elif grid_match:
        inferred_row_total = int(grid_match.group(1))

    next_db_row_num = 2 if has_foundation else 1
    for idx, match in enumerate(row_matches):
        orig_row_num = int(match.group(1))
        body_start = match.end()
        body_end = row_matches[idx + 1].start() if idx + 1 < len(row_matches) else len(cleaned_text)
        raw_body = _strip_pdf_noise_and_empty_forms(cleaned_text[body_start:body_end])

        sub_bodies = [
            b.strip()
            for b in re.split(r"\.\s+(?=(?:\d+\s*)?[A-Za-z][A-Za-z0-9\s\-/]*,)", raw_body)
            if b.strip()
        ] or [raw_body]

        for sub_idx, sub_body in enumerate(sub_bodies):
            display_row_num = orig_row_num + sub_idx
            tokens, explicit_count = _parse_tapestry_row_body(
                sub_body,
                loop=loop_mode,
                row_num=display_row_num,
                expected_row_stitches=inferred_row_total,
                strict=strict,
                warnings=warnings,
            )
            if explicit_count is not None:
                inferred_row_total = explicit_count

            rows.append(
                RowAST(
                    row_number=next_db_row_num,
                    row_label=f"Row {display_row_num}",
                    tokens=tokens,
                    expected_stitch_count=explicit_count or inferred_row_total,
                    directional_side="RS",
                )
            )
            next_db_row_num += 1

    if not has_foundation and rows:
        counts = [r.expected_stitch_count for r in rows if r.expected_stitch_count]
        fallback_count = (
            max(set(counts), key=counts.count)
            if counts
            else (inferred_row_total or rows[0].expected_stitch_count)
        )
        if fallback_count and fallback_count > 0:
            foundation_row = RowAST(
                row_number=1,
                row_label="Foundation",
                tokens=[
                    StitchToken(
                        code=CanonicalStitchCode.CH,
                        count=fallback_count,
                        loop=LoopType.BOTH,
                        color=None,
                    )
                ],
                expected_stitch_count=fallback_count,
                directional_side="RS",
            )
            rows = [foundation_row, *rows]
            for i, r in enumerate(rows, start=1):
                r.row_number = i

    section = SectionAST(
        name="Graphgan Panel",
        construction_type=(
            ConstructionType.TAPESTRY_BLO
            if loop_mode == LoopType.BLO
            else ConstructionType.TURNED_ROWS
        ),
        make_quantity=1,
        rows=rows,
    )
    return clean_intro_text, [section]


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
    strict: bool = True,
    warnings: list[str] | None = None,
) -> ParsedPatternDocument:
    palette_prompt_addon = (
        f"\n\nTARGET PALETTE OVERRIDE: Map the pattern colors to: {target_palette}"
        if target_palette and target_palette.strip()
        else ""
    )

    try:
        if _is_tapestry_color_pattern(cleaned_text):
            intro_text, sections = _parse_tapestry_sections(
                cleaned_text,
                strict=strict,
                warnings=warnings,
            )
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
            _populate_missing_foundation_color(sections, final_colors)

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
        max_tokens = int(os.environ.get("OPENROUTER_MAX_TOKENS", "16384"))
        completion = await openrouter_client.chat.completions.create(
            model=model,
            temperature=0.0,
            max_tokens=max_tokens,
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

        choice = completion.choices[0]
        if choice.finish_reason == "length":
            raise RuntimeError(
                f"LLM output truncated at max_tokens={max_tokens} while parsing non-tapestry pattern AST."
            )

        raw_content = choice.message.content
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
    strict: bool = True,
    warnings: list[str] | None = None,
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
        strict=strict,
        warnings=warnings,
    )

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(parsed_doc.model_dump_json(indent=2), encoding="utf-8")
    return parsed_doc
