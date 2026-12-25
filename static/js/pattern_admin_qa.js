document.addEventListener("DOMContentLoaded", () => {
  const card = document.getElementById("admin-qa-checklist");
  const reopenBar = document.getElementById("admin-qa-reopen-bar");
  const reopenLink =
    document.getElementById("admin-qa-reopen-link") ||
    document.getElementById("admin-qa-reopen-btn");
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
        items: Object.fromEntries(checkboxes.map((cb) => [cb.dataset.qaKey, cb.checked])),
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
    await saveQaPatch({ hidden: true, items: {} });
  });

  reopenLink?.addEventListener("click", async (e) => {
    if (reopenLink.tagName === "A") {
      e.preventDefault();
    }
    setChecklistHidden(false);
    await saveQaPatch({ hidden: false, items: {} });
  });

  syncUi({ autoHide: false });
});
