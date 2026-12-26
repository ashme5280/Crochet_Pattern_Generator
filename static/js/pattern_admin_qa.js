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
  const statusEl = document.getElementById("admin-qa-status");
  const saveBtn = document.getElementById("admin-qa-save-btn");
  const hideBtn = document.getElementById("admin-qa-hide-btn");

  let dirty = false;
  let inFlight = 0;
  let saveQueue = Promise.resolve();

  function setStatus(text, tone) {
    if (!statusEl) return;
    statusEl.textContent = text;
    statusEl.classList.remove("is-dirty", "is-error");
    if (tone) statusEl.classList.add(tone);
  }

  function readLocalState() {
    if (!patternId) return { hidden: null, items: {}, dirty: false };
    try {
      const raw = localStorage.getItem(storageKey);
      const parsed = raw ? JSON.parse(raw) : null;
      if (!parsed || typeof parsed !== "object") {
        return { hidden: null, items: {}, dirty: false };
      }
      return {
        hidden: typeof parsed.hidden === "boolean" ? parsed.hidden : null,
        items: parsed.items && typeof parsed.items === "object" ? parsed.items : {},
        dirty: Boolean(parsed.dirty),
      };
    } catch (_) {
      return { hidden: null, items: {}, dirty: false };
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

  function setChecklistHidden(isHidden) {
    card.hidden = isHidden;
    card.dataset.hidden = String(isHidden);
    if (reopenBar) {
      reopenBar.hidden = !isHidden;
    } else if (reopenLink) {
      reopenLink.hidden = !isHidden;
    }
  }

  function syncUi() {
    const checkedCount = checkboxes.filter((cb) => cb.checked).length;
    const total = checkboxes.length;
    const isComplete = total > 0 && checkedCount === total;

    if (progressEl) {
      progressEl.textContent = `${checkedCount} / ${total}`;
      progressEl.classList.toggle("is-complete", isComplete);
    }
    if (reopenLink) {
      reopenLink.textContent = `Show Admin QA Checklist (${checkedCount} / ${total})`;
    }
    card.classList.toggle("is-complete", isComplete);
    reopenBar?.classList.toggle("is-complete", isComplete);

    if (reopenBar) {
      reopenBar.hidden = !card.hidden;
    } else if (reopenLink) {
      reopenLink.hidden = !card.hidden;
    }
  }

  function enqueueQaSave(qaChecklistPayload, { autoHideOnComplete = false } = {}) {
    if (!patternId) return Promise.resolve(false);

    const currentItems = getCurrentItemsMap();
    const mergedItems = {
      ...currentItems,
      ...(qaChecklistPayload.items || {}),
    };
    const nextHidden =
      typeof qaChecklistPayload.hidden === "boolean"
        ? qaChecklistPayload.hidden
        : Boolean(card.hidden);

    dirty = true;
    setStatus("Saving…", "is-dirty");
    if (saveBtn) saveBtn.disabled = true;
    writeLocalState({ hidden: nextHidden, items: mergedItems, dirty: true });

    saveQueue = saveQueue.then(async () => {
      inFlight += 1;
      try {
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
          const text = await resp.text().catch(() => "");
          throw new Error(`Failed to save QA checklist (${resp.status}): ${text}`);
        }

        const total = checkboxes.length;
        const checkedCount = Object.values(mergedItems).filter(Boolean).length;
        let finalHidden = nextHidden;

        if (autoHideOnComplete && total > 0 && checkedCount === total && !nextHidden) {
          finalHidden = true;
          setChecklistHidden(true);
          syncUi();
          const hideResp = await fetch(`/api/admin/patterns/${patternId}/overrides`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            credentials: "include",
            body: JSON.stringify({
              qa_checklist: {
                hidden: true,
                items: mergedItems,
              },
            }),
          });
          if (!hideResp.ok) {
            const text = await hideResp.text().catch(() => "");
            throw new Error(`Failed to save QA auto-hide (${hideResp.status}): ${text}`);
          }
        }

        dirty = false;
        writeLocalState({ hidden: finalHidden, items: mergedItems, dirty: false });
        setStatus("Saved", null);
        return true;
      } catch (err) {
        console.warn(err);
        setStatus("Save failed — retry", "is-error");
        return false;
      } finally {
        inFlight -= 1;
        if (saveBtn && inFlight === 0) saveBtn.disabled = false;
      }
    });

    return saveQueue;
  }

  // Server-rendered checkboxes are the source of truth unless a prior save failed (dirty).
  const saved = readLocalState();
  if (saved.dirty) {
    checkboxes.forEach((cb) => {
      const key = cb.dataset.qaKey;
      if (key && Object.prototype.hasOwnProperty.call(saved.items, key)) {
        cb.checked = Boolean(saved.items[key]);
      }
    });
    if (typeof saved.hidden === "boolean") {
      setChecklistHidden(saved.hidden);
    }
    dirty = true;
    setStatus("Unsaved local changes", "is-dirty");
  } else {
    writeLocalState({
      hidden: Boolean(card.hidden),
      items: getCurrentItemsMap(),
      dirty: false,
    });
    setStatus("Saved", null);
  }

  checkboxes.forEach((cb) => {
    cb.addEventListener("change", async () => {
      const key = cb.dataset.qaKey;
      const nextVal = Boolean(cb.checked);
      syncUi();
      const ok = await enqueueQaSave(
        { items: key ? { [key]: nextVal } : getCurrentItemsMap() },
        { autoHideOnComplete: true }
      );
      if (!ok && key) {
        cb.checked = !nextVal;
        syncUi();
      }
    });
  });

  saveBtn?.addEventListener("click", () => {
    enqueueQaSave({
      hidden: Boolean(card.hidden),
      items: getCurrentItemsMap(),
    });
  });

  hideBtn?.addEventListener("click", () => {
    setChecklistHidden(true);
    syncUi();
    enqueueQaSave({
      hidden: true,
      items: getCurrentItemsMap(),
    });
  });

  reopenLink?.addEventListener("click", (e) => {
    if (reopenLink.tagName === "A") {
      e.preventDefault();
    }
    setChecklistHidden(false);
    syncUi();
    enqueueQaSave({
      hidden: false,
      items: getCurrentItemsMap(),
    });
  });

  window.addEventListener("beforeunload", (e) => {
    if (dirty || inFlight > 0) {
      e.preventDefault();
      e.returnValue = "";
    }
  });

  syncUi();
});
