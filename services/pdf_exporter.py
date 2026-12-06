import re
from fpdf import FPDF


def _hex_to_rgb(hex_str: str | None, fallback: tuple[int, int, int]) -> tuple[int, int, int]:
    if not hex_str:
        return fallback
    cleaned = hex_str.strip().lstrip("#")
    if len(cleaned) != 6:
        return fallback
    try:
        return (int(cleaned[0:2], 16), int(cleaned[2:4], 16), int(cleaned[4:6], 16))
    except ValueError:
        return fallback


def _safe_text(text: str) -> str:
    """Normalize Unicode symbols so standard Helvetica PDF fonts render cleanly."""
    return (
        text.replace("—", "-")
        .replace("–", "-")
        .replace("×", "x")
        .replace("←", "<-")
        .replace("→", "->")
        .replace("’", "'")
        .replace("“", '"')
        .replace("”", '"')
        .encode("latin-1", "replace")
        .decode("latin-1")
    )


def render_customized_pattern_pdf(pattern, config) -> bytes:
    pdf = FPDF(orientation="P", unit="mm", format="Letter")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Build color lookup (including aliases)
    color_map = {}
    for c in getattr(pattern, "colors", None) or []:
        color_map[c.name.lower()] = c
        if getattr(c, "display_name", None):
            color_map[c.display_name.lower()] = c
        for alias in getattr(c, "aliases", None) or []:
            color_map[alias.lower()] = c

    # Title & Config Summary
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_text_color(31, 41, 55)
    pdf.cell(0, 9, _safe_text(pattern.title), new_x="LMARGIN", new_y="NEXT")

    meta_parts = []
    if getattr(pattern, "designer", None):
        meta_parts.append(f"Designer: {pattern.designer}")
    meta_parts.append(f"Terms: {config.terminology.value}")
    meta_parts.append(f"Handedness: {config.handedness.capitalize()}")
    if getattr(pattern, "scaling_summary", None):
        meta_parts.append(pattern.scaling_summary)

    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_text_color(75, 85, 99)
    pdf.multi_cell(0, 5, _safe_text(" | ".join(meta_parts)))
    pdf.ln(4)

    # Scaled Supplies
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(31, 41, 55)
    pdf.cell(0, 7, "Scaled Supplies", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)

    for s in pattern.supplies:
        pdf.set_x(pdf.l_margin)
        if s.item_type == "yarn":
            c = (
                color_map.get((s.color_code or "").lower())
                or color_map.get((s.pill_color or "").lower())
                or color_map.get((s.name or "").lower())
            )
            pill_label = c.name if c else (s.pill_color or "")
            if pill_label:
                bg = _hex_to_rgb(c.bg_hex if c else None, (229, 231, 235))
                fg = _hex_to_rgb(c.text_hex if c else None, (17, 24, 39))
                pdf.set_fill_color(*bg)
                pdf.set_text_color(*fg)
                pdf.set_font("Helvetica", "B", 8.5)
                pill_w = pdf.get_string_width(_safe_text(pill_label)) + 5
                pdf.cell(pill_w, 5.5, _safe_text(pill_label), border=1, fill=True, align="C")
                pdf.cell(2, 5.5, "")

            pdf.set_text_color(31, 41, 55)
            pdf.set_font("Helvetica", "B", 9.5)
            line = s.name
            if s.color_code:
                line += f" ({s.color_code})"
            if s.yarn_weight:
                line += f" [{s.yarn_weight}]"
            if s.scaled_quantity is not None:
                line += f" - {s.scaled_quantity:g} {s.unit or 'skeins'}"
            pdf.cell(0, 5.5, _safe_text(line), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)

        elif s.item_type == "hook":
            pdf.set_text_color(31, 41, 55)
            pdf.set_font("Helvetica", "B", 9.5)
            qty = f" - {s.scaled_quantity:g} {s.unit or 'mm'}" if s.scaled_quantity is not None else ""
            pdf.cell(0, 5.5, _safe_text(f"Crochet Hook{qty}"), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
        else:
            pdf.set_text_color(31, 41, 55)
            pdf.set_font("Helvetica", "", 9.5)
            qty = f" - {s.scaled_quantity:g} {s.unit}" if (s.scaled_quantity is not None and s.unit and s.unit != "pcs") else ""
            pdf.cell(0, 5.5, _safe_text(f"{s.name}{qty}"), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)

    pdf.ln(3)

    # Pattern Note Box
    note_text = getattr(pattern, "pattern_note", None) or (
        f"Unless otherwise specified, all stitches are worked in {pattern.default_stitch}."
        if getattr(pattern, "default_stitch", None)
        else None
    )
    if note_text:
        pdf.set_fill_color(255, 251, 235)
        pdf.set_draw_color(252, 211, 77)
        pdf.set_text_color(120, 53, 15)
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(0, 5, _safe_text(f"Pattern Note: {note_text}"), border=1, fill=True)
        pdf.ln(4)

    # Sections & Rows
    def _format_tok(tok) -> str:
        st_name = f"{tok.loop.value} {tok.code.value}" if tok.loop.value != "both" else tok.code.value
        is_default = pattern.default_stitch and (st_name.lower() == pattern.default_stitch.lower())
        parts = [str(tok.count)]
        if tok.color:
            parts.append(tok.color)
        if not is_default:
            parts.append(f"({st_name})")
        return " ".join(parts)

    for sec in pattern.sections:
        pdf.set_font("Helvetica", "B", 13)
        pdf.set_text_color(31, 41, 55)
        sec_title = f"{sec.name} (Make {sec.make_quantity})" if sec.make_quantity > 1 else sec.name
        pdf.cell(0, 7, _safe_text(sec_title), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)

        for row in sec.rows:
            if row.tokens:
                chunks = []
                for tok in row.tokens:
                    if tok.kind == "stitch":
                        chunks.append(_format_tok(tok))
                    elif tok.kind == "repeat":
                        inner = ", ".join(_format_tok(i) for i in tok.sequence)
                        chunks.append(f"[{inner}] x {tok.times}")
                body = ", ".join(chunks)
            else:
                body = row.instruction_text or ""

            if row.expected_stitch_count is not None:
                body += f" ({row.expected_stitch_count})"

            pdf.set_font("Helvetica", "B", 9)
            pdf.set_text_color(17, 24, 39)
            pdf.cell(26, 5, _safe_text(f"[ ] {row.row_label}:"))

            pdf.set_font("Helvetica", "", 9)
            pdf.set_text_color(55, 65, 81)
            pdf.multi_cell(0, 5, _safe_text(body))
            pdf.ln(1)

    return bytes(pdf.output())
