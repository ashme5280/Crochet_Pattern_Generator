(function () {
  const appEl = document.getElementById('pattern-app') || document.body;
  const patternId = appEl.dataset.patternId || '';
  const customerId = appEl.dataset.customerId || '';
  const progressUrl =
    appEl.dataset.progressUrl || (patternId ? `/api/patterns/${patternId}/progress` : '');

  // Customer-scoped localStorage keys (matches index.html progress badge reader)
  const scopedPrefix = customerId ? `${customerId}:${patternId}:` : `${patternId}:`;
  const legacyPrefix = `${patternId}:`;
  const paletteStorageKey = customerId
    ? `pattern_palette:${customerId}:${patternId}`
    : `pattern_palette:${patternId}`;

  let syncTimer = null;
  let isHydrating = false;

  function safeGetItem(key) {
    try {
      return localStorage.getItem(key);
    } catch (_) {
      return null;
    }
  }

  function safeSetItem(key, value) {
    try {
      localStorage.setItem(key, value);
      return true;
    } catch (_) {
      return false;
    }
  }

  function safeRemoveItem(key) {
    try {
      localStorage.removeItem(key);
    } catch (_) {}
  }

  function readSavedPaletteMap() {
    try {
      const raw = safeGetItem(paletteStorageKey);
      const parsed = raw ? JSON.parse(raw) : {};
      return parsed && typeof parsed === 'object' ? parsed : {};
    } catch (_) {
      return {};
    }
  }

  function setSyncStatus(text, isError = false) {
    const el = document.getElementById('progress-sync-status');
    if (!el) return;
    el.textContent = text;
    el.style.color = isError ? '#dc2626' : '#6b7280';
  }

  // Normalize row keys so both `${patternId}:${sec}:${row}` and `${sec}:${row}` map cleanly
  function normalizeSubKey(rawKey) {
    if (!rawKey) return '';
    if (customerId && rawKey.startsWith(scopedPrefix)) {
      return rawKey.slice(scopedPrefix.length);
    }
    if (rawKey.startsWith(legacyPrefix)) {
      return rawKey.slice(legacyPrefix.length);
    }
    return rawKey;
  }

  function storageKeyForRow(rawKey) {
    return `${scopedPrefix}${normalizeSubKey(rawKey)}`;
  }

  function buildServerPayload(options = {}) {
    const { preserveExistingPaletteWhenEmpty = false } = options;
    const completed_rows = {};
    const row_stitches_done = {};

    document.querySelectorAll('.row-item').forEach(rowEl => {
      const subKey = normalizeSubKey(rowEl.dataset.rowKey);
      if (!subKey) return;
      const storeKey = `${scopedPrefix}${subKey}`;
      if (safeGetItem(storeKey) === '1') {
        completed_rows[subKey] = true;
      }
      const sts = parseInt(safeGetItem(`${storeKey}:sts`) || '0', 10);
      if (sts > 0) {
        row_stitches_done[subKey] = sts;
      }
    });

    const localPalette = readSavedPaletteMap();
    const payload = {
      completed_rows,
      row_stitches_done,
      ui_state: {},
    };

    if (!preserveExistingPaletteWhenEmpty || Object.keys(localPalette).length > 0) {
      payload.custom_palette = localPalette;
    }

    return payload;
  }

  function scheduleServerSave(immediate = false) {
    if (isHydrating || !progressUrl || !customerId) return;
    setSyncStatus('Saving...');
    clearTimeout(syncTimer);
    syncTimer = setTimeout(async () => {
      try {
        const resp = await fetch(progressUrl, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          credentials: 'same-origin',
          body: JSON.stringify(buildServerPayload()),
        });
        if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
        setSyncStatus('Saved to account');
      } catch (err) {
        console.error('Progress sync failed:', err);
        setSyncStatus('Offline (saved locally)', true);
      }
    }, immediate ? 0 : 600);
  }

  function applyRowVisualState(rowEl, completedSts, isDone) {
    const cb = rowEl.querySelector('input[type="checkbox"]');
    const pills = Array.from(rowEl.querySelectorAll('.token-flow .color-pill'));
    const badge = rowEl.querySelector('.sts-progress');
    const countEl = rowEl.querySelector('.sts-count');
    const resetBtn = rowEl.querySelector('.sts-reset-btn');
    const totalSts = badge ? parseInt(badge.dataset.total, 10) : 0;

    const effectiveSts = isDone ? totalSts : completedSts;

    rowEl.classList.toggle('done', isDone);
    if (cb) cb.checked = isDone;

    let nextFound = false;
    pills.forEach(pill => {
      const endSts = parseInt(pill.dataset.endSts || '0', 10);
      const pillDone = isDone || (effectiveSts > 0 && endSts <= effectiveSts);
      pill.classList.toggle('pill-done', pillDone);
      pill.classList.remove('pill-current');
      if (!isDone && effectiveSts > 0 && !pillDone && !nextFound) {
        pill.classList.add('pill-current');
        nextFound = true;
      }
    });

    if (badge && countEl) {
      countEl.textContent = String(effectiveSts);
      badge.classList.toggle('complete', isDone || (totalSts > 0 && effectiveSts >= totalSts));
      badge.classList.toggle(
        'in-progress',
        !isDone && effectiveSts > 0 && effectiveSts < totalSts
      );
      if (resetBtn) {
        resetBtn.style.display = effectiveSts > 0 || isDone ? 'inline-block' : 'none';
      }
    }
  }

  function updateOverallProgress() {
    const rows = Array.from(document.querySelectorAll('.row-item'));
    let totalRows = 0;
    let doneRows = 0;
    let totalSts = 0;
    let doneSts = 0;

    rows.forEach(rowEl => {
      const badge = rowEl.querySelector('.sts-progress');
      const rowTotalSts = badge
        ? parseInt(badge.dataset.total || '0', 10)
        : parseInt(rowEl.dataset.totalSts || '0', 10);
      const isDone = rowEl.classList.contains('done');
      const currentSts = isDone
        ? rowTotalSts
        : parseInt(rowEl.querySelector('.sts-count')?.textContent || '0', 10);

      totalRows += 1;
      if (isDone) doneRows += 1;
      totalSts += rowTotalSts;
      doneSts += Math.min(currentSts, rowTotalSts);
    });

    const pct =
      totalSts > 0
        ? Math.round((doneSts / totalSts) * 1000) / 10
        : totalRows > 0
          ? Math.round((doneRows / totalRows) * 1000) / 10
          : 0;

    const pctEl = document.getElementById('overall-pct');
    const rowsDoneEl = document.getElementById('overall-rows-done');
    const rowsTotalEl = document.getElementById('overall-rows-total');
    const stsDoneEl = document.getElementById('overall-sts-done');
    const stsTotalEl = document.getElementById('overall-sts-total');
    const fillEl = document.getElementById('overall-progress-fill');
    const resetAllBtn = document.getElementById('reset-all-progress-btn');

    if (pctEl) pctEl.textContent = `${pct}%`;
    if (rowsDoneEl) rowsDoneEl.textContent = doneRows.toLocaleString();
    if (rowsTotalEl) rowsTotalEl.textContent = totalRows.toLocaleString();
    if (stsDoneEl) stsDoneEl.textContent = doneSts.toLocaleString();
    if (stsTotalEl) stsTotalEl.textContent = totalSts.toLocaleString();
    if (fillEl) fillEl.style.width = `${Math.min(100, pct)}%`;
    if (resetAllBtn) {
      resetAllBtn.style.display = doneSts > 0 || doneRows > 0 ? 'inline-block' : 'none';
    }
  }

  function restoreAllRowsFromLocalStorage() {
    document.querySelectorAll('.row-item').forEach(rowEl => {
      const storeKey = storageKeyForRow(rowEl.dataset.rowKey);
      const isDone = safeGetItem(storeKey) === '1';
      const savedSts = parseInt(safeGetItem(`${storeKey}:sts`) || '0', 10);
      applyRowVisualState(rowEl, savedSts, isDone);
    });

    document.querySelectorAll('.section-card').forEach(sectionEl => {
      if (window.filterSectionRows) window.filterSectionRows(sectionEl);
    });

    updateOverallProgress();
  }

  function applyPaletteMapToDOM(paletteMap) {
    if (!paletteMap || typeof paletteMap !== 'object') return;
    safeSetItem(paletteStorageKey, JSON.stringify(paletteMap));
    window.dispatchEvent(
      new CustomEvent('pattern:hydrated', { detail: { custom_palette: paletteMap } })
    );
  }

  async function hydrateFromServer() {
    if (!progressUrl || !customerId) return;
    setSyncStatus('Syncing...');
    try {
      const resp = await fetch(progressUrl, { credentials: 'same-origin' });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const serverData = await resp.json();

      const completed =
        serverData.completed_rows && typeof serverData.completed_rows === 'object'
          ? serverData.completed_rows
          : {};
      const stitches =
        serverData.row_stitches_done && typeof serverData.row_stitches_done === 'object'
          ? serverData.row_stitches_done
          : {};
      const palette =
        serverData.custom_palette && typeof serverData.custom_palette === 'object'
          ? serverData.custom_palette
          : {};

      const hasServerData =
        Object.keys(completed).length > 0 ||
        Object.keys(stitches).length > 0 ||
        Object.keys(palette).length > 0;

      if (hasServerData) {
        isHydrating = true;
        try {
          // Clear stale customer-scoped row keys for this pattern before applying authoritative DB state
          const keysToRemove = [];
          try {
            for (let i = 0; i < localStorage.length; i++) {
              const k = localStorage.key(i);
              if (k && k.startsWith(scopedPrefix)) keysToRemove.push(k);
            }
          } catch (_) {}
          keysToRemove.forEach(k => safeRemoveItem(k));

          Object.entries(completed).forEach(([rawSubKey, done]) => {
            if (done) {
              safeSetItem(`${scopedPrefix}${normalizeSubKey(rawSubKey)}`, '1');
            }
          });
          Object.entries(stitches).forEach(([rawSubKey, sts]) => {
            if (Number(sts) > 0) {
              safeSetItem(`${scopedPrefix}${normalizeSubKey(rawSubKey)}:sts`, String(sts));
            }
          });

          if (Object.keys(palette).length > 0) {
            safeSetItem(paletteStorageKey, JSON.stringify(palette));
            applyPaletteMapToDOM(palette);
          }

          restoreAllRowsFromLocalStorage();
        } finally {
          isHydrating = false;
        }
      } else {
        // First visit on this account: if localStorage already has progress, upload it once
        const localPayload = buildServerPayload({ preserveExistingPaletteWhenEmpty: true });
        const hasLocalData =
          Object.keys(localPayload.completed_rows).length > 0 ||
          Object.keys(localPayload.row_stitches_done).length > 0 ||
          (localPayload.custom_palette && Object.keys(localPayload.custom_palette).length > 0);
        if (hasLocalData) {
          scheduleServerSave(true);
        }
      }

      setSyncStatus('Synced');
    } catch (err) {
      console.warn('Server sync unavailable, using local storage:', err);
      setSyncStatus('Offline (local cache)', true);
    }
  }

  window.setRowStitchProgress = function (pillEl, event) {
    event.stopPropagation();
    const rowEl = pillEl.closest('.row-item');
    const storeKey = storageKeyForRow(rowEl.dataset.rowKey);
    const pills = Array.from(rowEl.querySelectorAll('.token-flow .color-pill'));
    const clickedIdx = pills.indexOf(pillEl);
    const clickedEndSts = parseInt(pillEl.dataset.endSts || '0', 10);
    const currentSts = parseInt(safeGetItem(`${storeKey}:sts`) || '0', 10);

    let nextSts = clickedEndSts;
    if (clickedEndSts === currentSts) {
      nextSts =
        clickedIdx > 0 ? parseInt(pills[clickedIdx - 1].dataset.endSts || '0', 10) : 0;
    }

    const badge = rowEl.querySelector('.sts-progress');
    const totalSts = badge ? parseInt(badge.dataset.total, 10) : 0;
    const isDone = totalSts > 0 && nextSts >= totalSts;

    safeSetItem(`${storeKey}:sts`, String(nextSts));
    safeSetItem(storeKey, isDone ? '1' : '0');
    applyRowVisualState(rowEl, nextSts, isDone);
    if (window.filterSectionRows) window.filterSectionRows(rowEl.closest('.section-card'));
    updateOverallProgress();
    scheduleServerSave();
  };

  window.resetRowStitchProgress = function (rowEl, event) {
    if (event) event.stopPropagation();
    const storeKey = storageKeyForRow(rowEl.dataset.rowKey);
    safeSetItem(`${storeKey}:sts`, '0');
    safeSetItem(storeKey, '0');
    applyRowVisualState(rowEl, 0, false);
    if (window.filterSectionRows) window.filterSectionRows(rowEl.closest('.section-card'));
    updateOverallProgress();
    scheduleServerSave();
  };

  window.toggleRow = function (rowEl) {
    const storeKey = storageKeyForRow(rowEl.dataset.rowKey);
    const isDone = !rowEl.classList.contains('done');
    const badge = rowEl.querySelector('.sts-progress');
    const totalSts = badge ? parseInt(badge.dataset.total, 10) : 0;
    const nextSts = isDone ? totalSts : 0;

    safeSetItem(storeKey, isDone ? '1' : '0');
    safeSetItem(`${storeKey}:sts`, String(nextSts));
    applyRowVisualState(rowEl, nextSts, isDone);
    if (window.filterSectionRows) window.filterSectionRows(rowEl.closest('.section-card'));
    updateOverallProgress();
    scheduleServerSave();
  };

  window.resetAllProgress = function () {
    if (!confirm('Reset all row and stitch progress for this pattern?')) return;

    document.querySelectorAll('.row-item').forEach(rowEl => {
      const storeKey = storageKeyForRow(rowEl.dataset.rowKey);
      safeRemoveItem(storeKey);
      safeRemoveItem(`${storeKey}:sts`);
      applyRowVisualState(rowEl, 0, false);
    });

    document.querySelectorAll('.section-card').forEach(sectionEl => {
      if (window.filterSectionRows) window.filterSectionRows(sectionEl);
    });

    updateOverallProgress();
    scheduleServerSave();
  };

  window.exportPatternProgress = function () {
    const rows = {};

    try {
      for (let i = 0; i < localStorage.length; i++) {
        const fullKey = localStorage.key(i);
        if (fullKey && fullKey.startsWith(scopedPrefix)) {
          rows[fullKey.slice(scopedPrefix.length)] = safeGetItem(fullKey);
        }
      }
    } catch (_) {}

    const payload = {
      app: 'crochet-pattern-customizer',
      version: 1,
      pattern_id: patternId,
      exported_at: new Date().toISOString(),
      rows: rows,
      palette: readSavedPaletteMap(),
    };

    const blob = new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    const slug = patternId.replace(/[^a-z0-9-_]+/gi, '_');
    a.href = url;
    a.download = `${slug}-progress.json`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  window.importPatternProgress = function (event) {
    const file = event.target?.files?.[0];
    if (!file) return;

    const reader = new FileReader();
    reader.onload = function () {
      try {
        const data = JSON.parse(String(reader.result || '{}'));
        if (!data || typeof data !== 'object' || !data.rows || typeof data.rows !== 'object') {
          alert('Invalid progress backup file.');
          return;
        }

        if (data.pattern_id && data.pattern_id !== patternId) {
          const proceed = confirm(
            `This backup was exported for pattern "${data.pattern_id}", not "${patternId}". Import row states anyway?`
          );
          if (!proceed) return;
        }

        const keysToRemove = [];
        try {
          for (let i = 0; i < localStorage.length; i++) {
            const k = localStorage.key(i);
            if (k && k.startsWith(scopedPrefix)) keysToRemove.push(k);
          }
        } catch (_) {}
        keysToRemove.forEach(k => safeRemoveItem(k));

        Object.entries(data.rows).forEach(([subKey, val]) => {
          if (typeof val === 'string') {
            safeSetItem(`${scopedPrefix}${normalizeSubKey(subKey)}`, val);
          }
        });

        if (data.palette && typeof data.palette === 'object') {
          safeSetItem(paletteStorageKey, JSON.stringify(data.palette));
          applyPaletteMapToDOM(data.palette);
        }

        restoreAllRowsFromLocalStorage();
        scheduleServerSave();
        alert('Progress imported successfully.');
      } catch (err) {
        alert('Could not read JSON file: ' + (err && err.message ? err.message : 'invalid format'));
      } finally {
        event.target.value = '';
      }
    };
    reader.readAsText(file);
  };

  function flushPendingSaveKeepalive() {
    if (!progressUrl || !customerId) return;
    if (syncTimer) {
      clearTimeout(syncTimer);
      syncTimer = null;
    }
    fetch(progressUrl, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      keepalive: true,
      body: JSON.stringify(buildServerPayload({ preserveExistingPaletteWhenEmpty: true })),
    });
  }

  window.addEventListener('beforeunload', flushPendingSaveKeepalive);

  const optionsForm = appEl.querySelector('form') || document.querySelector('form');
  if (optionsForm) {
    optionsForm.addEventListener('submit', flushPendingSaveKeepalive);
  }

  // Expose shared sync helper for pattern_palette.js
  window.PatternSync = {
    patternId,
    customerId,
    scopedPrefix,
    paletteStorageKey,
    scheduleSave: scheduleServerSave,
    hydrateFromServer,
    applyPaletteMapToDOM,
  };

  // Initial local render + server hydration
  restoreAllRowsFromLocalStorage();
  hydrateFromServer();
})();
