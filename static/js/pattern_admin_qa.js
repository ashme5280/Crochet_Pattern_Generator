document.addEventListener("DOMContentLoaded", () => {
  const card = document.getElementById("admin-qa-checklist");
  const reopenBtn = document.getElementById("admin-qa-reopen-btn");
  if (!card) return;

  const patternId = card.dataset.patternId;
  const checkboxes = Array.from(card.querySelectorAll(".js-qa-item"));
  const progressEl = document.getElementById("admin-qa-progress");
  const hideBtn = document.getElementById("admin-qa-hide-btn");

  async function saveQaPatch(qaChecklistPayload) {
    const resp = await fetch(`/api/admin/patterns/${patternId}/overrides`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      credentials: "include",
      body: JSON.stringify({ qa_checklist: qaChecklistPayload }),
    });
    if (!resp.ok) {
      console.warn("Failed to save QA checklist:", resp.status);
    }
  }

  function syncUi({ autoHide = false } = {}) {
    const checkedCount = checkboxes.filter((cb) => cb.checked).length;
    const total = checkboxes.length;
    if (progressEl) progressEl.textContent = `${checkedCount} / ${total}`;

    const allDone = total > 0 && checkedCount === total;
    if (allDone && autoHide) {
      card.hidden = true;
      if (reopenBtn) reopenBtn.hidden = false;
      saveQaPatch({
        hidden: true,
        items: Object.fromEntries(checkboxes.map((cb) => [cb.dataset.qaKey, cb.checked])),
      });
    } else if (reopenBtn) {
      reopenBtn.hidden = !card.hidden;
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
    card.hidden = true;
    if (reopenBtn) reopenBtn.hidden = false;
    await saveQaPatch({ hidden: true, items: {} });
  });

  reopenBtn?.addEventListener("click", async () => {
    card.hidden = false;
    reopenBtn.hidden = true;
    await saveQaPatch({ hidden: false, items: {} });
  });

  syncUi({ autoHide: false });
});
