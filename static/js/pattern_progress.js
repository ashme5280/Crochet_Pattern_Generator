(function () {
  const patternId = document.getElementById('pattern-app')?.dataset.patternId || '';
  const paletteStorageKey = `pattern_palette:${patternId}`;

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
      badge.classList.toggle('in-progress', !isDone && effectiveSts > 0 && effectiveSts < totalSts);
      if (resetBtn) {
        resetBtn.style.display = (effectiveSts > 0 || isDone) ? 'inline-block' : 'none';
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
      const rowTotalSts = badge ? parseInt(badge.dataset.total || '0', 10) : parseInt(rowEl.dataset.totalSts || '0', 10);
      const isDone = rowEl.classList.contains('done');
      const currentSts = isDone
        ? rowTotalSts
        : parseInt(rowEl.querySelector('.sts-count')?.textContent || '0', 10);

      totalRows += 1;
      if (isDone) doneRows += 1;
      totalSts += rowTotalSts;
      doneSts += Math.min(currentSts, rowTotalSts);
    });

    const pct = totalSts > 0
      ? Math.round((doneSts / totalSts) * 1000) / 10
      : (totalRows > 0 ? Math.round((doneRows / totalRows) * 1000) / 10 : 0);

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
      resetAllBtn.style.display = (doneSts > 0 || doneRows > 0) ? 'inline-block' : 'none';
    }
  }

  window.setRowStitchProgress = function (pillEl, event) {
    event.stopPropagation();
    const rowEl = pillEl.closest('.row-item');
    const key = rowEl.dataset.rowKey;
    const pills = Array.from(rowEl.querySelectorAll('.token-flow .color-pill'));
    const clickedIdx = pills.indexOf(pillEl);
    const clickedEndSts = parseInt(pillEl.dataset.endSts || '0', 10);
    const currentSts = parseInt(localStorage.getItem(key + ':sts') || '0', 10);

    let nextSts = clickedEndSts;
    if (clickedEndSts === currentSts) {
      nextSts = clickedIdx > 0 ? parseInt(pills[clickedIdx - 1].dataset.endSts || '0', 10) : 0;
    }

    const badge = rowEl.querySelector('.sts-progress');
    const totalSts = badge ? parseInt(badge.dataset.total, 10) : 0;
    const isDone = totalSts > 0 && nextSts >= totalSts;

    localStorage.setItem(key + ':sts', String(nextSts));
    localStorage.setItem(key, isDone ? '1' : '0');
    applyRowVisualState(rowEl, nextSts, isDone);
    if (window.filterSectionRows) window.filterSectionRows(rowEl.closest('.section-card'));
    updateOverallProgress();
  };

  window.resetRowStitchProgress = function (rowEl, event) {
    if (event) event.stopPropagation();
    const key = rowEl.dataset.rowKey;
    localStorage.setItem(key + ':sts', '0');
    localStorage.setItem(key, '0');
    applyRowVisualState(rowEl, 0, false);
    if (window.filterSectionRows) window.filterSectionRows(rowEl.closest('.section-card'));
    updateOverallProgress();
  };

  window.toggleRow = function (rowEl) {
    const key = rowEl.dataset.rowKey;
    const isDone = !rowEl.classList.contains('done');
    const badge = rowEl.querySelector('.sts-progress');
    const totalSts = badge ? parseInt(badge.dataset.total, 10) : 0;
    const nextSts = isDone ? totalSts : 0;

    localStorage.setItem(key, isDone ? '1' : '0');
    localStorage.setItem(key + ':sts', String(nextSts));
    applyRowVisualState(rowEl, nextSts, isDone);
    if (window.filterSectionRows) window.filterSectionRows(rowEl.closest('.section-card'));
    updateOverallProgress();
  };

  window.resetAllProgress = function () {
    if (!confirm('Reset all row and stitch progress for this pattern?')) return;

    document.querySelectorAll('.row-item').forEach(rowEl => {
      const key = rowEl.dataset.rowKey;
      localStorage.removeItem(key);
      localStorage.removeItem(key + ':sts');
      applyRowVisualState(rowEl, 0, false);
    });

    document.querySelectorAll('.section-card').forEach(sectionEl => {
      if (window.filterSectionRows) window.filterSectionRows(sectionEl);
    });

    updateOverallProgress();
  };

  window.exportPatternProgress = function () {
    const prefix = patternId + ':';
    const rows = {};

    for (let i = 0; i < localStorage.length; i++) {
      const fullKey = localStorage.key(i);
      if (fullKey && fullKey.startsWith(prefix)) {
        rows[fullKey.slice(prefix.length)] = localStorage.getItem(fullKey);
      }
    }

    const paletteRaw = localStorage.getItem(paletteStorageKey);
    const payload = {
      app: 'crochet-pattern-customizer',
      version: 1,
      pattern_id: patternId,
      exported_at: new Date().toISOString(),
      rows: rows,
      palette: paletteRaw ? JSON.parse(paletteRaw) : {}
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

        const prefix = patternId + ':';
        const keysToRemove = [];
        for (let i = 0; i < localStorage.length; i++) {
          const k = localStorage.key(i);
          if (k && k.startsWith(prefix)) keysToRemove.push(k);
        }
        keysToRemove.forEach(k => localStorage.removeItem(k));

        Object.entries(data.rows).forEach(([subKey, val]) => {
          if (typeof val === 'string') {
            localStorage.setItem(prefix + subKey, val);
          }
        });

        if (data.palette && typeof data.palette === 'object') {
          localStorage.setItem(paletteStorageKey, JSON.stringify(data.palette));
          if (window.resetCustomPalette) window.resetCustomPalette();
          Object.entries(data.palette).forEach(([colorKey, shades]) => {
            if (shades && shades.bg && window.applyColorToPills) {
              window.applyColorToPills(colorKey, shades.bg, shades.text);
            }
          });
        }

        document.querySelectorAll('.row-item').forEach(rowEl => {
          const key = rowEl.dataset.rowKey;
          const isDone = localStorage.getItem(key) === '1';
          const savedSts = parseInt(localStorage.getItem(key + ':sts') || '0', 10);
          applyRowVisualState(rowEl, savedSts, isDone);
        });

        document.querySelectorAll('.section-card').forEach(sectionEl => {
          if (window.filterSectionRows) window.filterSectionRows(sectionEl);
        });

        updateOverallProgress();
        alert('Progress imported successfully.');
      } catch (err) {
        alert('Could not read JSON file: ' + (err && err.message ? err.message : 'invalid format'));
      } finally {
        event.target.value = '';
      }
    };
    reader.readAsText(file);
  };

  document.querySelectorAll('.row-item').forEach(rowEl => {
    const key = rowEl.dataset.rowKey;
    const isDone = localStorage.getItem(key) === '1';
    const savedSts = parseInt(localStorage.getItem(key + ':sts') || '0', 10);
    applyRowVisualState(rowEl, savedSts, isDone);
  });
  updateOverallProgress();
})();
