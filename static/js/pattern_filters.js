(function () {
  window.filterSectionRows = function (sectionEl) {
    if (!sectionEl) return;
    const query = (sectionEl.querySelector('.filter-text-input')?.value || '').trim().toLowerCase();
    const hideDone = sectionEl.querySelector('.hide-done-input')?.checked || false;
    const rows = Array.from(sectionEl.querySelectorAll('.row-item'));
    let visibleCount = 0;

    rows.forEach(rowEl => {
      const isDone = rowEl.classList.contains('done');
      const textMatches = !query || rowEl.textContent.toLowerCase().includes(query);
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
})();
