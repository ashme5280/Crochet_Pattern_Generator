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
  const initialDataEl = document.getElementById("admin-initial-data");

  if (!modal || !form || !openBtn) return;

  const patternId = form.dataset.patternId || document.body.dataset.patternId;

  let initialState = { colors: [], supplies: [] };
  if (initialDataEl && initialDataEl.textContent) {
    try {
      const parsed = JSON.parse(initialDataEl.textContent);
      initialState = {
        colors: Array.isArray(parsed.colors) ? parsed.colors : [],
        supplies: Array.isArray(parsed.supplies) ? parsed.supplies : [],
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
        const bg = c.bg_hex || "#e5e7eb";
        const fg = c.text_hex || "#111827";

        return `
          <div class="admin-color-row"
               data-orig-name="${escapeAttr(origName)}"
               style="display:grid;grid-template-columns:minmax(120px,1fr) 1.5fr;gap:0.5rem;align-items:center;">
            <div style="display:flex;align-items:center;gap:0.4rem;">
              <span class="color-pill"
                    style="cursor:default;transform:none;box-shadow:none;background-color:${escapeAttr(bg)};color:${escapeAttr(fg)};">
                ${escapeAttr(origName)}
              </span>
            </div>
            <input type="text"
                   class="js-color-label-input"
                   data-orig-name="${escapeAttr(origName)}"
                   value="${escapeAttr(currentLabel)}"
                   placeholder="Display label for ${escapeAttr(origName)}"
                   style="padding:0.35rem 0.5rem;font-size:0.88rem;" />
          </div>
        `;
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
      map[origName] = input.value.trim();
    });
    return map;
  }

  function applyLiveDomUpdates(data) {
    if (data.title) {
      const titleEl = document.querySelector("[data-pattern-title]");
      if (titleEl) titleEl.textContent = data.title;
    }

    if (Object.prototype.hasOwnProperty.call(data, "designer")) {
      const designerEl = document.querySelector("[data-pattern-designer]");
      if (designerEl) designerEl.textContent = data.designer || "Unknown";
    }

    if (Object.prototype.hasOwnProperty.call(data, "pattern_note")) {
      const noteEl = document.querySelector("[data-pattern-note]");
      if (noteEl && data.pattern_note) {
        noteEl.textContent = data.pattern_note;
      }
    }

    if (Array.isArray(data.colors)) {
      initialState.colors = data.colors;
      data.colors.forEach((c) => {
        if (!c.name) return;
        const nextLabel = c.label || c.name;
        document
          .querySelectorAll(`[data-color-pill="${CSS.escape(c.name)}"]`)
          .forEach((pill) => {
            pill.textContent = nextLabel;
          });
      });
    }

    if (Array.isArray(data.supplies)) {
      initialState.supplies = data.supplies;
    }

    if (initialDataEl) {
      initialDataEl.textContent = JSON.stringify({
        colors: initialState.colors,
        supplies: initialState.supplies,
      });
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
    const row = removeBtn.closest(".admin-supply-row");
    row?.remove();
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!patternId) return;

    const formData = new FormData(form);
    const title = String(formData.get("title") || "").trim();
    const designer = String(formData.get("designer") || "").trim();
    const patternNote = String(formData.get("pattern_note") || "");
    const colorLabels = collectColorLabelsFromForm();
    const supplies = collectSuppliesFromForm();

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
        supplies,
      });
      applyLiveDomUpdates(updated);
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
        clear_keys: ["title", "designer", "pattern_note", "color_labels", "supplies"],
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
