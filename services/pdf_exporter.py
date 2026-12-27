import html
import re
from copy import deepcopy
from typing import Any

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


def _html_to_plain_text(raw: str) -> str:
    """Convert rich-text HTML notes into clean, readable plain text for FPDF."""
    if not raw:
        return ""
    text = raw
    # Turn list items and block endings into clean line breaks/bullets
    text = re.sub(r"<li[^>]*>\s*(?:<p[^>]*>)?", "\n- ", text, flags=re.IGNORECASE)
    text = re.sub(r"</(?:p|li|ul|ol|div)>|<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    # Strip all remaining HTML tags (<b>, <i>, <code>, <span>, attributes, etc.)
    text = re.sub(r"<[^>]+>", "", text)
    # Decode entities (&amp;, &quot;, &nbsp;, etc.) and collapse blank lines
    text = html.unescape(text)
    lines = [re.sub(r"\s+", " ", line).strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def _set_attr_or_key(obj: Any, attr: str, value: Any) -> None:
    if isinstance(obj, dict):
        obj[attr] = value
    elif hasattr(obj, attr):
        setattr(obj, attr, value)


def _get_attr_or_key(obj: Any, attr: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(attr, default)
    return getattr(obj, attr, default)


def render_customized_pattern_pdf(pattern, config) -> bytes:
    pdf = FPDF(orientation="P", unit="mm", format="Letter")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Build color lookup (including label, display_name, and aliases)
    color_map = {}
    for c in _get_attr_or_key(pattern, "colors") or []:
        for key_attr in ("name", "label", "display_name"):
            val = _get_attr_or_key(c, key_attr)
            if isinstance(val, str) and val.strip():
                color_map[val.strip().lower()] = c
        for alias in _get_attr_or_key(c, "aliases") or []:
            if alias:
                color_map[str(alias).strip().lower()] = c

    # Title & Config Summary
    pdf.set_font("Helvetica", "B", 18)
    pdf.set_text_color(31, 41, 55)
    pdf.multi_cell(
        0,
        8,
        _safe_text(_get_attr_or_key(pattern, "title") or "Pattern"),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(1)

    meta_parts = []
    designer = _get_attr_or_key(pattern, "designer")
    if designer:
        meta_parts.append(f"Designer: {designer}")
    meta_parts.append(f"Terms: {config.terminology.value}")
    meta_parts.append(f"Handedness: {config.handedness.capitalize()}")
    scaling_summary = _get_attr_or_key(pattern, "scaling_summary")
    if scaling_summary:
        meta_parts.append(scaling_summary)

    pdf.set_font("Helvetica", "", 9.5)
    pdf.set_text_color(75, 85, 99)
    pdf.multi_cell(0, 5, _safe_text(" | ".join(meta_parts)))
    pdf.ln(4)

    # Scaled Supplies
    pdf.set_font("Helvetica", "B", 13)
    pdf.set_text_color(31, 41, 55)
    pdf.cell(0, 7, "Scaled Supplies", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(1)

    for s in _get_attr_or_key(pattern, "supplies") or []:
        pdf.set_x(pdf.l_margin)
        item_type = _get_attr_or_key(s, "item_type")
        s_name = _get_attr_or_key(s, "name") or ""
        color_code = _get_attr_or_key(s, "color_code")
        pill_color = _get_attr_or_key(s, "pill_color")
        yarn_weight = _get_attr_or_key(s, "yarn_weight")
        scaled_qty = _get_attr_or_key(s, "scaled_quantity")
        unit = _get_attr_or_key(s, "unit")

        if item_type == "yarn":
            c = (
                color_map.get((color_code or "").strip().lower())
                or color_map.get((pill_color or "").strip().lower())
                or color_map.get(s_name.strip().lower())
            )
            pill_label = (
                (_get_attr_or_key(c, "label") or _get_attr_or_key(c, "name") if c else None)
                or (pill_color or "")
            )
            if pill_label:
                bg = _hex_to_rgb(_get_attr_or_key(c, "bg_hex") if c else None, (229, 231, 235))
                fg = _hex_to_rgb(_get_attr_or_key(c, "text_hex") if c else None, (17, 24, 39))
                pdf.set_fill_color(*bg)
                pdf.set_text_color(*fg)
                pdf.set_font("Helvetica", "B", 8.5)
                pill_w = pdf.get_string_width(_safe_text(pill_label)) + 5
                pdf.cell(pill_w, 5.5, _safe_text(pill_label), border=1, fill=True, align="C")
                pdf.cell(2, 5.5, "")

            pdf.set_text_color(31, 41, 55)
            pdf.set_font("Helvetica", "B", 9.5)
            line = s_name
            if color_code:
                line += f" ({color_code})"
            if yarn_weight:
                line += f" [{yarn_weight}]"
            if scaled_qty is not None:
                line += f" - {float(scaled_qty):g} {unit or 'skeins'}"
            pdf.cell(0, 5.5, _safe_text(line), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)

        elif item_type == "hook":
            pdf.set_text_color(31, 41, 55)
            pdf.set_font("Helvetica", "B", 9.5)
            qty = f" - {float(scaled_qty):g} {unit or 'mm'}" if scaled_qty is not None else ""
            pdf.cell(0, 5.5, _safe_text(f"Crochet Hook{qty}"), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
        else:
            pdf.set_text_color(31, 41, 55)
            pdf.set_font("Helvetica", "", 9.5)
            qty = (
                f" - {float(scaled_qty):g} {unit}"
                if (scaled_qty is not None and float(scaled_qty) > 0 and unit and unit != "pcs")
                else ""
            )
            pdf.cell(0, 5.5, _safe_text(f"{s_name}{qty}"), new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)

    pdf.ln(3)

    # Pattern Note Box
    default_stitch = _get_attr_or_key(pattern, "default_stitch")
    note_text = _get_attr_or_key(pattern, "pattern_note") or (
        f"Unless otherwise specified, all stitches are worked in {default_stitch}."
        if default_stitch
        else None
    )
    if note_text:
        clean_note = _html_to_plain_text(note_text)
        pdf.set_fill_color(255, 251, 235)
        pdf.set_draw_color(252, 211, 77)
        pdf.set_text_color(120, 53, 15)
        pdf.set_font("Helvetica", "", 9)
        pdf.multi_cell(0, 5, _safe_text(f"Pattern Note:\n{clean_note}"), border=1, fill=True)
        pdf.ln(4)

    # Sections & Rows
    def _format_tok(tok) -> str:
        loop_val = tok.loop.value if hasattr(tok.loop, "value") else str(tok.loop)
        code_val = tok.code.value if hasattr(tok.code, "value") else str(tok.code)
        st_name = f"{loop_val} {code_val}" if loop_val != "both" else code_val
        is_default = default_stitch and (st_name.lower() == str(default_stitch).lower())
        parts = [str(tok.count)]
        if tok.color:
            parts.append(tok.color)
        if not is_default:
            parts.append(f"({st_name})")
        return " ".join(parts)

    for sec in _get_attr_or_key(pattern, "sections") or []:
        pdf.set_font("Helvetica", "B", 13)
        pdf.set_text_color(31, 41, 55)
        make_qty = _get_attr_or_key(sec, "make_quantity", 1) or 1
        sec_name = _get_attr_or_key(sec, "name") or "Section"
        sec_title = f"{sec_name} (Make {make_qty})" if make_qty > 1 else sec_name
        pdf.cell(0, 7, _safe_text(sec_title), new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1)

        for row in _get_attr_or_key(sec, "rows") or []:
            row_tokens = _get_attr_or_key(row, "tokens")
            if row_tokens:
                chunks = []
                for tok in row_tokens:
                    if tok.kind == "stitch":
                        chunks.append(_format_tok(tok))
                    elif tok.kind == "repeat":
                        inner = ", ".join(_format_tok(i) for i in tok.sequence)
                        chunks.append(f"[{inner}] x {tok.times}")
                body = ", ".join(chunks)
            else:
                body = _get_attr_or_key(row, "instruction_text") or ""

            expected_count = _get_attr_or_key(row, "expected_stitch_count")
            if expected_count is not None:
                body += f" ({expected_count})"

            pdf.set_font("Helvetica", "B", 9)
            pdf.set_text_color(17, 24, 39)
            row_label = _get_attr_or_key(row, "row_label") or ""
            pdf.cell(26, 5, _safe_text(f"[ ] {row_label}:"))

            pdf.set_font("Helvetica", "", 9)
            pdf.set_text_color(55, 65, 81)
            pdf.multi_cell(0, 5, _safe_text(body))
            pdf.ln(1)

    return bytes(pdf.output())


def apply_admin_overrides_to_compiled(compiled: Any, db_pattern: Any) -> Any:
    """
    Overlay Pattern.admin_overrides (and effective_* properties) onto a compiled
    pattern object so printable PDF exports match the live customized pattern view.
    """
    target = deepcopy(compiled)
    overrides: dict[str, Any] = dict(getattr(db_pattern, "admin_overrides", None) or {})

    # 1. Title, designer, and pattern note
    effective_title = getattr(db_pattern, "effective_title", None)
    if effective_title:
        _set_attr_or_key(target, "title", effective_title)

    if "designer" in overrides:
        _set_attr_or_key(target, "designer", overrides["designer"])
    elif getattr(db_pattern, "effective_designer", None):
        _set_attr_or_key(target, "designer", db_pattern.effective_designer)

    if "pattern_note" in overrides:
        _set_attr_or_key(target, "pattern_note", overrides["pattern_note"])
    elif getattr(db_pattern, "effective_pattern_note", None):
        _set_attr_or_key(target, "pattern_note", db_pattern.effective_pattern_note)

    # 2. Colors (merge overridden label/hex fields onto existing compiled color entries)
    color_labels_override = overrides.get("color_labels") or {}
    effective_colors = getattr(db_pattern, "effective_colors", None) or []
    effective_by_name: dict[str, dict[str, Any]] = {}
    for c in effective_colors:
        name = (c.get("name") or "").strip().lower()
        if name:
            effective_by_name[name] = c

    compiled_colors = _get_attr_or_key(target, "colors")
    if isinstance(compiled_colors, list):
        for c in compiled_colors:
            orig_name = (_get_attr_or_key(c, "name") or "").strip()
            key = orig_name.lower()
            eff = effective_by_name.get(key)
            if eff:
                label_val = eff.get("label")
                if label_val:
                    _set_attr_or_key(c, "label", label_val)
                    _set_attr_or_key(c, "display_name", label_val)
                if eff.get("bg_hex"):
                    _set_attr_or_key(c, "bg_hex", eff["bg_hex"])
                if eff.get("text_hex"):
                    _set_attr_or_key(c, "text_hex", eff["text_hex"])

            raw_lbl = color_labels_override.get(orig_name) or color_labels_override.get(key)
            if isinstance(raw_lbl, str) and raw_lbl.strip():
                _set_attr_or_key(c, "label", raw_lbl.strip())
                _set_attr_or_key(c, "display_name", raw_lbl.strip())

    # 3. Supplies (if admin overrode supplies, map to compiled supply shape while preserving scaled_quantity)
    if "supplies" in overrides and isinstance(overrides["supplies"], list):
        existing_supplies = _get_attr_or_key(target, "supplies") or []
        existing_by_id = {
            _get_attr_or_key(s, "id"): s
            for s in existing_supplies
            if _get_attr_or_key(s, "id") is not None
        }
        sample_supply = existing_supplies[0] if existing_supplies else None
        supply_cls = (
            type(sample_supply)
            if sample_supply is not None and not isinstance(sample_supply, dict)
            else None
        )

        rebuilt_supplies = []
        for idx, item in enumerate(overrides["supplies"]):
            matched = existing_by_id.get(item.get("id"))
            if matched is None and idx < len(existing_supplies):
                matched = existing_supplies[idx]

            matched_scaled_qty = (
                _get_attr_or_key(matched, "scaled_quantity") if matched is not None else None
            )
            qty_val = item.get("quantity")
            scaled_qty = matched_scaled_qty if matched_scaled_qty is not None else qty_val

            payload = {
                "id": item.get("id") or f"override-{idx}",
                "item_type": item.get("item_type")
                or _get_attr_or_key(matched, "item_type")
                or "yarn",
                "name": item.get("name") or _get_attr_or_key(matched, "name") or "",
                "color_code": item.get("color_code")
                if "color_code" in item
                else _get_attr_or_key(matched, "color_code"),
                "pill_color": item.get("pill_color")
                if "pill_color" in item
                else _get_attr_or_key(matched, "pill_color"),
                "yarn_weight": item.get("yarn_weight")
                if "yarn_weight" in item
                else _get_attr_or_key(matched, "yarn_weight"),
                "original_quantity": item.get("original_quantity")
                if item.get("original_quantity") is not None
                else (_get_attr_or_key(matched, "original_quantity") or qty_val or 0),
                "quantity": qty_val,
                "scaled_quantity": scaled_qty if scaled_qty is not None else 0,
                "unit": item.get("unit") or _get_attr_or_key(matched, "unit") or "skeins",
            }

            if supply_cls is not None:
                model_fields = getattr(supply_cls, "model_fields", None)
                dataclass_fields = getattr(supply_cls, "__dataclass_fields__", None)
                allowed_keys = set(model_fields or dataclass_fields or payload.keys())
                filtered = {k: v for k, v in payload.items() if k in allowed_keys}

                try:
                    if hasattr(supply_cls, "model_validate"):
                        rebuilt_supplies.append(supply_cls.model_validate(filtered))
                    else:
                        rebuilt_supplies.append(supply_cls(**filtered))
                except Exception:
                    rebuilt_supplies.append(payload)
            else:
                rebuilt_supplies.append(payload)

        _set_attr_or_key(target, "supplies", rebuilt_supplies)

    return target
