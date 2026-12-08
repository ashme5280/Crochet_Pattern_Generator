(function () {
  function normalizeColorQuery(rawValue) {
    if (!rawValue) return '';
    const trimmed = rawValue.trim().toLowerCase();
    if (window.PatternPalette && typeof window.PatternPalette.normalizeKey === 'function') {
      const normalized = window.PatternPalette.normalizeKey(rawValue);
      if (normalized) return normalized.toLowerCase();
    }
    if (trimmed === 'black' || trimmed.startsWith('black,')) return 'black';
    return trimmed;
  }

  function rowMatchesQuery(rowEl, rawQuery) {
    if (!rawQuery) return true;
    const lowerQuery = rawQuery.toLowerCase();
    const normalizedQuery = normalizeColorQuery(rawQuery);

    // Check normalized data-color-key on any color pill inside the row
    const pills = Array.from(rowEl.querySelectorAll('.color-pill[data-color-key]'));
    const pillColorMatches = pills.some(pill => {
      const rawKey = pill.dataset.colorKey || '';
      const normKey = normalizeColorQuery(rawKey);
      return (
        normKey === normalizedQuery ||
        rawKey.toLowerCase().includes(lowerQuery)
      );
    });

    if (pillColorMatches) return true;
    return rowEl.textContent.toLowerCase().includes(lowerQuery);
  }

  function notifyFilterChanged(sectionEl) {
      const firstInput =
        sectionEl?.querySelector('.filter-text-input') ||
        document.querySelector('.filter-text-input');
      const activeQuery = (firstInput?.value || '').trim();
      document.dispatchEvent(
        new CustomEvent('pattern:filter-changed', {
          detail: { query: activeQuery, sectionEl },
        })
      );
    }

  window.filterSectionRows = function (sectionEl) {
    if (!sectionEl) return;
    const query = (sectionEl.querySelector('.filter-text-input')?.value || '').trim();
    const hideDone = sectionEl.querySelector('.hide-done-input')?.checked || false;
    const rows = Array.from(sectionEl.querySelectorAll('.row-item'));
    let visibleCount = 0;

    rows.forEach(rowEl => {
      const isDone = rowEl.classList.contains('done');
      const textMatches = rowMatchesQuery(rowEl, query);
      const visible = textMatches && (!hideDone || !isDone);
      rowEl.style.display = visible ? 'flex' : 'none';
      if (visible) visibleCount += 1;
    });

    const countEl = sectionEl.querySelector('.filter-count');
    if (countEl) {
      countEl.textContent = `Showing ${visibleCount} of ${rows.length} rows`;
    }
    const emptyEl = sectionEl.querySelector('.empty-filter-msg');
    if (emptyEl) {
      emptyEl.style.display = visibleCount === 0 ? 'block' : 'none';
    }

    notifyFilterChanged(sectionEl);
  };

  window.jumpToRow = function (sectionEl) {
    const input = sectionEl.querySelector('.jump-row-input');
    const targetNum = parseInt(input?.value || '', 10);
    if (!targetNum) return;

    const targetRow = sectionEl.querySelector(`.row-item[data-row-num="${targetNum}"]`);
    if (!targetRow) {
      input.setCustomValidity(`Row ${targetNum} not found in this section`);
      input.reportValidity();
      setTimeout(() => input.setCustomValidity(''), 1500);
      return;
    }

    if (targetRow.style.display === 'none') {
      window.clearSectionFilters(sectionEl);
    }

    targetRow.scrollIntoView({ behavior: 'smooth', block: 'center' });
    targetRow.classList.remove('jump-highlight');
    void targetRow.offsetWidth;
    targetRow.classList.add('jump-highlight');
  };

  window.clearSectionFilters = function (sectionEl) {
    const textInput = sectionEl.querySelector('.filter-text-input');
    const hideInput = sectionEl.querySelector('.hide-done-input');
    const jumpInput = sectionEl.querySelector('.jump-row-input');
    if (textInput) textInput.value = '';
    if (hideInput) hideInput.checked = false;
    if (jumpInput) jumpInput.value = '';
    window.filterSectionRows(sectionEl);
  };

  function resolveActiveSections(targetSectionEl) {
    if (targetSectionEl) return [targetSectionEl];
    const sections = Array.from(
      document.querySelectorAll('.section-card, #graphgan-panel, .graphgan-panel')
    );
    if (sections.length > 0) return sections;

    const filterInput = document.querySelector('.filter-text-input');
    const nearestContainer = filterInput?.closest('section, article, div');
    return nearestContainer ? [nearestContainer] : [document.body];
  }

    window.filterRowsByColorKey = function (rawColorKey, options = {}) {
      const normalized =
        window.PatternPalette && typeof window.PatternPalette.normalizeKey === 'function'
          ? window.PatternPalette.normalizeKey(rawColorKey)
          : String(rawColorKey || '').trim();

      if (!normalized) return;

      const toggle = options.toggle !== false;
      const sections = resolveActiveSections(options.sectionEl);

      sections.forEach(sectionEl => {
        const textInput = sectionEl.querySelector('.filter-text-input');
        if (!textInput) return;

        const currentVal = textInput.value.trim();
        const currentNorm =
          window.PatternPalette && typeof window.PatternPalette.normalizeKey === 'function'
            ? window.PatternPalette.normalizeKey(currentVal)
            : currentVal;

        const isSameActiveFilter =
          toggle && currentNorm.toLowerCase() === normalized.toLowerCase();

        textInput.value = isSameActiveFilter ? '' : normalized;
        window.filterSectionRows(sectionEl);

        if (options.scrollToFirst) {
          const firstVisibleRow = Array.from(sectionEl.querySelectorAll('.row-item')).find(
            rowEl => rowEl.style.display !== 'none'
          );
          if (firstVisibleRow) {
            firstVisibleRow.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
          }
        }
      });
    };
})();
