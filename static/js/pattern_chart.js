(function () {
  const CANONICAL_ROW_COLORS = [
    'Black',
    'Maroon',
    'Red',
    'Terra Cotta',
    'Orange',
    'Yellow',
    'Cream',
  ];

  let chartRowMatrix = [];

  function getHandedness() {
    const selectEl = document.querySelector('select[name="handedness"]');
    const appEl = document.getElementById('pattern-app') || document.body;
    const raw = selectEl?.value || appEl?.dataset?.handedness || 'right';(function () {
      const CANONICAL_ROW_COLORS = [
        'Black',
        'Maroon',
        'Red',
        'Terra Cotta',
        'Orange',
        'Yellow',
        'Cream',
      ];

      let chartRowMatrix = [];

      function getHandedness() {
        const selectEl = document.querySelector('select[name="handedness"]');
        const appEl = document.getElementById('pattern-app') || document.body;
        const raw = selectEl?.value || appEl?.dataset?.handedness || 'right';
        return String(raw).toLowerCase() === 'left' ? 'left' : 'right';
      }

      function normalizeColorKey(rawKey) {
        if (!rawKey) return '';
        if (window.PatternPalette && typeof window.PatternPalette.normalizeKey === 'function') {
          const normalized = window.PatternPalette.normalizeKey(rawKey);
          if (normalized) return normalized;
        }
        const trimmed = String(rawKey).trim().replace(/\s+/g, ' ');
        if (/^black\b/i.test(trimmed)) return 'Black';
        const match = CANONICAL_ROW_COLORS.find(c => c.toLowerCase() === trimmed.toLowerCase());
        return match || trimmed;
      }

      function rgbToHex(rgbStr) {
        if (!rgbStr) return null;
        const trimmed = String(rgbStr).trim();
        if (/^#[0-9a-fA-F]{6}$/.test(trimmed)) return trimmed.toLowerCase();
        const match = trimmed.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/i);
        if (!match) return null;
        return (
          '#' +
          [match[1], match[2], match[3]]
            .map(n => Math.max(0, Math.min(255, parseInt(n, 10))).toString(16).padStart(2, '0'))
            .join('')
        );
      }

      function getEditorSwatchHex(colorKey) {
        const targetLower = (normalizeColorKey(colorKey) || '').toLowerCase();
        if (!targetLower) return null;

        const items = document.querySelectorAll('#palette-editor-details .palette-item');
        for (const item of items) {
          const picker = item.querySelector('.palette-color-input:not(:disabled)');
          const pill = item.querySelector('.color-pill');
          const itemKey = normalizeColorKey(
            picker?.dataset?.colorKey || pill?.dataset?.colorKey || pill?.textContent || ''
          ).toLowerCase();
          if (itemKey !== targetLower) continue;

          const pillBg = pill ? rgbToHex(pill.style.backgroundColor || getComputedStyle(pill).backgroundColor) : null;
          if (pillBg && pillBg !== '#e5e7eb') return pillBg;

          const pickerHex = rgbToHex(picker?.value || picker?.dataset?.defaultBg);
          if (pickerHex && pickerHex !== '#e5e7eb') return pickerHex;
        }
        return null;
      }

      function getEffectiveLabel(colorKey) {
        const key = normalizeColorKey(colorKey);
        const lower = (key || '').toLowerCase();
        if (!lower) return colorKey;

        if (window.PatternPalette && typeof window.PatternPalette.getEffectiveLabel === 'function') {
          const effective = window.PatternPalette.getEffectiveLabel(key, key);
          if (effective) return effective;
        }

        if (window.PatternPalette && typeof window.PatternPalette.getSavedLabels === 'function') {
          const saved = window.PatternPalette.getSavedLabels();
          if (saved && saved[lower]) return saved[lower];
        }

        const pill = document.querySelector(
          `#palette-editor-details .color-pill[data-color-key="${CSS.escape(lower)}"]`
        );
        const baseLabel = pill?.dataset?.baseLabel || pill?.textContent?.trim();
        return baseLabel || colorKey;
      }

      function extractColorNameFromPill(pill) {
        if (pill.dataset.colorPill) {
          return normalizeColorKey(pill.dataset.colorPill);
        }
        if (pill.dataset.colorKey) {
          return normalizeColorKey(pill.dataset.colorKey);
        }
        const text = pill.textContent.trim().replace(/^\d+\s+/, '');
        return normalizeColorKey(text);
      }

      function resolveColorForKey(rawKey, fallbackBg = '#e5e7eb') {
        const colorKey = normalizeColorKey(rawKey);
        const lower = colorKey.toLowerCase();
        const editorHex = getEditorSwatchHex(colorKey);

        const savedOverrides =
          window.PatternPalette && typeof window.PatternPalette.getSavedOverrides === 'function'
            ? window.PatternPalette.getSavedOverrides()
            : {};
        const hasSavedOverride = Object.keys(savedOverrides).some(
          k => normalizeColorKey(k).toLowerCase() === lower
        );

        const effectiveFallback = hasSavedOverride
          ? fallbackBg
          : (editorHex || fallbackBg);

        if (window.PatternPalette && typeof window.PatternPalette.getResolvedColor === 'function') {
          const resolved = window.PatternPalette.getResolvedColor(colorKey, effectiveFallback);
          return {
            colorKey: normalizeColorKey(resolved.key || colorKey),
            bg: resolved.bg || effectiveFallback,
            text: resolved.text || '#111827',
          };
        }
        return { colorKey, bg: effectiveFallback, text: '#111827' };
      }

      function resolveCellStyle(pill) {
        const colorKey = extractColorNameFromPill(pill);
        const computedBg =
          getEditorSwatchHex(colorKey) ||
          pill.dataset.defaultBg ||
          getComputedStyle(pill).backgroundColor ||
          '#e5e7eb';
        return resolveColorForKey(colorKey, computedBg);
      }

      function getLegendBorder(hexOrRgb) {
        if (window.PatternPalette && typeof window.PatternPalette.getSwatchBorder === 'function') {
          return window.PatternPalette.getSwatchBorder(hexOrRgb);
        }
        if (!hexOrRgb) return '1px solid rgba(17, 24, 39, 0.2)';
        const hexMatch = hexOrRgb.trim().match(/^#?([0-9a-fA-F]{6})$/);
        if (hexMatch) {
          const clean = hexMatch[1];
          const r = parseInt(clean.slice(0, 2), 16);
          const g = parseInt(clean.slice(2, 4), 16);
          const b = parseInt(clean.slice(4, 6), 16);
          const yiq = (r * 299 + g * 587 + b * 114) / 1000;
          return yiq < 55
            ? '1px solid rgba(255, 255, 255, 0.35)'
            : '1px solid rgba(17, 24, 39, 0.2)';
        }
        const rgbMatch = hexOrRgb.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/i);
        if (rgbMatch) {
          const r = parseInt(rgbMatch[1], 10);
          const g = parseInt(rgbMatch[2], 10);
          const b = parseInt(rgbMatch[3], 10);
          const yiq = (r * 299 + g * 587 + b * 114) / 1000;
          return yiq < 55
            ? '1px solid rgba(255, 255, 255, 0.35)'
            : '1px solid rgba(17, 24, 39, 0.2)';
        }
        return '1px solid rgba(17, 24, 39, 0.2)';
      }

      function parsePillCount(pill) {
        const match = pill.textContent.trim().match(/^(\d+)/);
        return match ? Math.max(1, parseInt(match[1], 10)) : 1;
      }

      function expandPillIntoCells(pill, targetCells, multiplier = 1) {
        const count = parsePillCount(pill) * Math.max(1, multiplier);
        const { colorKey, bg } = resolveCellStyle(pill);
        const displayLabel = getEffectiveLabel(colorKey) || colorKey;
        const label = displayLabel ? `${parsePillCount(pill)} ${displayLabel}` : pill.textContent.trim();
        for (let i = 0; i < count; i++) {
          targetCells.push({ bg, label, colorKey });
        }
      }

      function parseRepeatTimes(repeatEl) {
        const text = repeatEl.textContent || '';
        const match = text.match(/(?:×|x|\*)\s*(\d+)/i);
        return match ? Math.max(1, parseInt(match[1], 10)) : 1;
      }

      function parseRowsForChart() {
        const matrix = [];
        document.querySelectorAll('.section-card').forEach(sectionEl => {
          const sectionName = sectionEl.querySelector('h2')?.textContent?.trim() || 'Section';
          sectionEl.querySelectorAll('.row-item').forEach(rowEl => {
            const rowNum = parseInt(rowEl.dataset.rowNum || '0', 10);
            const rowLabel = rowEl.querySelector('.row-label')?.textContent?.trim() || `Row ${rowNum}`;
            if (rowNum === 0 && /foundation/i.test(rowLabel)) return;

            const cells = [];
            const tokenFlow = rowEl.querySelector('.token-flow');
            if (!tokenFlow) return;

            Array.from(tokenFlow.children).forEach(node => {
              if (node.classList.contains('color-pill')) {
                expandPillIntoCells(node, cells, 1);
              } else if (node.classList.contains('repeat-group')) {
                const times = parseRepeatTimes(node);
                const innerPills = Array.from(node.querySelectorAll('.color-pill'));
                innerPills.forEach(pill => expandPillIntoCells(pill, cells, times));
              }
            });

            if (cells.length > 0) {
              matrix.push({ sectionEl, sectionName, rowNum, rowLabel, cells });
            }
          });
        });
        return matrix;
      }

      function getActiveFilterQuery() {
        const activeInput =
          document.querySelector(
            '.section-card .filter-text-input, #graphgan-panel .filter-text-input, .graphgan-panel .filter-text-input'
          ) || document.querySelector('.filter-text-input');
        return (activeInput?.value || '').trim();
      }

      function syncLegendHighlight(rawQuery) {
        const legendEl = document.getElementById('chart-legend');
        if (!legendEl) return;

        const normalizedQuery = normalizeColorKey(rawQuery).toLowerCase();
        const badges = legendEl.querySelectorAll('.chart-legend-badge, .color-pill');

        badges.forEach(badge => {
          const rawBadgeKey = badge.dataset.colorKey || badge.textContent || '';
          const normalizedBadgeKey = normalizeColorKey(rawBadgeKey).toLowerCase();
          const isActive = Boolean(normalizedQuery) && normalizedBadgeKey === normalizedQuery;

          badge.classList.toggle('is-active-filter', isActive);
          badge.setAttribute('aria-pressed', isActive ? 'true' : 'false');
          badge.style.outline = isActive ? '2px solid #2563eb' : 'none';
          badge.style.outlineOffset = isActive ? '2px' : '0px';
        });
      }

      function renderChartLegend(matrix) {
        const legendEl = document.getElementById('chart-legend');
        if (!legendEl) return;

        const presentLower = new Set();
        const fallbackBgByKey = new Map();

        matrix.forEach(rowData => {
          rowData.cells.forEach(cell => {
            if (!cell.colorKey) return;
            const lower = cell.colorKey.toLowerCase();
            presentLower.add(lower);
            if (!fallbackBgByKey.has(lower)) {
              fallbackBgByKey.set(lower, cell.bg);
            }
          });
        });

        const orderedKeys = CANONICAL_ROW_COLORS.filter(k => presentLower.has(k.toLowerCase()));
        presentLower.forEach(lower => {
          if (!orderedKeys.some(k => k.toLowerCase() === lower)) {
            const match = matrix
              .flatMap(r => r.cells)
              .find(c => c.colorKey.toLowerCase() === lower);
            if (match?.colorKey) orderedKeys.push(match.colorKey);
          }
        });

        legendEl.innerHTML = '';
        orderedKeys.forEach(key => {
          const fallbackBg = fallbackBgByKey.get(key.toLowerCase()) || '#e5e7eb';
          const resolved = resolveColorForKey(key, fallbackBg);

          const badge = document.createElement('button');
          badge.type = 'button';
          badge.className = 'color-pill chart-legend-badge';
          badge.dataset.colorKey = resolved.colorKey;
          badge.textContent = getEffectiveLabel(resolved.colorKey) || resolved.colorKey;
          badge.style.backgroundColor = resolved.bg;
          badge.style.color = resolved.text;
          badge.style.border = getLegendBorder(resolved.bg);
          legendEl.appendChild(badge);
        });

        syncLegendHighlight(getActiveFilterQuery());
      }

      function bindChartLegendEvents() {
        const legendEl = document.getElementById('chart-legend');
        if (legendEl && legendEl.dataset.legendEventsBound !== 'true') {
          legendEl.dataset.legendEventsBound = 'true';

          legendEl.addEventListener('click', (event) => {
            const badge = event.target.closest('.chart-legend-badge, .color-pill');
            if (!badge || !legendEl.contains(badge)) return;

            const rawKey = badge.dataset.colorKey || badge.textContent.trim();
            const normalizedKey = normalizeColorKey(rawKey);
            if (!normalizedKey) return;

            if (typeof window.filterRowsByColorKey === 'function') {
              window.filterRowsByColorKey(normalizedKey, {
                toggle: true,
                scrollToFirst: true,
              });
            } else if (typeof window.filterSectionRows === 'function') {
              const sectionEl =
                document.querySelector('.section-card, #graphgan-panel, .graphgan-panel') ||
                document.querySelector('.filter-text-input')?.closest('section, article, div');
              const textInput = sectionEl?.querySelector('.filter-text-input');
              if (textInput && sectionEl) {
                const currentNorm = normalizeColorKey(textInput.value).toLowerCase();
                textInput.value = currentNorm === normalizedKey.toLowerCase() ? '' : normalizedKey;
                window.filterSectionRows(sectionEl);
              }
            }
          });
        }

        if (!document.body.dataset.chartFilterSyncBound) {
          document.body.dataset.chartFilterSyncBound = 'true';

          document.addEventListener('pattern:filter-changed', (event) => {
            const query = event.detail?.query ?? getActiveFilterQuery();
            syncLegendHighlight(query);
          });

          document.addEventListener('pattern:chart-rendered', () => {
            syncLegendHighlight(getActiveFilterQuery());
          });

          document.addEventListener('pattern:palette-updated', () => {
            if (document.getElementById('chart-preview-details')?.open && window.renderTapestryChart) {
              window.renderTapestryChart();
            }
          });
        }

        syncLegendHighlight(getActiveFilterQuery());
      }

      function getCanvasCoords(canvas, clientX, clientY) {
        const rect = canvas.getBoundingClientRect();
        const cellSize = parseInt(canvas.dataset.cellSize || '3', 10);
        const maxCols = parseInt(canvas.dataset.maxCols || '0', 10);
        const handedness = canvas.dataset.handedness || getHandedness();
        const scaleX = rect.width ? canvas.width / rect.width : 1;
        const scaleY = rect.height ? canvas.height / rect.height : 1;
        const canvasX = (clientX - rect.left) * scaleX;
        const canvasY = (clientY - rect.top) * scaleY;

        const visualCol = Math.floor(canvasX / cellSize);
        const col =
          handedness === 'left'
            ? visualCol
            : Math.max(0, maxCols - 1 - visualCol);

        const visualRow = Math.floor(canvasY / cellSize);
        const rIdx = chartRowMatrix.length - 1 - visualRow;
        return { col, visualRow, rIdx };
      }

      window.renderTapestryChart = function () {
        const canvas = document.getElementById('tapestry-chart-canvas');
        if (!canvas) return;

        chartRowMatrix = parseRowsForChart();
        if (chartRowMatrix.length === 0) return;

        renderChartLegend(chartRowMatrix);
        bindChartLegendEvents();

        const handedness = getHandedness();
        const cellSize = parseInt(document.getElementById('chart-zoom-select')?.value || '3', 10);
        const showGrid = document.getElementById('chart-gridlines')?.checked ?? true;
        const maxCols = Math.max(...chartRowMatrix.map(r => r.cells.length));
        const numRows = chartRowMatrix.length;

        const pixelWidth = maxCols * cellSize;
        const pixelHeight = numRows * cellSize;
        canvas.width = pixelWidth;
        canvas.height = pixelHeight;
        canvas.style.width = `${pixelWidth}px`;
        canvas.style.height = `${pixelHeight}px`;
        canvas.style.maxWidth = 'none';
        canvas.dataset.cellSize = String(cellSize);
        canvas.dataset.maxCols = String(maxCols);
        canvas.dataset.handedness = handedness;

        const ctx = canvas.getContext('2d');
        ctx.fillStyle = '#ffffff';
        ctx.fillRect(0, 0, canvas.width, canvas.height);

        chartRowMatrix.forEach((rowData, rIdx) => {
          const y = (numRows - 1 - rIdx) * cellSize;
          const rowCols = rowData.cells.length;
          rowData.cells.forEach((cell, cIdx) => {
            const visualCol = handedness === 'left' ? cIdx : (rowCols - 1 - cIdx);
            ctx.fillStyle = cell.bg;
            ctx.fillRect(visualCol * cellSize, y, cellSize, cellSize);
          });
        });

        if (showGrid && cellSize >= 3) {
          ctx.strokeStyle = 'rgba(15, 23, 42, 0.22)';
          ctx.lineWidth = 0.6;
          ctx.beginPath();
          for (let c = 0; c <= maxCols; c++) {
            ctx.moveTo(c * cellSize + 0.5, 0);
            ctx.lineTo(c * cellSize + 0.5, canvas.height);
          }
          for (let r = 0; r <= numRows; r++) {
            ctx.moveTo(0, r * cellSize + 0.5);
            ctx.lineTo(canvas.width, r * cellSize + 0.5);
          }
          ctx.stroke();
        }

        document.dispatchEvent(
          new CustomEvent('pattern:chart-rendered', {
            detail: { query: getActiveFilterQuery(), handedness },
          })
        );
      };

      const chartCanvasEl = document.getElementById('tapestry-chart-canvas');
      if (chartCanvasEl) {
        chartCanvasEl.addEventListener('mousemove', (e) => {
          const { col, rIdx } = getCanvasCoords(chartCanvasEl, e.clientX, e.clientY);
          const rowData = chartRowMatrix[rIdx];
          const readout = document.getElementById('chart-hover-readout');
          if (!readout) return;

          if (rowData && rowData.cells[col]) {
            readout.textContent = `${rowData.rowLabel} · Stitch ${col + 1} (${rowData.cells[col].label})`;
          } else {
            readout.textContent = 'Hover over the chart to inspect row & stitch details.';
          }
        });

        chartCanvasEl.addEventListener('click', (e) => {
          const { rIdx } = getCanvasCoords(chartCanvasEl, e.clientX, e.clientY);
          const rowData = chartRowMatrix[rIdx];
          if (!rowData) return;

          const jumpInput = rowData.sectionEl.querySelector('.jump-row-input');
          if (jumpInput && window.jumpToRow) {
            jumpInput.value = String(rowData.rowNum);
            window.jumpToRow(rowData.sectionEl);
          }
        });
      }

      if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', bindChartLegendEvents, { once: true });
      } else {
        bindChartLegendEvents();
      }
    })();
    return String(raw).toLowerCase() === 'left' ? 'left' : 'right';
  }

  function normalizeColorKey(rawKey) {
    if (!rawKey) return '';
    if (window.PatternPalette && typeof window.PatternPalette.normalizeKey === 'function') {
      const normalized = window.PatternPalette.normalizeKey(rawKey);
      if (normalized) return normalized;
    }
    const trimmed = String(rawKey).trim().replace(/\s+/g, ' ');
    if (/^black\b/i.test(trimmed)) return 'Black';
    const match = CANONICAL_ROW_COLORS.find(c => c.toLowerCase() === trimmed.toLowerCase());
    return match || trimmed;
  }

  function getEffectiveLabel(colorKey) {
    const key = normalizeColorKey(colorKey);
    const lower = (key || '').toLowerCase();
    if (!lower) return colorKey;

    if (window.PatternPalette && typeof window.PatternPalette.getEffectiveLabel === 'function') {
      const effective = window.PatternPalette.getEffectiveLabel(key, key);
      if (effective) return effective;
    }

    if (window.PatternPalette && typeof window.PatternPalette.getSavedLabels === 'function') {
      const saved = window.PatternPalette.getSavedLabels();
      if (saved && saved[lower]) return saved[lower];
    }

    const pill = document.querySelector(
      `#palette-editor-details .color-pill[data-color-key="${CSS.escape(lower)}"]`
    );
    const baseLabel = pill?.dataset?.baseLabel || pill?.textContent?.trim();
    return baseLabel || colorKey;
  }

  function extractColorNameFromPill(pill) {
    if (pill.dataset.colorPill) {
      return normalizeColorKey(pill.dataset.colorPill);
    }
    if (pill.dataset.colorKey) {
      return normalizeColorKey(pill.dataset.colorKey);
    }
    const text = pill.textContent.trim().replace(/^\d+\s+/, '');
    return normalizeColorKey(text);
  }

  function resolveColorForKey(rawKey, fallbackBg = '#e5e7eb') {
    const colorKey = normalizeColorKey(rawKey);
    if (window.PatternPalette && typeof window.PatternPalette.getResolvedColor === 'function') {
      const resolved = window.PatternPalette.getResolvedColor(colorKey, fallbackBg);
      return {
        colorKey: normalizeColorKey(resolved.key || colorKey),
        bg: resolved.bg || fallbackBg,
        text: resolved.text || '#111827',
      };
    }
    return { colorKey, bg: fallbackBg, text: '#111827' };
  }

  function resolveCellStyle(pill) {
    const colorKey = extractColorNameFromPill(pill);
    const computedBg =
      pill.dataset.defaultBg ||
      getComputedStyle(pill).backgroundColor ||
      '#e5e7eb';
    return resolveColorForKey(colorKey, computedBg);
  }

  function getLegendBorder(hexOrRgb) {
    if (window.PatternPalette && typeof window.PatternPalette.getSwatchBorder === 'function') {
      return window.PatternPalette.getSwatchBorder(hexOrRgb);
    }
    if (!hexOrRgb) return '1px solid rgba(17, 24, 39, 0.2)';
    const hexMatch = hexOrRgb.trim().match(/^#?([0-9a-fA-F]{6})$/);
    if (hexMatch) {
      const clean = hexMatch[1];
      const r = parseInt(clean.slice(0, 2), 16);
      const g = parseInt(clean.slice(2, 4), 16);
      const b = parseInt(clean.slice(4, 6), 16);
      const yiq = (r * 299 + g * 587 + b * 114) / 1000;
      return yiq < 55
        ? '1px solid rgba(255, 255, 255, 0.35)'
        : '1px solid rgba(17, 24, 39, 0.2)';
    }
    const rgbMatch = hexOrRgb.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/i);
    if (rgbMatch) {
      const r = parseInt(rgbMatch[1], 10);
      const g = parseInt(rgbMatch[2], 10);
      const b = parseInt(rgbMatch[3], 10);
      const yiq = (r * 299 + g * 587 + b * 114) / 1000;
      return yiq < 55
        ? '1px solid rgba(255, 255, 255, 0.35)'
        : '1px solid rgba(17, 24, 39, 0.2)';
    }
    return '1px solid rgba(17, 24, 39, 0.2)';
  }

  function parsePillCount(pill) {
    const match = pill.textContent.trim().match(/^(\d+)/);
    return match ? Math.max(1, parseInt(match[1], 10)) : 1;
  }

  function expandPillIntoCells(pill, targetCells, multiplier = 1) {
    const count = parsePillCount(pill) * Math.max(1, multiplier);
    const { colorKey, bg } = resolveCellStyle(pill);
    const displayLabel = getEffectiveLabel(colorKey) || colorKey;
    const label = displayLabel ? `${parsePillCount(pill)} ${displayLabel}` : pill.textContent.trim();
    for (let i = 0; i < count; i++) {
      targetCells.push({ bg, label, colorKey });
    }
  }

  function parseRepeatTimes(repeatEl) {
    const text = repeatEl.textContent || '';
    const match = text.match(/(?:×|x|\*)\s*(\d+)/i);
    return match ? Math.max(1, parseInt(match[1], 10)) : 1;
  }

  function parseRowsForChart() {
    const matrix = [];
    document.querySelectorAll('.section-card').forEach(sectionEl => {
      const sectionName = sectionEl.querySelector('h2')?.textContent?.trim() || 'Section';
      sectionEl.querySelectorAll('.row-item').forEach(rowEl => {
        const rowNum = parseInt(rowEl.dataset.rowNum || '0', 10);
        const rowLabel = rowEl.querySelector('.row-label')?.textContent?.trim() || `Row ${rowNum}`;
        if (rowNum === 0 && /foundation/i.test(rowLabel)) return;

        const cells = [];
        const tokenFlow = rowEl.querySelector('.token-flow');
        if (!tokenFlow) return;

        Array.from(tokenFlow.children).forEach(node => {
          if (node.classList.contains('color-pill')) {
            expandPillIntoCells(node, cells, 1);
          } else if (node.classList.contains('repeat-group')) {
            const times = parseRepeatTimes(node);
            const innerPills = Array.from(node.querySelectorAll('.color-pill'));
            innerPills.forEach(pill => expandPillIntoCells(pill, cells, times));
          }
        });

        if (cells.length > 0) {
          matrix.push({ sectionEl, sectionName, rowNum, rowLabel, cells });
        }
      });
    });
    return matrix;
  }

  function getActiveFilterQuery() {
    const activeInput =
      document.querySelector(
        '.section-card .filter-text-input, #graphgan-panel .filter-text-input, .graphgan-panel .filter-text-input'
      ) || document.querySelector('.filter-text-input');
    return (activeInput?.value || '').trim();
  }

  function syncLegendHighlight(rawQuery) {
    const legendEl = document.getElementById('chart-legend');
    if (!legendEl) return;

    const normalizedQuery = normalizeColorKey(rawQuery).toLowerCase();
    const badges = legendEl.querySelectorAll('.chart-legend-badge, .color-pill');

    badges.forEach(badge => {
      const rawBadgeKey = badge.dataset.colorKey || badge.textContent || '';
      const normalizedBadgeKey = normalizeColorKey(rawBadgeKey).toLowerCase();
      const isActive = Boolean(normalizedQuery) && normalizedBadgeKey === normalizedQuery;

      badge.classList.toggle('is-active-filter', isActive);
      badge.setAttribute('aria-pressed', isActive ? 'true' : 'false');
      badge.style.outline = isActive ? '2px solid #2563eb' : 'none';
      badge.style.outlineOffset = isActive ? '2px' : '0px';
    });
  }

  function renderChartLegend(matrix) {
    const legendEl = document.getElementById('chart-legend');
    if (!legendEl) return;

    const presentLower = new Set();
    const fallbackBgByKey = new Map();

    matrix.forEach(rowData => {
      rowData.cells.forEach(cell => {
        if (!cell.colorKey) return;
        const lower = cell.colorKey.toLowerCase();
        presentLower.add(lower);
        if (!fallbackBgByKey.has(lower)) {
          fallbackBgByKey.set(lower, cell.bg);
        }
      });
    });

    const orderedKeys = CANONICAL_ROW_COLORS.filter(k => presentLower.has(k.toLowerCase()));
    presentLower.forEach(lower => {
      if (!orderedKeys.some(k => k.toLowerCase() === lower)) {
        const match = matrix
          .flatMap(r => r.cells)
          .find(c => c.colorKey.toLowerCase() === lower);
        if (match?.colorKey) orderedKeys.push(match.colorKey);
      }
    });

    legendEl.innerHTML = '';
    orderedKeys.forEach(key => {
      const fallbackBg = fallbackBgByKey.get(key.toLowerCase()) || '#e5e7eb';
      const resolved = resolveColorForKey(key, fallbackBg);

      const badge = document.createElement('button');
      badge.type = 'button';
      badge.className = 'color-pill chart-legend-badge';
      badge.dataset.colorKey = resolved.colorKey;
      badge.textContent = getEffectiveLabel(resolved.colorKey) || resolved.colorKey;
      badge.style.backgroundColor = resolved.bg;
      badge.style.color = resolved.text;
      badge.style.border = getLegendBorder(resolved.bg);
      legendEl.appendChild(badge);
    });

    syncLegendHighlight(getActiveFilterQuery());
  }

  function bindChartLegendEvents() {
    const legendEl = document.getElementById('chart-legend');
    if (legendEl && legendEl.dataset.legendEventsBound !== 'true') {
      legendEl.dataset.legendEventsBound = 'true';

      legendEl.addEventListener('click', (event) => {
        const badge = event.target.closest('.chart-legend-badge, .color-pill');
        if (!badge || !legendEl.contains(badge)) return;

        const rawKey = badge.dataset.colorKey || badge.textContent.trim();
        const normalizedKey = normalizeColorKey(rawKey);
        if (!normalizedKey) return;

        if (typeof window.filterRowsByColorKey === 'function') {
          window.filterRowsByColorKey(normalizedKey, {
            toggle: true,
            scrollToFirst: true,
          });
        } else if (typeof window.filterSectionRows === 'function') {
          const sectionEl =
            document.querySelector('.section-card, #graphgan-panel, .graphgan-panel') ||
            document.querySelector('.filter-text-input')?.closest('section, article, div');
          const textInput = sectionEl?.querySelector('.filter-text-input');
          if (textInput && sectionEl) {
            const currentNorm = normalizeColorKey(textInput.value).toLowerCase();
            textInput.value = currentNorm === normalizedKey.toLowerCase() ? '' : normalizedKey;
            window.filterSectionRows(sectionEl);
          }
        }
      });
    }

    if (!document.body.dataset.chartFilterSyncBound) {
      document.body.dataset.chartFilterSyncBound = 'true';

      document.addEventListener('pattern:filter-changed', (event) => {
        const query = event.detail?.query ?? getActiveFilterQuery();
        syncLegendHighlight(query);
      });

      document.addEventListener('pattern:chart-rendered', () => {
        syncLegendHighlight(getActiveFilterQuery());
      });

      document.addEventListener('pattern:palette-updated', () => {
        if (document.getElementById('chart-preview-details')?.open && window.renderTapestryChart) {
          window.renderTapestryChart();
        }
      });
    }

    syncLegendHighlight(getActiveFilterQuery());
  }

  function getCanvasCoords(canvas, clientX, clientY) {
    const rect = canvas.getBoundingClientRect();
    const cellSize = parseInt(canvas.dataset.cellSize || '3', 10);
    const maxCols = parseInt(canvas.dataset.maxCols || '0', 10);
    const handedness = canvas.dataset.handedness || getHandedness();
    const scaleX = rect.width ? canvas.width / rect.width : 1;
    const scaleY = rect.height ? canvas.height / rect.height : 1;
    const canvasX = (clientX - rect.left) * scaleX;
    const canvasY = (clientY - rect.top) * scaleY;

    const visualCol = Math.floor(canvasX / cellSize);
    const col =
      handedness === 'left'
        ? visualCol
        : Math.max(0, maxCols - 1 - visualCol);

    const visualRow = Math.floor(canvasY / cellSize);
    const rIdx = chartRowMatrix.length - 1 - visualRow;
    return { col, visualRow, rIdx };
  }

  window.renderTapestryChart = function () {
    const canvas = document.getElementById('tapestry-chart-canvas');
    if (!canvas) return;

    chartRowMatrix = parseRowsForChart();
    if (chartRowMatrix.length === 0) return;

    renderChartLegend(chartRowMatrix);
    bindChartLegendEvents();

    const handedness = getHandedness();
    const cellSize = parseInt(document.getElementById('chart-zoom-select')?.value || '3', 10);
    const showGrid = document.getElementById('chart-gridlines')?.checked ?? true;
    const maxCols = Math.max(...chartRowMatrix.map(r => r.cells.length));
    const numRows = chartRowMatrix.length;

    const pixelWidth = maxCols * cellSize;
    const pixelHeight = numRows * cellSize;
    canvas.width = pixelWidth;
    canvas.height = pixelHeight;
    canvas.style.width = `${pixelWidth}px`;
    canvas.style.height = `${pixelHeight}px`;
    canvas.style.maxWidth = 'none';
    canvas.dataset.cellSize = String(cellSize);
    canvas.dataset.maxCols = String(maxCols);
    canvas.dataset.handedness = handedness;

    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    chartRowMatrix.forEach((rowData, rIdx) => {
      const y = (numRows - 1 - rIdx) * cellSize;
      const rowCols = rowData.cells.length;
      rowData.cells.forEach((cell, cIdx) => {
        const visualCol = handedness === 'left' ? cIdx : (rowCols - 1 - cIdx);
        ctx.fillStyle = cell.bg;
        ctx.fillRect(visualCol * cellSize, y, cellSize, cellSize);
      });
    });

    if (showGrid && cellSize >= 3) {
      ctx.strokeStyle = 'rgba(15, 23, 42, 0.22)';
      ctx.lineWidth = 0.6;
      ctx.beginPath();
      for (let c = 0; c <= maxCols; c++) {
        ctx.moveTo(c * cellSize + 0.5, 0);
        ctx.lineTo(c * cellSize + 0.5, canvas.height);
      }
      for (let r = 0; r <= numRows; r++) {
        ctx.moveTo(0, r * cellSize + 0.5);
        ctx.lineTo(canvas.width, r * cellSize + 0.5);
      }
      ctx.stroke();
    }

    document.dispatchEvent(
      new CustomEvent('pattern:chart-rendered', {
        detail: { query: getActiveFilterQuery(), handedness },
      })
    );
  };

  const chartCanvasEl = document.getElementById('tapestry-chart-canvas');
  if (chartCanvasEl) {
    chartCanvasEl.addEventListener('mousemove', (e) => {
      const { col, rIdx } = getCanvasCoords(chartCanvasEl, e.clientX, e.clientY);
      const rowData = chartRowMatrix[rIdx];
      const readout = document.getElementById('chart-hover-readout');
      if (!readout) return;

      if (rowData && rowData.cells[col]) {
        readout.textContent = `${rowData.rowLabel} · Stitch ${col + 1} (${rowData.cells[col].label})`;
      } else {
        readout.textContent = 'Hover over the chart to inspect row & stitch details.';
      }
    });

    chartCanvasEl.addEventListener('click', (e) => {
      const { rIdx } = getCanvasCoords(chartCanvasEl, e.clientX, e.clientY);
      const rowData = chartRowMatrix[rIdx];
      if (!rowData) return;

      const jumpInput = rowData.sectionEl.querySelector('.jump-row-input');
      if (jumpInput && window.jumpToRow) {
        jumpInput.value = String(rowData.rowNum);
        window.jumpToRow(rowData.sectionEl);
      }
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', bindChartLegendEvents, { once: true });
  } else {
    bindChartLegendEvents();
  }
})();
