document.addEventListener("DOMContentLoaded", () => {
  const card = document.getElementById("admin-qa-checklist");
  const reopenBar = document.getElementById("admin-qa-reopen-bar");
  const reopenLink =
    document.getElementById("admin-qa-reopen-link") ||
    document.getElementById("admin-qa-reopen-btn");
  if (!card) return;

  const appEl = document.getElementById("pattern-app") || document.body;
  const patternId = card.dataset.patternId || appEl.dataset.patternId || "";
  const customerId = appEl.dataset.customerId || "";
  const storageKey = customerId
    ? `ashme_admin_qa:${customerId}:${patternId}`
    : `ashme_admin_qa:${patternId}`;

  const checkboxes = Array.from(card.querySelectorAll(".js-qa-item"));
  const progressEl = document.getElementById("admin-qa-progress");
  const hideBtn = document.getElementById("admin-qa-hide-btn");

  function readLocalState() {
    if (!patternId) return { hidden: null, items: {} };
    try {
      const raw = localStorage.getItem(storageKey);
      const parsed = raw ? JSON.parse(raw) : null;
      if (!parsed || typeof parsed !== "object") return { hidden: null, items: {} };
      return {
        hidden: typeof parsed.hidden === "boolean" ? parsed.hidden : null,
        items: parsed.items && typeof parsed.items === "object" ? parsed.items : {},
      };
    } catch (_) {
      return { hidden: null, items: {} };
    }
  }

  function writeLocalState(nextState) {
    if (!patternId) return;
    try {
      localStorage.setItem(storageKey, JSON.stringify(nextState));
    } catch (_) {}
  }

  function getCurrentItemsMap() {
    const map = {};
    checkboxes.forEach((cb) => {
      const key = cb.dataset.qaKey;
      if (key) map[key] = Boolean(cb.checked);
    });
    return map;
  }

  function hydrateCheckboxesFromStorage() {
    const saved = readLocalState();
    const serverItems = {};
    checkboxes.forEach((cb) => {
      const key = cb.dataset.qaKey;
      if (!key) return;
      serverItems[key] = Boolean(cb.checked);
      if (Object.prototype.hasOwnProperty.call(saved.items, key)) {
        cb.checked = Boolean(saved.items[key]);
      }
    });

    if (typeof saved.hidden === "boolean") {
      setChecklistHidden(saved.hidden);
    }

    return { hidden: saved.hidden, items: { ...serverItems, ...saved.items } };
  }

  async function saveQaPatch(qaChecklistPayload) {
    const current = readLocalState();
    const mergedItems = {
      ...getCurrentItemsMap(),
      ...(current.items || {}),
      ...(qaChecklistPayload.items || {}),
    };
    const nextHidden =
      typeof qaChecklistPayload.hidden === "boolean"
        ? qaChecklistPayload.hidden
        : Boolean(card.hidden);

    writeLocalState({ hidden: nextHidden, items: mergedItems });

    if (!patternId) return;

    const resp = await fetch(`/api/admin/patterns/${patternId}/overrides`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      credentials: "include",
      body: JSON.stringify({
        qa_checklist: {
          hidden: nextHidden,
          items: mergedItems,
        },
      }),
    });
    if (!resp.ok) {
      console.warn("Failed to save QA checklist:", resp.status);
    }
  }

  function setChecklistHidden(isHidden) {
    card.hidden = isHidden;
    card.dataset.hidden = String(isHidden);
    if (reopenBar) {
      reopenBar.hidden = !isHidden;
    } else if (reopenLink) {
      reopenLink.hidden = !isHidden;
    }
  }

  function syncUi({ autoHide = false } = {}) {
    const checkedCount = checkboxes.filter((cb) => cb.checked).length;
    const total = checkboxes.length;
    if (progressEl) progressEl.textContent = `${checkedCount} / ${total}`;
    if (reopenLink && reopenBar) {
      reopenLink.textContent = `Show Admin QA Checklist (${checkedCount} / ${total})`;
    }

    const allDone = total > 0 && checkedCount === total;
    if (allDone && autoHide) {
      setChecklistHidden(true);
      saveQaPatch({
        hidden: true,
        items: getCurrentItemsMap(),
      });
    } else if (reopenBar) {
      reopenBar.hidden = !card.hidden;
    } else if (reopenLink) {
      reopenLink.hidden = !card.hidden;
    }
  }

  checkboxes.forEach((cb) => {
    cb.addEventListener("change", async () => {
      const key = cb.dataset.qaKey;
      await saveQaPatch({ items: { [key]: cb.checked } });
      syncUi({ autoHide: true });
    });
  });

  hideBtn?.addEventListener("click", async () => {
    setChecklistHidden(true);
    await saveQaPatch({ hidden: true, items: getCurrentItemsMap() });
  });

  reopenLink?.addEventListener("click", async (e) => {
    if (reopenLink.tagName === "A") {
      e.preventDefault();
    }
    setChecklistHidden(false);
    await saveQaPatch({ hidden: false, items: getCurrentItemsMap() });
  });

  hydrateCheckboxesFromStorage();
  syncUi({ autoHide: false });
});
