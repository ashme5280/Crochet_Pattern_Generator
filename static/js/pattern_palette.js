(function () {
  const appEl = document.getElementById('pattern-app') || document.body;
  const patternId = appEl.dataset.patternId || '';
  const customerId = appEl.dataset.customerId || '';
  const fallbackPaletteStorageKey = customerId
    ? `pattern_palette:${customerId}:${patternId}`
    : `pattern_palette:${patternId}`;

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

  function cleanColorToken(rawKey) {
    if (!rawKey) return '';
    const cleaned = String(rawKey)
      .replace(/\s*,\s*or\s+.*$/i, '') // e.g. "Black, or darkest color." -> "Black"
      .replace(/\s*\([^)]*\)\s*$/g, '') // trailing notes like "(ch)"
      .replace(/[.]+$/g, '')
      .trim()
      .replace(/\s+/g, ' ');

    if (!cleaned) return '';
    return cleaned
      .split(' ')
      .map(w => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase())
      .join(' ');
  }

  function buildPatternColorIndex() {
    const canonicalByLower = new Map();
    const rowPills = document.querySelectorAll('.section-card .row-item .color-pill[data-color-key]');

    rowPills.forEach(pill => {
      const raw = pill.dataset.colorKey || '';
      const canonical = cleanColorToken(raw);
      if (!canonical) return;

      const lower = canonical.toLowerCase();
      if (!canonicalByLower.has(lower)) {
        canonicalByLower.set(lower, canonical);
      }
      canonicalByLower.set(raw.trim().toLowerCase(), canonical);
    });

    return canonicalByLower;
  }

  let patternColorIndex = null;
  function getPatternColorIndex() {
    if (!patternColorIndex) {
      patternColorIndex = buildPatternColorIndex();
    }
    return patternColorIndex;
  }

  function normalizeRowColorKey(rawKey) {
    if (!rawKey) return '';
    const trimmed = String(rawKey).trim().replace(/\s+/g, ' ');
    const index = getPatternColorIndex();
    return (
      index.get(trimmed.toLowerCase()) ||
      index.get(cleanColorToken(trimmed).toLowerCase()) ||
      cleanColorToken(trimmed)
    );
  }

  function getRowColorKeys() {
    patternColorIndex = buildPatternColorIndex();
    const keys = [];
    const seen = new Set();

    document.querySelectorAll('.section-card .row-item .color-pill[data-color-key]').forEach(pill => {
      const key = normalizeRowColorKey(pill.dataset.colorKey);
      const lower = key.toLowerCase();
      if (key && !seen.has(lower)) {
        seen.add(lower);
        keys.push(key);
      }
    });

    return keys;
  }

  function parseRgbFromColor(colorStr) {
    if (!colorStr) return null;
    const cleanHex = String(colorStr).trim().replace('#', '');
    if (/^[0-9a-fA-F]{6}$/.test(cleanHex)) {
      return {
        r: parseInt(cleanHex.slice(0, 2), 16),
        g: parseInt(cleanHex.slice(2, 4), 16),
        b: parseInt(cleanHex.slice(4, 6), 16),
      };
    }
    const rgbMatch = String(colorStr).match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/i);
    if (rgbMatch) {
      return {
        r: parseInt(rgbMatch[1], 10),
        g: parseInt(rgbMatch[2], 10),
        b: parseInt(rgbMatch[3], 10),
      };
    }
    return null;
  }

  function getContrastTextHex(colorStr) {
    const rgb = parseRgbFromColor(colorStr);
    if (!rgb) return '#111827';
    const yiq = (rgb.r * 299 + rgb.g * 587 + rgb.b * 114) / 1000;
    return yiq >= 150 ? '#111827' : '#ffffff';
  }

  function getSwatchBorder(colorStr) {
    const rgb = parseRgbFromColor(colorStr);
    if (!rgb) return '1px solid rgba(17, 24, 39, 0.16)';
    const yiq = (rgb.r * 299 + rgb.g * 587 + rgb.b * 114) / 1000;
    return yiq < 55 ? '1px solid rgba(255, 255, 255, 0.28)' : '1px solid rgba(17, 24, 39, 0.16)';
  }

  function resolveDefaultShade(colorKey, rawDefaultBg) {
    const isPlaceholder = !rawDefaultBg || rawDefaultBg.toLowerCase() === '#e5e7eb';
    if (!isPlaceholder) return rawDefaultBg;

    const probe = document.createElement('span');
    probe.style.color = colorKey.toLowerCase().replace(/\s+/g, '');
    document.body.appendChild(probe);
    const computed = getComputedStyle(probe).color;
    probe.remove();

    const rgb = parseRgbFromColor(computed);
    if (rgb) {
      return (
        '#' +
        [rgb.r, rgb.g, rgb.b]
          .map(v => v.toString(16).padStart(2, '0'))
          .join('')
      );
    }
    return '#e5e7eb';
  }

  function refreshChartIfOpen() {
    if (document.getElementById('chart-preview-details')?.open && window.renderTapestryChart) {
      window.renderTapestryChart();
    }
  }

  function getActivePaletteKey() {
    return window.PatternSync?.paletteStorageKey || fallbackPaletteStorageKey;
  }

  function readSavedPalette(keyOverride) {
    const storageKey = keyOverride || getActivePaletteKey();
    try {
      const raw = safeGetItem(storageKey);
      const parsed = raw ? JSON.parse(raw) : {};
      return parsed && typeof parsed === 'object' ? parsed : {};
    } catch (_) {
      return {};
    }
  }

  function refreshActiveColorKeys() {
    const keys = getRowColorKeys();
    return new Set(keys.map(k => k.toLowerCase()));
  }

  let activeKeySet = refreshActiveColorKeys();

  function limitCustomizerToRowColors() {
    const seenPickers = new Set();

    document.querySelectorAll('#palette-editor-details .palette-item').forEach(itemEl => {
      const picker = itemEl.querySelector('.palette-color-input');
      const pill = itemEl.querySelector('.color-pill');
      const rawKey = picker?.dataset.colorKey || pill?.dataset.colorKey || pill?.textContent || '';
      const normalized = normalizeRowColorKey(rawKey);
      const lower = normalized.toLowerCase();

      const isRowColor = Boolean(normalized) && activeKeySet.has(lower);
      const isDuplicate = seenPickers.has(lower);

      if (!isRowColor || isDuplicate) {
        itemEl.style.display = 'none';
        if (picker) picker.disabled = true;
        return;
      }

      seenPickers.add(lower);
      itemEl.style.display = '';
      if (picker) {
        picker.disabled = false;
        picker.dataset.colorKey = normalized;
        picker.dataset.defaultBg = resolveDefaultShade(
          normalized,
          picker.dataset.defaultBg || picker.value
        );
      }
      if (pill) {
        pill.dataset.colorKey = normalized;
        pill.textContent = normalized;
      }
    });
  }

  window.applyColorToPills = function (rawColorKey, bgHex) {
    const colorKey = normalizeRowColorKey(rawColorKey);
    if (!colorKey || !bgHex) return;

    const resolvedText = getContrastTextHex(bgHex);
    const resolvedBorder = getSwatchBorder(bgHex);

    document.querySelectorAll('.color-pill[data-color-key]').forEach(pill => {
      if (normalizeRowColorKey(pill.dataset.colorKey).toLowerCase() === colorKey.toLowerCase()) {
        pill.style.backgroundColor = bgHex;
        pill.style.color = resolvedText;
        pill.style.border = resolvedBorder;
      }
    });

    const picker = Array.from(document.querySelectorAll('.palette-color-input')).find(
      el =>
        !el.disabled &&
        normalizeRowColorKey(el.dataset.colorKey).toLowerCase() === colorKey.toLowerCase()
    );
    if (picker && picker.value.toLowerCase() !== bgHex.toLowerCase()) {
      picker.value = bgHex;
    }
  };

  function restoreDefaultsToPills() {
    document.querySelectorAll('.palette-color-input:not(:disabled)').forEach(picker => {
      const colorKey = normalizeRowColorKey(picker.dataset.colorKey);
      if (!colorKey) return;
      const defaultBg = resolveDefaultShade(colorKey, picker.dataset.defaultBg || picker.value);
      window.applyColorToPills(colorKey, defaultBg);
    });
  }

  function applySavedPaletteToDOM() {
    patternColorIndex = null;
    activeKeySet = refreshActiveColorKeys();
    limitCustomizerToRowColors();
    restoreDefaultsToPills();
    const savedPalette = readSavedPalette();
    Object.entries(savedPalette).forEach(([rawKey, shades]) => {
      const colorKey = normalizeRowColorKey(rawKey);
      const bg = typeof shades === 'string' ? shades : shades?.bg;
      if (colorKey && activeKeySet.has(colorKey.toLowerCase()) && bg) {
        window.applyColorToPills(colorKey, bg);
      }
    });
    refreshChartIfOpen();
  }

  window.updateColorShade = function (rawColorKey, newBgHex) {
    const colorKey = normalizeRowColorKey(rawColorKey);
    if (!colorKey || !newBgHex || !activeKeySet.has(colorKey.toLowerCase())) return;

    const storageKey = getActivePaletteKey();
    const textHex = getContrastTextHex(newBgHex);
    window.applyColorToPills(colorKey, newBgHex);

    const saved = readSavedPalette(storageKey);
    saved[colorKey] = { bg: newBgHex, text: textHex };
    safeSetItem(storageKey, JSON.stringify(saved));
    refreshChartIfOpen();

    if (window.PatternSync?.scheduleSave) {
      window.PatternSync.scheduleSave(true);
    }
  };

  window.resetCustomPalette = function () {
    const storageKey = getActivePaletteKey();
    safeRemoveItem(storageKey);
    restoreDefaultsToPills();
    refreshChartIfOpen();

    if (window.PatternSync?.scheduleSave) {
      window.PatternSync.scheduleSave(true);
    }
  };

  window.PatternPalette = {
    normalizeKey: normalizeRowColorKey,
    getRowColorKeys,
    getContrastTextHex,
    getSwatchBorder,
    applySavedPaletteToDOM,
    getResolvedColor(rawKey, fallbackBg = '#e5e7eb') {
      const key = normalizeRowColorKey(rawKey);
      const saved = readSavedPalette();
      const matchedEntry = Object.entries(saved).find(
        ([k]) => normalizeRowColorKey(k).toLowerCase() === key.toLowerCase()
      );
      const entryVal = matchedEntry?.[1];
      const savedBg = typeof entryVal === 'string' ? entryVal : entryVal?.bg;
      const bg = savedBg || resolveDefaultShade(key, fallbackBg);
      return {
        key,
        bg,
        text: getContrastTextHex(bg),
      };
    },
  };

  limitCustomizerToRowColors();
  applySavedPaletteToDOM();

  // Re-apply palette & refresh chart when server progress finishes hydrating
  window.addEventListener('pattern:hydrated', applySavedPaletteToDOM);
})();
