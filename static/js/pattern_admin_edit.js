document.addEventListener("DOMContentLoaded", () => {
  const modal = document.getElementById("admin-pattern-modal");
  const form = document.getElementById("admin-pattern-form");
  const openBtn = document.getElementById("open-admin-edit-btn");
  const closeBtn = document.getElementById("close-admin-edit-btn");
  const cancelBtn = document.getElementById("cancel-admin-edit-btn");
  const clearOverridesBtn = document.getElementById("admin-clear-overrides-btn");
  const saveBtn = document.getElementById("save-admin-edit-btn");
  const statusEl = document.getElementById("admin-save-status");
  const colorPillsList = document.getElementById("admin-color-pills-list");
  const suppliesList = document.getElementById("admin-supplies-list");
  const addSupplyBtn = document.getElementById("admin-add-supply-btn");
  const tutorialsList = document.getElementById("admin-tutorials-list");
  const addTutorialBtn = document.getElementById("admin-add-tutorial-btn");
  const initialDataEl = document.getElementById("admin-initial-data");
  const noteEditor = document.getElementById("admin-note-editor");
  const noteHidden = document.getElementById("admin-note-hidden");

  if (!modal || !form || !openBtn) return;

  const patternId = form.dataset.patternId || document.body.dataset.patternId;

  let initialState = { colors: [], supplies: [], tutorials: [] };
  if (initialDataEl && initialDataEl.textContent) {
    try {
      const parsed = JSON.parse(initialDataEl.textContent);
      initialState = {
        colors: Array.isArray(parsed.colors) ? parsed.colors : [],
        supplies: Array.isArray(parsed.supplies) ? parsed.supplies : [],
        tutorials: Array.isArray(parsed.tutorials) ? parsed.tutorials : [],
      };
    } catch (err) {
      console.warn("Could not parse #admin-initial-data:", err);
    }
  }

  function escapeAttr(value) {
    return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[ch]));
  }

  function normalizeHex(value, fallback = "#e5e7eb") {
    const raw = String(value ?? "").trim();
    const withHash = raw.startsWith("#") ? raw : `#${raw}`;
    if (/^#[0-9a-fA-F]{6}$/.test(withHash)) {
      return withHash.toLowerCase();
    }
    return fallback;
  }

  function normalizeKey(raw) {
    if (!raw) return "";
    if (window.PatternPalette?.normalizeKey) {
      return window.PatternPalette.normalizeKey(raw) || String(raw).trim();
    }
    return String(raw).trim().replace(/\s+/g, " ");
  }

  function computeContrastTextHex(hex) {
    const clean = normalizeHex(hex, "#6b7280").slice(1);
    const r = parseInt(clean.slice(0, 2), 16) / 255;
    const g = parseInt(clean.slice(2, 4), 16) / 255;
    const b = parseInt(clean.slice(4, 6), 16) / 255;
    const lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
    return lum > 0.55 ? "#111827" : "#ffffff";
  }

  function setStatus(message, isError = false) {
    if (!statusEl) return;
    statusEl.textContent = message;
    statusEl.style.color = isError ? "#b91c1c" : "#065f46";
  }

  function renderColorPillInputs(colors) {
    if (!colorPillsList) return;
    if (!colors.length) {
      colorPillsList.innerHTML = `<p style="margin:0;font-size:0.85rem;color:#6b7280;">No color pills defined on this pattern.</p>`;
      return;
    }

    colorPillsList.innerHTML = colors
      .map((c) => {
        const origName = c.name || "";
        const currentLabel = c.label || c.display_name || origName;
        const bg = normalizeHex(c.bg_hex, "#e5e7eb");
        const fg = c.text_hex || computeContrastTextHex(bg);

        return `
          <div class="admin-color-row"
               data-orig-name="${escapeAttr(origName)}"
               data-initial-bg="${escapeAttr(bg)}"
               style="display:grid;grid-template-columns:minmax(115px,1fr) 1.4fr auto 86px auto;gap:0.45rem;align-items:center;">
            <div style="display:flex;align-items:center;gap:0.4rem;">
              <span class="color-pill js-admin-pill-preview"
                    style="cursor:default;transform:none;box-shadow:none;background-color:${escapeAttr(bg)};color:${escapeAttr(fg)};">
                ${escapeAttr(currentLabel)}
              </span>
            </div>
            <input type="text"
                   class="js-color-label-input"
                   maxlength="32"
                   data-orig-name="${escapeAttr(origName)}"
                   value="${escapeAttr(currentLabel)}"
                   placeholder="Display label for ${escapeAttr(origName)}"
                   style="padding:0.35rem 0.5rem;font-size:0.88rem;" />
            <input type="color"
                   class="js-color-hex-input"
                   data-orig-name="${escapeAttr(origName)}"
                   value="${escapeAttr(bg)}"
                   aria-label="Global hex color for ${escapeAttr(origName)}"
                   title="Global hex color for ${escapeAttr(origName)}"
                   style="width:38px;height:34px;padding:0;border:1px solid #cbd5e1;border-radius:6px;cursor:pointer;" />
            <input type="text"
                   class="js-color-hex-text"
                   data-orig-name="${escapeAttr(origName)}"
                   value="${escapeAttr(bg)}"
                   maxlength="7"
                   aria-label="Hex code for ${escapeAttr(origName)}"
                   placeholder="#rrggbb"
                   style="padding:0.35rem 0.45rem;font-size:0.82rem;font-family:monospace;" />
            <button type="button"
                    class="toolbar-btn secondary js-color-hex-reset"
                    title="Reset hex for ${escapeAttr(origName)}"
                    style="padding:0.3rem 0.5rem;font-size:0.78rem;">
              Reset
            </button>
          </div>
        `;
      })
      .join("");
  }

  colorPillsList?.addEventListener("input", (e) => {
    const row = e.target.closest(".admin-color-row");
    if (!row) return;

    const preview = row.querySelector(".js-admin-pill-preview");
    const labelInput = row.querySelector(".js-color-label-input");
    const hexInput = row.querySelector(".js-color-hex-input");
    const hexText = row.querySelector(".js-color-hex-text");
    const origName = row.dataset.origName || "";

    if (e.target.matches(".js-color-label-input") && preview) {
      preview.textContent = labelInput?.value?.trim() || origName;
    } else if (e.target.matches(".js-color-hex-input")) {
      const norm = normalizeHex(hexInput.value, row.dataset.initialBg || "#e5e7eb");
      if (hexText) hexText.value = norm;
      if (preview) {
        preview.style.backgroundColor = norm;
        preview.style.color = computeContrastTextHex(norm);
      }
    } else if (e.target.matches(".js-color-hex-text")) {
      const raw = hexText.value.trim();
      const withHash = raw.startsWith("#") ? raw : `#${raw}`;
      if (/^#[0-9a-fA-F]{6}$/.test(withHash)) {
        const norm = withHash.toLowerCase();
        if (hexInput) hexInput.value = norm;
        if (preview) {
          preview.style.backgroundColor = norm;
          preview.style.color = computeContrastTextHex(norm);
        }
      }
    }
  });

  colorPillsList?.addEventListener("click", (e) => {
    const resetBtn = e.target.closest(".js-color-hex-reset");
    if (!resetBtn) return;
    const row = resetBtn.closest(".admin-color-row");
    if (!row) return;

    const initialBg = normalizeHex(row.dataset.initialBg, "#e5e7eb");
    const initialFg = computeContrastTextHex(initialBg);
    const hexInput = row.querySelector(".js-color-hex-input");
    const hexText = row.querySelector(".js-color-hex-text");
    const preview = row.querySelector(".js-admin-pill-preview");

    if (hexInput) hexInput.value = initialBg;
    if (hexText) hexText.value = initialBg;
    if (preview) {
      preview.style.backgroundColor = initialBg;
      preview.style.color = initialFg;
    }
  });

  function buildColorLookup(colors) {
    const byKey = {};
    (colors || []).forEach((c) => {
      const entry = {
        name: c.name || "",
        label: c.label || c.display_name || c.name || "",
        bg: normalizeHex(c.bg_hex, "#e5e7eb"),
        text: normalizeHex(c.text_hex, computeContrastTextHex(c.bg_hex || "#e5e7eb")),
      };
      [c.name, c.label, c.display_name].forEach((k) => {
        if (k) byKey[String(k).trim().toLowerCase()] = entry;
      });
    });
    return byKey;
  }

  function renderVisibleSuppliesList(supplies, colors) {
    const listEl =
      document.querySelector("[data-supplies-list]") || document.getElementById("supplies-list");
    if (!listEl || !Array.isArray(supplies)) return;

    const colorLookup = buildColorLookup(colors);

    listEl.innerHTML = supplies
      .map((s) => {
        const qtyVal =
          s.scaled_quantity !== undefined && s.scaled_quantity !== null
            ? s.scaled_quantity
            : s.quantity;
        const qtyHtml =
          qtyVal !== undefined && qtyVal !== null
            ? `<span>— <strong>${escapeAttr(Number(qtyVal))}</strong> ${escapeAttr(s.unit || "skeins")}</span>`
            : "";

        if (s.item_type === "yarn") {
          const pillKey = String(s.pill_color || "").trim().toLowerCase();
          const codeKey = String(s.color_code || "").trim().toLowerCase();
          const nameKey = String(s.name || "").trim().toLowerCase();
          const match = colorLookup[pillKey] || colorLookup[codeKey] || colorLookup[nameKey];

          const pillLabel = match?.label || s.pill_color || "";
          const pillBg = match?.bg || "#e5e7eb";
          const pillText = match?.text || "#111827";
          const colorKey = (match?.name || s.pill_color || "").toLowerCase();

          const pillHtml = pillLabel
            ? `<span class="color-pill"
                     data-color-key="${escapeAttr(colorKey)}"
                     data-color-pill="${escapeAttr(match?.name || s.pill_color || "")}"
                     data-base-label="${escapeAttr(pillLabel)}"
                     data-default-bg="${escapeAttr(pillBg)}"
                     data-default-text="${escapeAttr(pillText)}"
                     style="cursor:default;transform:none;box-shadow:none;background-color:${escapeAttr(pillBg)};color:${escapeAttr(pillText)};">${escapeAttr(pillLabel)}</span>`
            : "";

          const codeHtml = s.color_code ? `<span>(${escapeAttr(s.color_code)})</span>` : "";
          const weightHtml = s.yarn_weight
            ? `<span style="color:#6b7280;font-size:0.88rem;">[${escapeAttr(s.yarn_weight)}]</span>`
            : "";

          return `<li style="display:flex;align-items:center;flex-wrap:wrap;gap:0.45rem;">${pillHtml}<strong>${escapeAttr(s.name)}</strong>${codeHtml}${weightHtml}${qtyHtml}</li>`;
        }

        if (s.item_type === "hook") {
          const hookQty =
            qtyVal !== undefined && qtyVal !== null
              ? `<span>— <strong>${escapeAttr(Number(qtyVal))} ${escapeAttr(s.unit || "mm")}</strong></span>`
              : "";
          return `<li style="display:flex;align-items:center;flex-wrap:wrap;gap:0.45rem;"><strong>Crochet Hook</strong>${hookQty}</li>`;
        }

        return `<li style="display:flex;align-items:center;flex-wrap:wrap;gap:0.45rem;"><strong>${escapeAttr(s.name)}</strong>${qtyHtml}</li>`;
      })
      .join("");
  }

  function buildSupplyRowHtml(supply = {}) {
    const itemType = supply.item_type || "yarn";
    const id = supply.id || "";
    const name = supply.name || "";
    const colorCode = supply.color_code || "";
    const pillColor = supply.pill_color || "";
    const yarnWeight = supply.yarn_weight || "";
    const qty =
      supply.quantity !== undefined && supply.quantity !== null
        ? supply.quantity
        : supply.scaled_quantity !== undefined && supply.scaled_quantity !== null
        ? supply.scaled_quantity
        : "";
    const unit = supply.unit || (itemType === "hook" ? "mm" : "skeins");

    return `
      <div class="admin-supply-row"
           data-supply-id="${escapeAttr(id)}"
           style="display:grid;grid-template-columns:95px minmax(140px,1.5fr) 90px 90px 85px 75px auto;gap:0.4rem;align-items:center;background:#f9fafb;padding:0.45rem;border-radius:6px;border:1px solid #e5e7eb;">
        <select class="js-supply-type" aria-label="Supply type" style="padding:0.3rem;font-size:0.82rem;">
          <option value="yarn" ${itemType === "yarn" ? "selected" : ""}>yarn</option>
          <option value="hook" ${itemType === "hook" ? "selected" : ""}>hook</option>
          <option value="notion" ${itemType === "notion" ? "selected" : ""}>notion</option>
        </select>
        <input type="text"
               class="js-supply-name"
               value="${escapeAttr(name)}"
               placeholder="Supply name *"
               required
               style="padding:0.3rem 0.45rem;font-size:0.84rem;" />
        <input type="text"
               class="js-supply-color-code"
               value="${escapeAttr(colorCode)}"
               placeholder="Code"
               style="padding:0.3rem 0.45rem;font-size:0.84rem;" />
        <input type="text"
               class="js-supply-pill-color"
               value="${escapeAttr(pillColor)}"
               placeholder="Pill color"
               style="padding:0.3rem 0.45rem;font-size:0.84rem;" />
        <input type="number"
               step="any"
               class="js-supply-qty"
               value="${escapeAttr(qty)}"
               placeholder="Qty"
               style="padding:0.3rem 0.45rem;font-size:0.84rem;" />
        <input type="text"
               class="js-supply-unit"
               value="${escapeAttr(unit)}"
               placeholder="Unit"
               style="padding:0.3rem 0.45rem;font-size:0.84rem;" />
        <button type="button"
                class="js-remove-supply-btn"
                title="Remove supply item"
                style="padding:0.25rem 0.45rem;font-size:0.8rem;color:#991b1b;">
          ✕
        </button>
        <input type="hidden" class="js-supply-weight" value="${escapeAttr(yarnWeight)}" />
      </div>
    `;
  }

  function renderSupplyRows(supplies) {
    if (!suppliesList) return;
    if (!supplies.length) {
      suppliesList.innerHTML = `<p style="margin:0;font-size:0.85rem;color:#6b7280;">No supplies listed yet. Click "+ Add Supply Item" to add one.</p>`;
      return;
    }
    suppliesList.innerHTML = supplies.map((s) => buildSupplyRowHtml(s)).join("");
  }

  function extractPreviewId(rawUrl) {
    const m = String(rawUrl || "").match(/(?:v=|youtu\.be\/|shorts\/|embed\/|live\/)([A-Za-z0-9_-]{11})/);
    return m ? m[1] : "";
  }

  function buildTutorialRowHtml(tutorial = {}) {
    const title = tutorial.title || "";
    const url =
      tutorial.url ||
      tutorial.youtube_url ||
      (tutorial.youtube_id ? `https://www.youtube.com/watch?v=${tutorial.youtube_id}` : "");
    const hidden = Boolean(tutorial.hidden);
    const startSec =
      tutorial.start_sec !== undefined && tutorial.start_sec !== null
        ? tutorial.start_sec
        : "";
    const vidId = tutorial.youtube_id || extractPreviewId(url);

    return `
      <div class="admin-tutorial-row"
           data-start-sec="${escapeAttr(startSec)}"
           style="display:grid;grid-template-columns:auto minmax(130px,1fr) minmax(170px,1.4fr) auto auto;gap:0.4rem;align-items:center;background:${hidden ? "#fef3c7" : "#f9fafb"};padding:0.45rem;border-radius:6px;border:1px solid #e5e7eb;">
        <div style="display:flex;flex-direction:column;gap:2px;">
          <button type="button" class="js-move-tutorial-up" title="Move up" style="padding:0.1rem 0.35rem;font-size:0.75rem;line-height:1;">↑</button>
          <button type="button" class="js-move-tutorial-down" title="Move down" style="padding:0.1rem 0.35rem;font-size:0.75rem;line-height:1;">↓</button>
        </div>
        <input type="text"
               class="js-tutorial-title"
               value="${escapeAttr(title)}"
               placeholder="Tutorial title"
               style="padding:0.3rem 0.45rem;font-size:0.84rem;" />
        <div>
          <input type="url"
                 class="js-tutorial-url"
                 value="${escapeAttr(url)}"
                 placeholder="https://www.youtube.com/watch?v=..."
                 style="width:100%;padding:0.3rem 0.45rem;font-size:0.84rem;" />
          ${vidId ? `<a href="https://youtu.be/${escapeAttr(vidId)}" target="_blank" rel="noopener noreferrer" style="font-size:0.72rem;color:#2563eb;">ID: ${escapeAttr(vidId)} ↗</a>` : ""}
        </div>
        <label style="display:inline-flex;align-items:center;gap:0.25rem;font-size:0.78rem;white-space:nowrap;">
          <input type="checkbox" class="js-tutorial-hidden" ${hidden ? "checked" : ""} />
          Hidden
        </label>
        <button type="button"
                class="js-remove-tutorial-btn"
                title="Remove tutorial link"
                style="padding:0.25rem 0.45rem;font-size:0.8rem;color:#991b1b;">
          ✕
        </button>
      </div>
    `;
  }

  function collectTutorialsFromForm() {
    if (!tutorialsList) return [];
    const rows = Array.from(tutorialsList.querySelectorAll(".admin-tutorial-row"));
    return rows
      .map((row, idx) => {
        const url = row.querySelector(".js-tutorial-url")?.value?.trim() || "";
        if (!url) return null;
        const title = row.querySelector(".js-tutorial-title")?.value?.trim() || `Tutorial ${idx + 1}`;
        const hidden = Boolean(row.querySelector(".js-tutorial-hidden")?.checked);
        const rawStart = row.dataset.startSec;
        const startSec =
          rawStart !== undefined && rawStart !== "" && Number.isFinite(Number(rawStart))
            ? Number(rawStart)
            : undefined;
        return {
          title,
          url,
          hidden,
          ...(startSec !== undefined ? { start_sec: startSec } : {}),
        };
      })
      .filter(Boolean);
  }

  tutorialsList?.addEventListener("click", (e) => {
    const row = e.target.closest(".admin-tutorial-row");
    if (!row) return;
    if (e.target.closest(".js-remove-tutorial-btn")) {
      row.remove();
    } else if (e.target.closest(".js-move-tutorial-up") && row.previousElementSibling) {
      row.parentNode.insertBefore(row, row.previousElementSibling);
    } else if (e.target.closest(".js-move-tutorial-down") && row.nextElementSibling) {
      row.parentNode.insertBefore(row, row.nextElementSibling.nextSibling);
    }
  });

  function renderTutorialRows(tutorials) {
    if (!tutorialsList) return;
    if (!tutorials.length) {
      tutorialsList.innerHTML = `<p style="margin:0;font-size:0.85rem;color:#6b7280;">No YouTube tutorials linked yet. Click "+ Add YouTube Video" to add one.</p>`;
      return;
    }
    tutorialsList.innerHTML = tutorials.map((t) => buildTutorialRowHtml(t)).join("");
  }

  function collectSuppliesFromForm() {
    if (!suppliesList) return [];
    const rows = Array.from(suppliesList.querySelectorAll(".admin-supply-row"));
    return rows
      .map((row) => {
        const name = row.querySelector(".js-supply-name")?.value?.trim() || "";
        if (!name) return null;

        const rawQty = row.querySelector(".js-supply-qty")?.value;
        const parsedQty =
          rawQty !== undefined && rawQty !== null && String(rawQty).trim() !== ""
            ? Number(rawQty)
            : null;

        const colorCode = row.querySelector(".js-supply-color-code")?.value?.trim() || null;
        const pillColor = row.querySelector(".js-supply-pill-color")?.value?.trim() || null;
        const yarnWeight = row.querySelector(".js-supply-weight")?.value?.trim() || null;
        const unit = row.querySelector(".js-supply-unit")?.value?.trim() || null;
        const itemType = row.querySelector(".js-supply-type")?.value || "yarn";
        const id = row.dataset.supplyId || null;

        return {
          id,
          item_type: itemType,
          name,
          color_code: colorCode,
          pill_color: pillColor,
          yarn_weight: yarnWeight,
          quantity: Number.isFinite(parsedQty) ? parsedQty : null,
          unit,
        };
      })
      .filter(Boolean);
  }

  function collectColorLabelsFromForm() {
    if (!colorPillsList) return {};
    const map = {};
    const inputs = colorPillsList.querySelectorAll(".js-color-label-input");
    inputs.forEach((input) => {
      const origName = input.dataset.origName;
      if (!origName) return;
      map[origName] = input.value.trim().slice(0, 32);
    });
    return map;
  }

  function collectColorOverridesFromForm() {
    if (!colorPillsList) return {};
    const overrides = {};
    const rows = colorPillsList.querySelectorAll(".admin-color-row");
    rows.forEach((row) => {
      const origName = row.dataset.origName;
      if (!origName) return;
      const label = (row.querySelector(".js-color-label-input")?.value || "").trim().slice(0, 32);
      const rawHex = (
        row.querySelector(".js-color-hex-text")?.value ||
        row.querySelector(".js-color-hex-input")?.value ||
        ""
      ).trim();
      const withHash = rawHex.startsWith("#") ? rawHex : `#${rawHex}`;
      const bgHex = /^#[0-9a-fA-F]{6}$/.test(withHash) ? withHash.toLowerCase() : null;

      overrides[origName] = {
        ...(label ? { label } : {}),
        ...(bgHex ? { bg_hex: bgHex, text_hex: computeContrastTextHex(bgHex) } : {}),
      };
    });
    return overrides;
  }

  function formatPillLabel(pill, nextLabel) {
    const count = (pill.dataset.pillCount || "").trim();
    const stitch = (pill.dataset.pillStitch || "").trim();
    if (pill.dataset.pillCount !== undefined) {
      const prefix = count ? `${count}${nextLabel ? " " : ""}` : "";
      const suffix = stitch ? ` (${stitch})` : "";
      return `${prefix}${nextLabel}${suffix}`;
    }
    return nextLabel;
  }

  function buildOverridesMapFromColors(colors) {
    const map = {};
    (colors || []).forEach((c) => {
      const key = normalizeKey(c?.name);
      const hex = normalizeHex(c?.bg_hex, "");
      if (key && hex) {
        map[key] = {
          bg: hex,
          text: c.text_hex || computeContrastTextHex(hex),
          label: c.label || c.name,
        };
      }
    });
    return map;
  }

  function mergeColorOverrides(responseColors, responseOverrides, fallbackOverrides) {
    const merged = buildOverridesMapFromColors(responseColors);
    const extraSources = [responseOverrides, fallbackOverrides];

    extraSources.forEach((src) => {
      if (!src || typeof src !== "object") return;
      Object.entries(src).forEach(([rawKey, entry]) => {
        const key = normalizeKey(rawKey);
        if (!key) return;
        const bg = normalizeHex(
          typeof entry === "string" ? entry : (entry?.bg_hex || entry?.bg || entry?.hex),
          ""
        );
        const prev = merged[key] || {};
        const nextBg = bg || prev.bg || "";
        merged[key] = {
          ...prev,
          ...(entry?.label ? { label: entry.label } : {}),
          ...(nextBg
            ? { bg: nextBg, text: entry?.text_hex || entry?.text || computeContrastTextHex(nextBg) }
            : {}),
        };
      });
    });

    return merged;
  }

  function applyLiveDomUpdates(data, fallbackOverrides = null) {
    if (data.title) {
      const titleEl = document.querySelector("[data-pattern-title]");
      if (titleEl) titleEl.textContent = data.title;
    }

    if (Object.prototype.hasOwnProperty.call(data, "designer")) {
      const designerEl = document.querySelector("[data-pattern-designer]");
      if (designerEl) designerEl.textContent = data.designer || "Unknown";
    }

    if (Object.prototype.hasOwnProperty.call(data, "pattern_note")) {
      const nextNote = data.pattern_note || "";
      const noteEl = document.querySelector("[data-pattern-note]");
      if (noteEl) {
        noteEl.innerHTML = nextNote;
      }
      if (noteEditor) noteEditor.innerHTML = nextNote;
      if (noteHidden) noteHidden.value = nextNote;
    }

    if (Array.isArray(data.colors)) {
      initialState.colors = data.colors;
      data.colors.forEach((c) => {
        if (!c.name) return;
        const nextBg = /^#[0-9a-fA-F]{6}$/.test(String(c.bg_hex || ""))
          ? c.bg_hex.toLowerCase()
          : null;
        if (!nextBg) return;
        const nextFg = /^#[0-9a-fA-F]{6}$/.test(String(c.text_hex || ""))
          ? c.text_hex.toLowerCase()
          : computeContrastTextHex(nextBg);

        const nextLabel = c.label || c.name;
        const normKey = normalizeKey(c.name);
        const lowerKey = normKey.toLowerCase();

        document.querySelectorAll(".color-pill[data-color-key]").forEach((pill) => {
          if (normalizeKey(pill.dataset.colorKey).toLowerCase() !== lowerKey) return;
          pill.dataset.baseLabel = nextLabel;
          pill.dataset.defaultBg = nextBg;
          pill.dataset.defaultText = nextFg;
          pill.style.backgroundColor = nextBg;
          pill.style.color = nextFg;
          if (pill.closest("#palette-editor-details .palette-item")) {
            pill.textContent = nextLabel;
          } else {
            pill.textContent = formatPillLabel(pill, nextLabel);
          }
        });

        document.querySelectorAll(".palette-label-input").forEach((labelInput) => {
          if (normalizeKey(labelInput.dataset.colorKey).toLowerCase() === lowerKey) {
            labelInput.dataset.defaultLabel = nextLabel;
          }
        });

        document.querySelectorAll(".palette-color-input").forEach((colorInput) => {
          if (normalizeKey(colorInput.dataset.colorKey).toLowerCase() === lowerKey) {
            colorInput.dataset.defaultBg = nextBg;
            colorInput.dataset.defaultText = nextFg;
            colorInput.value = nextBg;
          }
        });
      });

      document.querySelectorAll("#admin-color-pills-list .admin-color-row").forEach((row) => {
        const name = row.dataset.origName || "";
        const lowerName = normalizeKey(name).toLowerCase();
        const match = data.colors.find((c) => normalizeKey(c.name).toLowerCase() === lowerName);
        if (!match) return;

        const nextBg = normalizeHex(match.bg_hex, row.dataset.initialBg || "#e5e7eb");
        const nextFg = match.text_hex || computeContrastTextHex(nextBg);
        const nextLabel = match.label || name;
        row.dataset.initialBg = nextBg;

        const preview = row.querySelector(".js-admin-pill-preview");
        const labelInput = row.querySelector(".js-color-label-input");
        const hexInput = row.querySelector(".js-color-hex-input");
        const hexText = row.querySelector(".js-color-hex-text");

        if (preview) {
          preview.textContent = nextLabel;
          preview.style.backgroundColor = nextBg;
          preview.style.color = nextFg;
        }
        if (labelInput) labelInput.value = nextLabel;
        if (hexInput) hexInput.value = nextBg;
        if (hexText) hexText.value = nextBg;
      });
    }

    if (Array.isArray(data.supplies)) {
      initialState.supplies = data.supplies;
      renderSupplyRows(data.supplies);
      renderVisibleSuppliesList(data.supplies, data.colors || initialState.colors);
    }

    if (Array.isArray(data.tutorials)) {
      initialState.tutorials = data.tutorials;
      renderTutorialRows(data.tutorials);
    }

    if (initialDataEl) {
      initialDataEl.textContent = JSON.stringify({
        colors: initialState.colors,
        supplies: initialState.supplies,
        tutorials: initialState.tutorials,
      });
    }

    const overridesFromResponse = mergeColorOverrides(
      data.colors,
      data.color_overrides || data.colorOverrides,
      fallbackOverrides
    );

    if (Object.keys(overridesFromResponse).length > 0) {
      document.dispatchEvent(
        new CustomEvent("pattern:admin-palette-updated", {
          detail: { colorOverrides: overridesFromResponse },
        })
      );
    } else if (typeof window.applySavedColorLabelsToDom === "function") {
      window.applySavedColorLabelsToDom();
    }
  }

  async function sendOverridePatch(bodyObj) {
    const resp = await fetch(`/api/admin/patterns/${patternId}/overrides`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      credentials: "include",
      body: JSON.stringify(bodyObj),
    });

    if (!resp.ok) {
      const errData = await resp.json().catch(() => ({}));
      throw new Error(errData.detail || `Failed to save overrides (${resp.status})`);
    }
    return resp.json();
  }

  function openModal() {
    renderColorPillInputs(initialState.colors);
    renderSupplyRows(initialState.supplies);
    renderTutorialRows(initialState.tutorials);
    if (typeof modal.showModal === "function") {
      modal.showModal();
    } else {
      modal.setAttribute("open", "");
    }
  }

  function closeModal() {
    if (typeof modal.close === "function") {
      modal.close();
    } else {
      modal.removeAttribute("open");
    }
  }

  openBtn.addEventListener("click", openModal);
  closeBtn?.addEventListener("click", closeModal);
  cancelBtn?.addEventListener("click", closeModal);

  addSupplyBtn?.addEventListener("click", () => {
    if (!suppliesList) return;
    const emptyMsg = suppliesList.querySelector("p");
    if (emptyMsg) emptyMsg.remove();
    suppliesList.insertAdjacentHTML("beforeend", buildSupplyRowHtml({ item_type: "yarn", unit: "skeins" }));
  });

  suppliesList?.addEventListener("click", (e) => {
    const removeBtn = e.target.closest(".js-remove-supply-btn");
    if (!removeBtn) return;
    removeBtn.closest(".admin-supply-row")?.remove();
  });

  addTutorialBtn?.addEventListener("click", () => {
    if (!tutorialsList) return;
    const emptyMsg = tutorialsList.querySelector("p");
    if (emptyMsg) emptyMsg.remove();
    tutorialsList.insertAdjacentHTML("beforeend", buildTutorialRowHtml({ title: "", url: "" }));
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!patternId) return;

    if (noteEditor && noteHidden) {
      noteHidden.value = noteEditor.innerHTML;
    }

    const formData = new FormData(form);
    const title = String(formData.get("title") || "").trim();
    const designer = String(formData.get("designer") || "").trim();
    const patternNote = String(formData.get("pattern_note") || "");
    const colorLabels = collectColorLabelsFromForm();
    const colorOverrides = collectColorOverridesFromForm();
    const supplies = collectSuppliesFromForm();
    const tutorials = collectTutorialsFromForm();

    if (!title) {
      setStatus("Title cannot be empty.", true);
      return;
    }

    if (saveBtn) {
      saveBtn.disabled = true;
      saveBtn.textContent = "Saving...";
    }
    setStatus("Saving admin overrides...");

    try {
      const updated = await sendOverridePatch({
        title,
        designer,
        pattern_note: patternNote,
        color_labels: colorLabels,
        color_overrides: colorOverrides,
        supplies,
        tutorials,
      });
      applyLiveDomUpdates(updated, colorOverrides);
      setStatus("Saved changes for all viewers.");
      closeModal();
    } catch (err) {
      setStatus(err.message || "Error saving changes.", true);
    } finally {
      if (saveBtn) {
        saveBtn.disabled = false;
        saveBtn.textContent = "Save Changes for Everyone";
      }
    }
  });

  clearOverridesBtn?.addEventListener("click", async () => {
    if (!patternId) return;
    if (!window.confirm("Reset all admin overrides back to the parsed pattern defaults?")) {
      return;
    }

    clearOverridesBtn.disabled = true;
    setStatus("Resetting overrides to parsed defaults...");

    try {
      const updated = await sendOverridePatch({
        clear_keys: ["title", "designer", "pattern_note", "color_labels", "color_overrides", "supplies", "tutorials"],
      });
      applyLiveDomUpdates(updated);
      setStatus("Overrides reset to parsed pattern.");
      closeModal();
    } catch (err) {
      setStatus(err.message || "Could not reset overrides.", true);
    } finally {
      clearOverridesBtn.disabled = false;
    }
  });
});
