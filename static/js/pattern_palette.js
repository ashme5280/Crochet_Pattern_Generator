(function () {
  const appEl = document.getElementById('pattern-app') || document.body;
  const patternId = appEl.dataset.patternId || '';
  const customerId = appEl.dataset.customerId || '';
  const fallbackPaletteStorageKey = customerId
    ? `pattern_palette:${customerId}:${patternId}`
    : `pattern_palette:${patternId}`;
  const labelStorageKey = customerId
    ? `ashme_custom_labels:${customerId}:${patternId}`
    : `ashme_custom_labels:${patternId}`;

  const originalSupplyTextByKey = new Map();
  const originalMetaTextByKey = new Map();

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

  function escapeHtml(val) {
    return String(val ?? '')
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function normalizeHex(val) {
    if (!val) return null;
    const s = String(val).trim();
    const withHash = s.startsWith('#') ? s : `#${s}`;
    return /^#[0-9a-fA-F]{6}$/.test(withHash) ? withHash.toLowerCase() : null;
  }

  function cleanColorToken(rawKey) {
    if (!rawKey) return '';
    const cleaned = String(rawKey)
      .replace(/\s*,\s*or\s+.*$/i, '')
      .replace(/\s*\([^)]*\)\s*$/g, '')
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

  function canUseYarnApiImport() {
    if (appEl.dataset.canImportYarnApi === 'true') return true;
    const viewAs = (appEl.dataset.viewAs || '').toLowerCase();
    return viewAs === 'admin' || viewAs === 'member';
  }

  function readSavedLabels() {
    try {
      const raw = safeGetItem(labelStorageKey);
      const parsed = raw ? JSON.parse(raw) : {};
      if (!parsed || typeof parsed !== 'object') return {};
      const normalized = {};
      for (const [k, v] of Object.entries(parsed)) {
        const key = normalizeRowColorKey(k).toLowerCase() || String(k || '').trim().toLowerCase();
        const label = String(v ?? '').trim().slice(0, 32);
        if (key && label) normalized[key] = label;
      }
      return normalized;
    } catch (_) {
      return {};
    }
  }

  function writeSavedLabels(map) {
    safeSetItem(labelStorageKey, JSON.stringify(map));
  }

  function formatPillLabel(pill, label) {
    const count = (pill.dataset.pillCount || '').trim();
    const stitch = (pill.dataset.pillStitch || '').trim();
    if (pill.dataset.pillCount !== undefined) {
      const prefix = count ? `${count}${label ? ' ' : ''}` : '';
      const suffix = stitch ? ` (${stitch})` : '';
      return `${prefix}${label}${suffix}`;
    }
    return label;
  }

  function getEffectiveLabelForKey(key, fallbackLabel) {
    const savedLabels = readSavedLabels();
    const lower = (key || '').toLowerCase();
    return savedLabels[lower] || fallbackLabel || key;
  }

  function applyLabelsToDOM() {
    const savedLabels = readSavedLabels();

    document.querySelectorAll('.palette-label-input').forEach(inputEl => {
      const key = normalizeRowColorKey(inputEl.dataset.colorKey).toLowerCase() || (inputEl.dataset.colorKey || '').toLowerCase();
      const baseLabel = inputEl.dataset.defaultLabel || key;
      const effective = savedLabels[key] || baseLabel;
      if (inputEl.value !== effective) {
        inputEl.value = effective;
      }
    });

    document.querySelectorAll('.color-pill[data-color-key]').forEach(pill => {
      const key = normalizeRowColorKey(pill.dataset.colorKey).toLowerCase() || (pill.dataset.colorKey || '').toLowerCase();
      const baseLabel = pill.dataset.baseLabel || pill.textContent.trim();
      const effective = savedLabels[key] || baseLabel;

      if (pill.closest('#palette-editor-details .palette-item')) {
        pill.textContent = effective;
      } else {
        pill.textContent = formatPillLabel(pill, effective);
      }
    });

    document.querySelectorAll('[data-action="pick-yarn"]').forEach(btn => {
      const key = normalizeRowColorKey(btn.dataset.colorKey).toLowerCase() || (btn.dataset.colorKey || '').toLowerCase();
      const inputEl = Array.from(document.querySelectorAll('.palette-label-input')).find(
        el => (normalizeRowColorKey(el.dataset.colorKey).toLowerCase() || (el.dataset.colorKey || '').toLowerCase()) === key
      );
      const baseLabel = inputEl?.dataset?.defaultLabel || btn.dataset.colorLabel || key;
      btn.dataset.colorLabel = savedLabels[key] || baseLabel;
    });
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
    const normalized = normalizeHex(rawDefaultBg);
    const isPlaceholder = !normalized || normalized === '#e5e7eb';
    if (!isPlaceholder) return normalized;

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
      applyLabelsToDOM();
      window.renderTapestryChart();
    }
  }

  function getActivePaletteKey() {
    return window.PatternSync?.paletteStorageKey || fallbackPaletteStorageKey;
  }

  function normalizePaletteOverrideEntry(rawKey, entry) {
    const key = normalizeRowColorKey(rawKey) || String(rawKey || '').trim();
    if (!key) return null;

    if (typeof entry === 'string') {
      const hex = normalizeHex(entry);
      if (!hex) return null;
      return {
        key,
        value: {
          bg: hex,
          text: getContrastTextHex(hex),
          source: 'custom_hex',
          yarn_id: null,
          snapshot: null,
        },
      };
    }

    const bg = normalizeHex(entry?.bg || entry?.hex);
    if (!bg) return null;
    const rawSnapshot = entry?.snapshot || entry?.yarn_snapshot || null;
    const isYarnApi =
      entry?.source === 'yarn_api' || Boolean(entry?.yarn_id && rawSnapshot);

    const snapshot = isYarnApi && rawSnapshot
      ? {
          brand: rawSnapshot.brand || 'Unknown Brand',
          line: rawSnapshot.line ?? null,
          colorway: rawSnapshot.colorway || rawSnapshot.name || 'Unknown',
          weight: rawSnapshot.weight ?? null,
          skein_yards: rawSnapshot.skein_yards ?? null,
          skein_grams: rawSnapshot.skein_grams ?? null,
        }
      : null;

    return {
      key,
      value: {
        bg,
        text: normalizeHex(entry?.text || entry?.pill_text_hex) || getContrastTextHex(bg),
        source: isYarnApi ? 'yarn_api' : 'custom_hex',
        yarn_id: isYarnApi ? (entry?.yarn_id ?? null) : null,
        snapshot,
      },
    };
  }

  function migratePaletteOverrides(rawOverrides) {
    const migrated = {};
    if (!rawOverrides || typeof rawOverrides !== 'object') return migrated;

    for (const [rawKey, entry] of Object.entries(rawOverrides)) {
      const norm = normalizePaletteOverrideEntry(rawKey, entry);
      if (norm) {
        migrated[norm.key] = norm.value;
      }
    }
    return migrated;
  }

  function readSavedPalette(keyOverride) {
    const storageKey = keyOverride || getActivePaletteKey();
    try {
      const raw = safeGetItem(storageKey);
      const parsed = raw ? JSON.parse(raw) : {};
      if (!parsed || typeof parsed !== 'object') return {};
      return migratePaletteOverrides(parsed);
    } catch (_) {
      return {};
    }
  }

  function refreshActiveColorKeys() {
    const keys = getRowColorKeys();
    return new Set(keys.map(k => k.toLowerCase()));
  }

  let activeKeySet = refreshActiveColorKeys();

  function captureOriginalLabels() {
    document.querySelectorAll('[data-yarn-meta-for]').forEach(el => {
      const key = normalizeRowColorKey(el.dataset.yarnMetaFor).toLowerCase();
      if (key && !originalMetaTextByKey.has(key)) {
        originalMetaTextByKey.set(key, el.textContent.trim());
      }
    });

    document.querySelectorAll('h2 + ul li .color-pill[data-color-key]').forEach(pill => {
      const li = pill.closest('li');
      const strong = li?.querySelector('strong');
      const key = normalizeRowColorKey(pill.dataset.colorKey).toLowerCase();
      if (key && strong && !originalSupplyTextByKey.has(key)) {
        const spans = Array.from(li.querySelectorAll(':scope > span:not(.color-pill)'));
        const codeEl = spans[0] || null;
        const weightEl = li.querySelector('span[style*="color: #6b7280"]') || null;
        originalSupplyTextByKey.set(key, {
          name: strong.textContent.trim(),
          codeEl,
          codeText: codeEl?.textContent || '',
          weightEl,
          weightText: weightEl?.textContent || '',
          strongEl: strong,
        });
      }
    });
  }

  function syncYarnMetaAndSupplies(savedPalette) {
    captureOriginalLabels();

    document.querySelectorAll('[data-yarn-meta-for]').forEach(el => {
      const lower = normalizeRowColorKey(el.dataset.yarnMetaFor).toLowerCase();
      const entry = Object.entries(savedPalette || {}).find(
        ([k]) => normalizeRowColorKey(k).toLowerCase() === lower
      )?.[1];

      const snap = entry?.snapshot || entry?.yarn_snapshot || null;
      if (entry?.source === 'yarn_api' && snap) {
        el.textContent = `${snap.brand || ''}${snap.colorway ? ' — ' + snap.colorway : ''}`.trim();
      } else if (entry?.source === 'custom_hex') {
        el.textContent = 'Custom Hex';
      } else if (originalMetaTextByKey.has(lower)) {
        el.textContent = originalMetaTextByKey.get(lower);
      }
    });

    originalSupplyTextByKey.forEach((orig, lower) => {
      const entry = Object.entries(savedPalette || {}).find(
        ([k]) => normalizeRowColorKey(k).toLowerCase() === lower
      )?.[1];

      const snap = entry?.snapshot || entry?.yarn_snapshot || null;
      if (entry?.source === 'yarn_api' && snap) {
        orig.strongEl.textContent = snap.line ? `${snap.brand} ${snap.line}` : snap.brand;
        if (orig.codeEl) orig.codeEl.textContent = snap.colorway ? `(${snap.colorway})` : '';
        if (orig.weightEl && snap.weight) orig.weightEl.textContent = `[${snap.weight}]`;
      } else {
        orig.strongEl.textContent = orig.name;
        if (orig.codeEl) orig.codeEl.textContent = orig.codeText;
        if (orig.weightEl) orig.weightEl.textContent = orig.weightText;
      }
    });
  }

  function limitCustomizerToRowColors() {
    const seenPickers = new Set();

    document.querySelectorAll('#palette-editor-details .palette-item').forEach(itemEl => {
      const picker = itemEl.querySelector('.palette-color-input');
      const pill = itemEl.querySelector('.color-pill');
      const labelInput = itemEl.querySelector('.palette-label-input');
      const rawKey = picker?.dataset.colorKey || pill?.dataset.colorKey || pill?.textContent || '';
      const normalized = normalizeRowColorKey(rawKey);
      const lower = normalized.toLowerCase();

      const isRowColor = Boolean(normalized) && activeKeySet.has(lower);
      const isDuplicate = seenPickers.has(lower);

      if (!isRowColor || isDuplicate) {
        itemEl.style.display = 'none';
        if (picker) picker.disabled = true;
        if (labelInput) labelInput.disabled = true;
        return;
      }

      seenPickers.add(lower);
      itemEl.style.display = '';
      if (picker) {
        picker.disabled = false;
        picker.dataset.colorKey = normalized;
        picker.dataset.defaultBg = resolveDefaultShade(
          normalized,
          picker.dataset.defaultBg || pill?.dataset?.defaultBg || picker.value
        );
      }
      if (labelInput) {
        labelInput.disabled = false;
        labelInput.dataset.colorKey = normalized;
        const baseLabel = labelInput.dataset.defaultLabel || pill?.dataset?.baseLabel || pill?.textContent?.trim() || normalized;
        labelInput.dataset.defaultLabel = baseLabel;
      }
      if (pill) {
        pill.dataset.colorKey = normalized;
        const baseLabel = pill.dataset.baseLabel || pill.textContent.trim() || normalized;
        pill.dataset.baseLabel = baseLabel;
        pill.textContent = getEffectiveLabelForKey(lower, baseLabel);
      }
      const changeBtn = itemEl.querySelector('[data-action="pick-yarn"]');
      if (changeBtn) {
        changeBtn.dataset.colorKey = normalized;
        changeBtn.dataset.colorLabel = getEffectiveLabelForKey(lower, normalized);
      }
      const metaEl = itemEl.querySelector('[data-yarn-meta-for]');
      if (metaEl) {
        metaEl.dataset.yarnMetaFor = normalized;
      }
    });
  }

  function buildResolvedPaletteMap(savedPalette) {
    const resolvedByLower = new Map();

    document.querySelectorAll('.palette-color-input:not(:disabled)').forEach(picker => {
      const colorKey = normalizeRowColorKey(picker.dataset.colorKey);
      if (!colorKey) return;
      const defaultBg = resolveDefaultShade(colorKey, picker.dataset.defaultBg || picker.value);
      resolvedByLower.set(colorKey.toLowerCase(), defaultBg);
    });

    const normalizedSaved = new Map();
    Object.entries(savedPalette || {}).forEach(([rawKey, shades]) => {
      const colorKey = normalizeRowColorKey(rawKey);
      const lower = colorKey.toLowerCase();
      const rawBg = typeof shades === 'string' ? shades : shades?.bg;
      const bg = normalizeHex(rawBg);
      if (colorKey && bg) {
        normalizedSaved.set(lower, bg);
      }
    });

    normalizedSaved.forEach((bg, lower) => {
      if (activeKeySet.has(lower)) {
        resolvedByLower.set(lower, bg);
      }
    });

    return resolvedByLower;
  }

  function applyResolvedMapToDOM(resolvedByLower) {
    const styleCache = new Map();

    document.querySelectorAll('.color-pill[data-color-key]').forEach(pill => {
      const lower = normalizeRowColorKey(pill.dataset.colorKey).toLowerCase();
      const bgHex = resolvedByLower.get(lower);
      if (!bgHex) return;

      let styling = styleCache.get(bgHex);
      if (!styling) {
        styling = {
          bg: bgHex,
          text: getContrastTextHex(bgHex),
          border: getSwatchBorder(bgHex),
        };
        styleCache.set(bgHex, styling);
      }

      pill.style.backgroundColor = styling.bg;
      pill.style.color = styling.text;
      pill.style.border = styling.border;
    });

    document.querySelectorAll('.palette-color-input:not(:disabled)').forEach(picker => {
      const lower = normalizeRowColorKey(picker.dataset.colorKey).toLowerCase();
      const bgHex = resolvedByLower.get(lower);
      if (bgHex && picker.value.toLowerCase() !== bgHex.toLowerCase()) {
        picker.value = bgHex;
      }
    });
  }

  window.applyColorToPills = function (rawColorKey, bgHex) {
    const colorKey = normalizeRowColorKey(rawColorKey);
    const normBg = normalizeHex(bgHex);
    if (!colorKey || !normBg) return;

    const lower = colorKey.toLowerCase();
    const resolvedText = getContrastTextHex(normBg);
    const resolvedBorder = getSwatchBorder(normBg);

    document.querySelectorAll('.color-pill[data-color-key]').forEach(pill => {
      if (normalizeRowColorKey(pill.dataset.colorKey).toLowerCase() === lower) {
        pill.style.backgroundColor = normBg;
        pill.style.color = resolvedText;
        pill.style.border = resolvedBorder;
      }
    });

    const picker = Array.from(document.querySelectorAll('.palette-color-input')).find(
      el =>
        !el.disabled &&
        normalizeRowColorKey(el.dataset.colorKey).toLowerCase() === lower
    );
    if (picker && picker.value.toLowerCase() !== normBg) {
      picker.value = normBg;
    }
  };

  function applySavedPaletteToDOM() {
    patternColorIndex = null;
    activeKeySet = refreshActiveColorKeys();
    limitCustomizerToRowColors();
    const savedPalette = readSavedPalette();
    const resolvedMap = buildResolvedPaletteMap(savedPalette);
    applyResolvedMapToDOM(resolvedMap);
    applyLabelsToDOM();
    syncYarnMetaAndSupplies(savedPalette);
    document.dispatchEvent(
      new CustomEvent('pattern:palette-updated', { detail: { resolvedMap, savedPalette } })
    );
    refreshChartIfOpen();
  }

  window.updateMyColorLabel = function (rawColorKey, newLabel) {
    const lower = normalizeRowColorKey(rawColorKey).toLowerCase() || String(rawColorKey || '').trim().toLowerCase();
    if (!lower) return;

    const saved = readSavedLabels();
    const trimmed = String(newLabel ?? '').trim().slice(0, 32);
    if (trimmed) {
      saved[lower] = trimmed;
    } else {
      delete saved[lower];
    }
    writeSavedLabels(saved);
    applyLabelsToDOM();
    refreshChartIfOpen();
  };

  window.resetMyColorLabel = function (rawColorKey) {
    const lower = normalizeRowColorKey(rawColorKey).toLowerCase() || String(rawColorKey || '').trim().toLowerCase();
    if (!lower) return;

    const saved = readSavedLabels();
    delete saved[lower];
    writeSavedLabels(saved);
    applyLabelsToDOM();
    refreshChartIfOpen();
  };

  window.resetMyPaletteLabels = function () {
    safeRemoveItem(labelStorageKey);
    applyLabelsToDOM();
    refreshChartIfOpen();
  };

  window.applySavedColorLabelsToDom = applyLabelsToDOM;

  window.updateColorShade = function (rawColorKey, newBgHex) {
    const colorKey = normalizeRowColorKey(rawColorKey);
    const normBg = normalizeHex(newBgHex);
    if (!colorKey || !normBg || !activeKeySet.has(colorKey.toLowerCase())) return;

    const storageKey = getActivePaletteKey();
    const textHex = getContrastTextHex(normBg);
    window.applyColorToPills(colorKey, normBg);

    const saved = readSavedPalette(storageKey);
    saved[colorKey] = {
      bg: normBg,
      text: textHex,
      source: 'custom_hex',
      yarn_id: null,
      snapshot: null,
    };
    safeSetItem(storageKey, JSON.stringify(saved));
    syncYarnMetaAndSupplies(saved);
    refreshChartIfOpen();

    if (window.PatternSync?.scheduleSave) {
      window.PatternSync.scheduleSave(true);
    }
  };

  window.resetCustomPalette = function () {
    const storageKey = getActivePaletteKey();
    safeRemoveItem(storageKey);
    const defaultsMap = buildResolvedPaletteMap({});
    applyResolvedMapToDOM(defaultsMap);
    applyLabelsToDOM();
    syncYarnMetaAndSupplies({});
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
    applySavedColorLabelsToDom: applyLabelsToDOM,
    migrateOverrides: migratePaletteOverrides,
    getSavedOverrides: () => readSavedPalette(),
    getSavedLabels: () => readSavedLabels(),
    getEffectiveLabel: (rawKey, fallbackLabel = '') => {
      const key = normalizeRowColorKey(rawKey);
      return getEffectiveLabelForKey(key.toLowerCase(), fallbackLabel || key);
    },
    syncAdminColorDefaults(colorOverrides, { clearMatchingLocalOverrides = false } = {}) {
      if (!colorOverrides || typeof colorOverrides !== 'object') return;

      const normalizedEntries = new Map();
      for (const [rawKey, entry] of Object.entries(colorOverrides)) {
        const key = normalizeRowColorKey(rawKey);
        const hex = normalizeHex(typeof entry === 'string' ? entry : (entry?.bg || entry?.hex));
        if (key && hex) {
          normalizedEntries.set(key.toLowerCase(), { key, hex });
        }
      }

      document.querySelectorAll('.color-pill[data-color-key]').forEach(pill => {
        const lower = normalizeRowColorKey(pill.dataset.colorKey).toLowerCase();
        const match = normalizedEntries.get(lower);
        if (!match) return;
        pill.dataset.defaultBg = match.hex;
        if (pill.dataset.defaultColor !== undefined) {
          pill.dataset.defaultColor = match.hex;
        }
      });

      document.querySelectorAll('.palette-color-input').forEach(picker => {
        const lower = normalizeRowColorKey(picker.dataset.colorKey).toLowerCase();
        const match = normalizedEntries.get(lower);
        if (!match) return;
        picker.dataset.defaultBg = match.hex;
      });

      document.querySelectorAll('dialog[open] [data-color-key], [data-admin-palette-panel] [data-color-key]').forEach(el => {
        const lower = normalizeRowColorKey(el.dataset.colorKey).toLowerCase();
        const match = normalizedEntries.get(lower);
        if (!match) return;

        if (el.matches('input[type="color"], input[data-hex-input], .admin-color-hex-input')) {
          el.value = match.hex;
        }
        if (el.classList.contains('color-pill')) {
          el.dataset.defaultBg = match.hex;
          el.style.backgroundColor = match.hex;
          el.style.color = getContrastTextHex(match.hex);
          el.style.border = getSwatchBorder(match.hex);
        }
      });

      if (clearMatchingLocalOverrides && normalizedEntries.size > 0) {
        const storageKey = getActivePaletteKey();
        const saved = readSavedPalette(storageKey);
        let changed = false;
        for (const k of Object.keys(saved)) {
          const lower = normalizeRowColorKey(k).toLowerCase();
          if (normalizedEntries.has(lower)) {
            delete saved[k];
            changed = true;
          }
        }
        if (changed) {
          if (Object.keys(saved).length > 0) {
            safeSetItem(storageKey, JSON.stringify(saved));
          } else {
            safeRemoveItem(storageKey);
          }
        }
      }

      applySavedPaletteToDOM();
    },
    importOverrides(rawOverrides, { version = 1 } = {}) {
      const migrated = migratePaletteOverrides(rawOverrides);
      const storageKey = getActivePaletteKey();

      if (Object.keys(migrated).length > 0) {
        safeSetItem(storageKey, JSON.stringify(migrated));
      } else if (version >= 2) {
        safeRemoveItem(storageKey);
      }

      applySavedPaletteToDOM();
      if (window.PatternSync?.scheduleSave) {
        window.PatternSync.scheduleSave(true);
      }
      return migrated;
    },
    getResolvedColor(rawKey, fallbackBg = '#e5e7eb') {
      const key = normalizeRowColorKey(rawKey);
      const saved = readSavedPalette();
      const matchedEntry = Object.entries(saved).find(
        ([k]) => normalizeRowColorKey(k).toLowerCase() === key.toLowerCase()
      );
      const entryVal = matchedEntry?.[1];
      const savedBg = normalizeHex(typeof entryVal === 'string' ? entryVal : entryVal?.bg);
      const bg = savedBg || resolveDefaultShade(key, fallbackBg);
      return {
        key,
        bg,
        text: getContrastTextHex(bg),
      };
    },
  };

  const YARN_API_BASE = '/apps/yarn/api';
  const YARN_PAGE_SIZE = 25;
  let activeYarnSlotKey = null;
  let yarnSearchTimer = null;
  let yarnSearchController = null;
  let yarnRequestSeq = 0;
  let yarnPage = 1;
  let yarnLastResults = [];

  function normalizeYarnApiItem(y) {
    const line = y?.yarn_line || {};
    const hex = normalizeHex(y?.hex_color || y?.hex) || '#e5e7eb';
    const colorway = y?.brand_color_name || y?.colorway || y?.name || 'Unknown';
    const brand = line.brand || y?.brand || 'Unknown Brand';
    const productLine = line.product_name || y?.line || null;
    const weight =
      line.weight_number && line.weight_name
        ? `${line.weight_number} - ${line.weight_name}`
        : (line.weight_name || y?.weight || null);

    return {
      id: y?.id ?? null,
      sku: y?.sku ?? null,
      brand,
      line: productLine,
      colorway,
      name: colorway,
      weight,
      hex,
      delta_e: typeof y?.delta_e === 'number' ? y.delta_e : null,
      skein_yards: line.yards_length ?? y?.skein_yards ?? null,
      skein_grams: line.net_weight_amount ?? y?.skein_grams ?? null,
    };
  }

  function renderYarnPage() {
    const resultsList = document.getElementById('yarn-results-list');
    if (!resultsList) return;

    const total = yarnLastResults.length;
    const totalPages = Math.max(1, Math.ceil(total / YARN_PAGE_SIZE));
    yarnPage = Math.min(Math.max(1, yarnPage), totalPages);

    const start = (yarnPage - 1) * YARN_PAGE_SIZE;
    const pageItems = yarnLastResults.slice(start, start + YARN_PAGE_SIZE);

    if (!pageItems.length) {
      resultsList.innerHTML = '<li style="color:#64748b; font-size:0.85rem;">No matching yarns found.</li>';
    } else {
      resultsList.innerHTML = '';
      pageItems.forEach(y => {
        const li = document.createElement('li');
        li.style.cssText =
          'display:flex; align-items:center; gap:0.65rem; padding:0.45rem 0.6rem; border:1px solid #e5e7eb; border-radius:8px; cursor:pointer;';
        const swatchHex = normalizeHex(y.hex) || '#e5e7eb';
        li.innerHTML = `
          <span style="width:28px; height:28px; border-radius:6px; border:1px solid rgba(0,0,0,0.12); flex-shrink:0; background:${swatchHex};"></span>
          <div style="min-width:0; line-height:1.25;">
            <strong style="font-size:0.88rem;">${escapeHtml(y.colorway || y.name || 'Unknown')}</strong><br />
            <small style="color:#64748b;">${escapeHtml(y.brand || '')}${y.line ? ' · ' + escapeHtml(y.line) : ''}${y.weight ? ' (' + escapeHtml(y.weight) + ')' : ''}</small>
          </div>
        `;
        li.addEventListener('click', () => applyYarnSelection(y));
        resultsList.appendChild(li);
      });
    }

    let pager = document.getElementById('yarn-results-pager');
    if (!pager) {
      pager = document.createElement('div');
      pager.id = 'yarn-results-pager';
      pager.style.cssText =
        'display:flex; align-items:center; justify-content:space-between; gap:0.5rem; margin-top:0.65rem; font-size:0.82rem; color:#475569;';
      resultsList.insertAdjacentElement('afterend', pager);
    }

    if (total <= YARN_PAGE_SIZE) {
      pager.style.display = 'none';
      return;
    }

    pager.style.display = 'flex';
    pager.innerHTML = `
      <button type="button" id="yarn-prev-page" ${yarnPage <= 1 ? 'disabled' : ''}
              style="padding:0.3rem 0.65rem; border:1px solid #cbd5e1; border-radius:6px; background:#fff; cursor:${yarnPage <= 1 ? 'not-allowed' : 'pointer'};">Prev</button>
      <span>Page ${yarnPage} of ${totalPages} (${total} yarns)</span>
      <button type="button" id="yarn-next-page" ${yarnPage >= totalPages ? 'disabled' : ''}
              style="padding:0.3rem 0.65rem; border:1px solid #cbd5e1; border-radius:6px; background:#fff; cursor:${yarnPage >= totalPages ? 'not-allowed' : 'pointer'};">Next</button>
    `;

    document.getElementById('yarn-prev-page')?.addEventListener('click', () => {
      if (yarnPage > 1) {
        yarnPage -= 1;
        renderYarnPage();
      }
    });
    document.getElementById('yarn-next-page')?.addEventListener('click', () => {
      if (yarnPage < totalPages) {
        yarnPage += 1;
        renderYarnPage();
      }
    });
  }

  function openYarnPicker(slotKey, slotLabel) {
    const normalizedKey = normalizeRowColorKey(slotKey) || slotKey;
    const modal = document.getElementById('yarn-picker-modal');
    const labelEl = document.getElementById('picker-slot-label');
    const searchInput = document.getElementById('yarn-search-input');
    const resultsList = document.getElementById('yarn-results-list');
    if (!modal) return;

    activeYarnSlotKey = normalizedKey;
    yarnPage = 1;
    yarnLastResults = [];
    if (labelEl) labelEl.textContent = getEffectiveLabelForKey(normalizedKey.toLowerCase(), slotLabel || normalizedKey);
    if (searchInput) searchInput.value = '';
    if (resultsList) resultsList.innerHTML = '';

    modal.showModal();
    fetchYarnResults();
  }
  window.openYarnPicker = openYarnPicker;

  async function fetchYarnResults({ matchHex = null } = {}) {
    const searchInput = document.getElementById('yarn-search-input');
    const weightFilter = document.getElementById('yarn-weight-filter');
    const resultsList = document.getElementById('yarn-results-list');
    if (!resultsList) return;

    const seq = ++yarnRequestSeq;
    if (yarnSearchController) yarnSearchController.abort();
    yarnSearchController = new AbortController();

    const rawQuery = searchInput ? searchInput.value.trim() : '';
    const params = new URLSearchParams();
    if (matchHex) {
      params.set('match_hex', matchHex);
    } else if (rawQuery) {
      params.set('q', rawQuery);
    }
    if (weightFilter && weightFilter.value) {
      params.set('weight', weightFilter.value);
    }

    resultsList.innerHTML = '<li style="color:#64748b; font-size:0.85rem;">Loading yarns...</li>';

    const existingPager = document.getElementById('yarn-results-pager');
    if (existingPager) existingPager.style.display = 'none';

    try {
      const res = await fetch(`${YARN_API_BASE}/search?${params.toString()}`, {
        signal: yarnSearchController.signal,
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (seq !== yarnRequestSeq) return;

      const rawYarns = Array.isArray(data)
        ? data
        : (data.results || data.items || data.yarns || data.data?.items || []);
      let yarns = rawYarns.map(normalizeYarnApiItem);

      if (matchHex) {
        const target = matchHex.toLowerCase();
        yarns = [...yarns].sort((a, b) => {
          const da = typeof a.delta_e === 'number' ? a.delta_e : colorDistanceSq(target, a.hex);
          const db = typeof b.delta_e === 'number' ? b.delta_e : colorDistanceSq(target, b.hex);
          return da - db;
        });
      }

      yarnLastResults = yarns;
      yarnPage = 1;
      renderYarnPage();
    } catch (err) {
      if (err?.name === 'AbortError') return;
      resultsList.innerHTML = '<li style="color:#b91c1c; font-size:0.85rem;">Could not load yarns from YarnAPI.</li>';
      console.error('YarnAPI search failed:', err);
    }
  }

  function applyYarnSelection(rawYarn) {
    const yarn = normalizeYarnApiItem(rawYarn);
    if (!activeYarnSlotKey || !yarn) return;
    const slotKey = activeYarnSlotKey;
    const hex = normalizeHex(yarn.hex) || '#e5e7eb';
    const textHex = getContrastTextHex(hex);
    const snapshot = {
      brand: yarn.brand || 'Unknown Brand',
      line: yarn.line || null,
      colorway: yarn.colorway || yarn.name || 'Unknown',
      weight: yarn.weight || null,
      skein_yards: yarn.skein_yards ?? null,
      skein_grams: yarn.skein_grams ?? null,
    };

    window.applyColorToPills(slotKey, hex);

    const storageKey = getActivePaletteKey();
    const saved = readSavedPalette(storageKey);
    saved[slotKey] = {
      bg: hex,
      text: textHex,
      source: 'yarn_api',
      yarn_id: yarn.id ?? null,
      snapshot,
    };
    safeSetItem(storageKey, JSON.stringify(saved));

    syncYarnMetaAndSupplies(saved);
    refreshChartIfOpen();

    if (window.PatternSync?.scheduleSave) {
      window.PatternSync.scheduleSave(true);
    }

    const modal = document.getElementById('yarn-picker-modal');
    if (modal && modal.open) modal.close();
  }

  const YARN_PALETTES_ENDPOINT = '/apps/yarn/api/palettes/saved';
  let loadedSavedPalettes = [];
  let activeImportPalette = null;
  let paletteSearchTimer = null;

  function disablePinnedPalettesComingSoon() {
    const checkbox = document.getElementById('pinned-palettes-only');
    if (!checkbox) return;

    checkbox.checked = false;
    checkbox.disabled = true;
    checkbox.setAttribute('aria-disabled', 'true');
    checkbox.style.cursor = 'not-allowed';

    const label = checkbox.closest('label') || checkbox.parentElement;
    if (label) {
      label.style.opacity = '0.55';
      label.style.cursor = 'not-allowed';
      label.style.color = '#64748b';
      label.title = 'Pinned palettes coming soon';

      if (!label.querySelector('[data-pinned-coming-soon]')) {
        const badge = document.createElement('small');
        badge.setAttribute('data-pinned-coming-soon', '1');
        badge.textContent = 'coming soon';
        badge.style.cssText =
          'margin-left:0.35rem; font-size:0.72rem; padding:0.05rem 0.35rem; border-radius:999px; background:#f1f5f9; color:#475569; border:1px solid #cbd5e1;';
        label.appendChild(badge);
      }
    }
  }

  function hexToRgbTuple(hex) {
    const rgb = parseRgbFromColor(hex);
    return rgb ? [rgb.r, rgb.g, rgb.b] : [229, 231, 235];
  }

  function colorDistanceSq(hexA, hexB) {
    const [r1, g1, b1] = hexToRgbTuple(hexA);
    const [r2, g2, b2] = hexToRgbTuple(hexB);
    return (r1 - r2) ** 2 + (g1 - g2) ** 2 + (b1 - b2) ** 2;
  }

  function getPatternPaletteSlots() {
    const slots = [];
    const seen = new Set();

    document.querySelectorAll('#palette-editor-details .palette-item').forEach(itemEl => {
      if (itemEl.style.display === 'none') return;
      const picker = itemEl.querySelector('.palette-color-input:not(:disabled)');
      const pill = itemEl.querySelector('.color-pill');
      const key = normalizeRowColorKey(picker?.dataset.colorKey || pill?.dataset.colorKey || '');
      const lower = key.toLowerCase();
      if (!key || seen.has(lower)) return;
      seen.add(lower);

      const resolved = window.PatternPalette.getResolvedColor(key, picker?.value || '#e5e7eb');
      const baseLabel = pill?.dataset?.baseLabel || pill?.textContent?.trim() || key;
      slots.push({
        key,
        lower,
        label: getEffectiveLabelForKey(lower, baseLabel),
        currentHex: resolved.bg,
      });
    });

    return slots;
  }

  function showImportStep(stepNum) {
    const step1 = document.getElementById('palette-import-step-1');
    const step2 = document.getElementById('palette-import-step-2');
    const title = document.getElementById('palette-import-title');
    if (step1) step1.hidden = stepNum !== 1;
    if (step2) step2.hidden = stepNum !== 2;
    if (title) {
      title.textContent = stepNum === 1
        ? 'Import Palette from Yarn API'
        : 'Map Colors to Pattern Slots';
    }
  }

  function openPaletteImportModal() {
    if (!canUseYarnApiImport()) return;
    const modal = document.getElementById('palette-import-modal');
    if (!modal) return;
    disablePinnedPalettesComingSoon();
    activeImportPalette = null;
    showImportStep(1);
    modal.showModal();
    fetchSavedYarnPalettes();
  }
  window.openPaletteImportModal = openPaletteImportModal;

  async function fetchSavedYarnPalettes() {
    if (!canUseYarnApiImport()) return;
    disablePinnedPalettesComingSoon();
    const listEl = document.getElementById('saved-palettes-list');
    const query = (document.getElementById('saved-palette-search')?.value || '').trim().toLowerCase();
    const pinnedOnly = false;
    if (!listEl) return;

    const scope = 'all';
    listEl.innerHTML = '<p style="color:#64748b; font-size:0.85rem; margin:0;">Loading palettes...</p>';

    try {
      const params = new URLSearchParams({ scope });
      if (query) params.set('q', query);

      const res = await fetch(`${YARN_PALETTES_ENDPOINT}?${params.toString()}`, {
        credentials: 'same-origin',
        headers: { Accept: 'application/json' },
      });
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        throw new Error(errBody.detail || `HTTP ${res.status}`);
      }
      const data = await res.json();
      loadedSavedPalettes = Array.isArray(data) ? data : (data.items || data.palettes || []);

      const requiredCount = getPatternPaletteSlots().length;
      const filtered = loadedSavedPalettes.filter(p => {
        const swatches = p.swatches || p.colors || p.items || [];
        if (swatches.length < requiredCount) return false;
        if (pinnedOnly && p.is_pinned === false) return false;
        if (!query) return true;
        const hay = `${p.name || p.title || ''} ${swatches.map(s => s.colorway || s.brand || s.brand_color_name || '').join(' ')}`.toLowerCase();
        return hay.includes(query);
      });

      if (!filtered.length) {
        listEl.innerHTML = `<p style="color:#64748b; font-size:0.85rem; margin:0;">No palettes found with at least ${requiredCount} colors.</p>`;
        return;
      }

      listEl.innerHTML = '';
      filtered.forEach(palette => {
        const swatches = palette.swatches || palette.colors || palette.items || [];
        const card = document.createElement('button');
        card.type = 'button';
        card.style.cssText =
          'display:flex; justify-content:space-between; align-items:center; gap:0.75rem; width:100%; text-align:left; padding:0.65rem 0.8rem; border:1px solid #e5e7eb; border-radius:10px; background:#fff; cursor:pointer;';

        const swatchStrip = swatches
          .slice(0, 10)
          .map(s => {
            const swatchHex = normalizeHex(s.hex || s.hex_color) || '#e5e7eb';
            return `<span style="width:20px; height:20px; border-radius:4px; border:1px solid rgba(0,0,0,0.14); display:inline-block; background:${swatchHex};"></span>`;
          })
          .join('');

        const metaBits = [`${swatches.length} colors`];
        if (palette.is_mine) metaBits.push('Mine');

        card.innerHTML = `
          <div>
            <strong style="font-size:0.9rem;">${escapeHtml(palette.name || palette.title || 'Untitled Palette')}</strong>
            <div style="font-size:0.78rem; color:#64748b;">${metaBits.join(' · ')}</div>
          </div>
          <div style="display:flex; gap:0.25rem; flex-wrap:wrap; justify-content:flex-end;">${swatchStrip}</div>
        `;
        card.addEventListener('click', () => enterPaletteMappingStep(palette));
        listEl.appendChild(card);
      });
    } catch (err) {
      const detail = err?.message ? ` (${escapeHtml(err.message)})` : '';
      listEl.innerHTML = `<p style="color:#b91c1c; font-size:0.85rem; margin:0;">Could not load palettes from Yarn API${detail}.</p>`;
      console.error('Failed to fetch YarnAPI palettes:', err);
    }
  }

  function enterPaletteMappingStep(palette) {
    activeImportPalette = palette;
    const swatches = palette.swatches || palette.colors || palette.items || [];
    const slots = getPatternPaletteSlots();

    const nameEl = document.getElementById('import-selected-palette-name');
    const swatchCountEl = document.getElementById('import-swatch-count');
    const slotCountEl = document.getElementById('pattern-slot-count');
    const rowsEl = document.getElementById('palette-mapping-rows');
    if (!rowsEl) return;

    if (nameEl) nameEl.textContent = palette.name || palette.title || 'Untitled Palette';
    if (swatchCountEl) swatchCountEl.textContent = String(swatches.length);
    if (slotCountEl) slotCountEl.textContent = String(slots.length);

    rowsEl.innerHTML = '';

    slots.forEach((slot, idx) => {
      const defaultSwatchIdx = idx < swatches.length ? idx : -1;

      const row = document.createElement('div');
      row.className = 'palette-mapping-row';
      row.dataset.slotKey = slot.key;
      row.style.cssText =
        'display:grid; grid-template-columns:120px 26px 1fr 26px; align-items:center; gap:0.5rem; padding:0.45rem 0.6rem; border:1px solid #e5e7eb; border-radius:8px;';

      const optionsHtml = [
        '<option value="__keep__">Keep current color</option>',
        ...swatches.map((s, i) => {
          const label = `${s.brand ? s.brand + ' — ' : ''}${s.colorway || s.brand_color_name || s.name || s.hex || s.hex_color || 'Swatch'}`;
          const selected = i === defaultSwatchIdx ? ' selected' : '';
          return `<option value="${i}"${selected}>${escapeHtml(label)}</option>`;
        }),
      ].join('');

      const initialHex = defaultSwatchIdx >= 0
        ? (normalizeHex(swatches[defaultSwatchIdx].hex || swatches[defaultSwatchIdx].hex_color) || slot.currentHex)
        : slot.currentHex;

      row.innerHTML = `
        <strong style="font-size:0.85rem; overflow:hidden; text-overflow:ellipsis; white-space:nowrap;">${escapeHtml(slot.label)}</strong>
        <span class="mapping-from-swatch" title="Current slot color"
              style="width:22px; height:22px; border-radius:5px; border:1px solid rgba(0,0,0,0.16); background:${slot.currentHex};"></span>
        <select class="mapping-swatch-select" style="padding:0.35rem; font-size:0.84rem; min-width:0;">${optionsHtml}</select>
        <span class="mapping-to-swatch" title="Mapped yarn color"
              style="width:22px; height:22px; border-radius:5px; border:1px solid rgba(0,0,0,0.16); background:${initialHex};"></span>
      `;

      const selectEl = row.querySelector('.mapping-swatch-select');
      const toSwatchEl = row.querySelector('.mapping-to-swatch');
      selectEl.addEventListener('change', () => {
        if (selectEl.value === '__keep__') {
          toSwatchEl.style.background = slot.currentHex;
          return;
        }
        const chosen = swatches[Number(selectEl.value)];
        toSwatchEl.style.background = normalizeHex(chosen?.hex || chosen?.hex_color) || slot.currentHex;
      });

      rowsEl.appendChild(row);
    });

    showImportStep(2);
  }

  function getSwatchDeltaE(swatch, expectedHex) {
    const raw = swatch?.delta_e_2000 ?? swatch?.deltaE2000;
    if (raw === null || raw === undefined || raw === '') return null;
    const num = typeof raw === 'number' ? raw : Number(raw);
    if (!Number.isFinite(num)) return null;

    const rankedFor = (swatch?.ranked_for_hex || '').toLowerCase();
    const current = (expectedHex || '').toLowerCase();
    if (rankedFor && current && rankedFor !== current) {
      return null;
    }
    return num;
  }

  function autoMatchNearestSwatches() {
    if (!activeImportPalette) return;
    const swatches = activeImportPalette.swatches || activeImportPalette.colors || activeImportPalette.items || [];
    if (!swatches.length) return;

    const slotsByLower = new Map(
      getPatternPaletteSlots().map(slot => [slot.lower, slot])
    );
    const usedIndices = new Set();

    document.querySelectorAll('#palette-mapping-rows .palette-mapping-row').forEach(row => {
      const slotKey = normalizeRowColorKey(row.dataset.slotKey);
      const slot = slotsByLower.get(slotKey.toLowerCase());
      const selectEl = row.querySelector('.mapping-swatch-select');
      const toSwatchEl = row.querySelector('.mapping-to-swatch');
      if (!slot || !selectEl) return;

      let bestIdx = -1;
      let bestScore = Infinity;

      swatches.forEach((s, i) => {
        if (usedIndices.has(i) && swatches.length >= slotsByLower.size) return;

        const serverDeltaE = getSwatchDeltaE(s, slot.currentHex);
        const score = serverDeltaE !== null
          ? serverDeltaE
          : colorDistanceSq(slot.currentHex, s.hex || s.hex_color || '#e5e7eb');

        if (score < bestScore) {
          bestScore = score;
          bestIdx = i;
        }
      });

      if (bestIdx >= 0) {
        usedIndices.add(bestIdx);
        selectEl.value = String(bestIdx);
        if (toSwatchEl) {
          toSwatchEl.style.background = normalizeHex(swatches[bestIdx].hex || swatches[bestIdx].hex_color) || slot.currentHex;
        }
      }
    });
  }

  function applyImportedPaletteMapping() {
    if (!activeImportPalette) return;
    const swatches = activeImportPalette.swatches || activeImportPalette.colors || activeImportPalette.items || [];
    const existing = readSavedPalette();
    const nextOverrides = { ...existing };

    document.querySelectorAll('#palette-mapping-rows .palette-mapping-row').forEach(row => {
      const slotKey = row.dataset.slotKey;
      const selectEl = row.querySelector('.mapping-swatch-select');
      if (!slotKey || !selectEl || selectEl.value === '__keep__') return;

      const yarn = swatches[Number(selectEl.value)];
      if (!yarn) return;

      const hex = normalizeHex(yarn.hex || yarn.hex_color) || '#e5e7eb';
      nextOverrides[slotKey] = {
        bg: hex,
        text: getContrastTextHex(hex),
        source: 'yarn_api',
        yarn_id: yarn.id ?? yarn.yarn_id ?? yarn.colorway_id ?? null,
        snapshot: {
          brand: yarn.brand || activeImportPalette.name || activeImportPalette.title || 'YarnAPI',
          line: yarn.line ?? yarn.product_name ?? null,
          colorway: yarn.colorway || yarn.brand_color_name || yarn.name || 'Mapped Shade',
          weight: yarn.weight ?? null,
          skein_yards: yarn.skein_yards ?? null,
          skein_grams: yarn.skein_grams ?? null,
        },
      };
    });

    window.PatternPalette.importOverrides(nextOverrides, { version: 2 });

    const modal = document.getElementById('palette-import-modal');
    if (modal && modal.open) modal.close();
  }

  document.addEventListener('DOMContentLoaded', () => {
    disablePinnedPalettesComingSoon();

    const modal = document.getElementById('yarn-picker-modal');
    const closeBtn = document.getElementById('close-yarn-modal');
    const searchInput = document.getElementById('yarn-search-input');
    const weightFilter = document.getElementById('yarn-weight-filter');
    const matchBtn = document.getElementById('find-match-btn');

    if (closeBtn && modal) {
      closeBtn.addEventListener('click', () => modal.close());
    }
    if (searchInput) {
      searchInput.addEventListener('input', () => {
        clearTimeout(yarnSearchTimer);
        yarnPage = 1;
        yarnSearchTimer = setTimeout(() => fetchYarnResults(), 200);
      });
    }
    if (weightFilter) {
      weightFilter.addEventListener('change', () => {
        yarnPage = 1;
        fetchYarnResults();
      });
    }
    if (matchBtn) {
      matchBtn.addEventListener('click', () => {
        if (!activeYarnSlotKey) return;
        yarnPage = 1;
        const input = Array.from(document.querySelectorAll('.palette-color-input')).find(
          el => !el.disabled && normalizeRowColorKey(el.dataset.colorKey).toLowerCase() === activeYarnSlotKey.toLowerCase()
        );
        if (input && input.value) fetchYarnResults({ matchHex: input.value });
      });
    }

    const importModal = document.getElementById('palette-import-modal');
    document.getElementById('close-palette-import-modal')?.addEventListener('click', () => importModal?.close());
    document.getElementById('cancel-palette-import-btn')?.addEventListener('click', () => importModal?.close());
    document.getElementById('palette-import-back-btn')?.addEventListener('click', () => showImportStep(1));
    document.getElementById('palette-import-automatch-btn')?.addEventListener('click', autoMatchNearestSwatches);
    document.getElementById('apply-palette-mapping-btn')?.addEventListener('click', applyImportedPaletteMapping);
    document.getElementById('saved-palette-search')?.addEventListener('input', () => {
      clearTimeout(paletteSearchTimer);
      paletteSearchTimer = setTimeout(fetchSavedYarnPalettes, 200);
    });

    applySavedPaletteToDOM();
  });

  document.addEventListener('pattern:admin-palette-updated', (event) => {
    const overrides = event.detail?.colorOverrides || event.detail?.color_overrides;
    if (overrides && window.PatternPalette?.syncAdminColorDefaults) {
      window.PatternPalette.syncAdminColorDefaults(overrides, {
        clearMatchingLocalOverrides: false,
      });
    }
  });

  applySavedPaletteToDOM();
  window.addEventListener('pattern:hydrated', applySavedPaletteToDOM);
})();
