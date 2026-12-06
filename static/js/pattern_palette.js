(function () {
  const patternId = document.getElementById('pattern-app')?.dataset.patternId || '';
  const paletteStorageKey = `pattern_palette:${patternId}`;

  function getContrastTextHex(hexColor) {
    const clean = hexColor.replace('#', '');
    if (clean.length !== 6) return '#111827';
    const r = parseInt(clean.slice(0, 2), 16);
    const g = parseInt(clean.slice(2, 4), 16);
    const b = parseInt(clean.slice(4, 6), 16);
    const yiq = (r * 299 + g * 587 + b * 114) / 1000;
    return yiq >= 150 ? '#111827' : '#ffffff';
  }

  function refreshChartIfOpen() {
    if (document.getElementById('chart-preview-details')?.open && window.renderTapestryChart) {
      window.renderTapestryChart();
    }
  }

  window.applyColorToPills = function (colorKey, bgHex, textHex) {
    if (!colorKey) return;
    const resolvedText = textHex || getContrastTextHex(bgHex);
    document.querySelectorAll(`.color-pill[data-color-key="${CSS.escape(colorKey)}"]`).forEach(pill => {
      pill.style.backgroundColor = bgHex;
      pill.style.color = resolvedText;
    });
    const picker = document.querySelector(`.palette-color-input[data-color-key="${CSS.escape(colorKey)}"]`);
    if (picker && picker.value.toLowerCase() !== bgHex.toLowerCase()) {
      picker.value = bgHex;
    }
  };

  window.updateColorShade = function (colorKey, newBgHex) {
    const textHex = getContrastTextHex(newBgHex);
    window.applyColorToPills(colorKey, newBgHex, textHex);

    const saved = JSON.parse(localStorage.getItem(paletteStorageKey) || '{}');
    saved[colorKey] = { bg: newBgHex, text: textHex };
    localStorage.setItem(paletteStorageKey, JSON.stringify(saved));
    refreshChartIfOpen();
  };

  window.resetCustomPalette = function () {
    localStorage.removeItem(paletteStorageKey);
    document.querySelectorAll('.palette-color-input').forEach(picker => {
      window.applyColorToPills(
        picker.dataset.colorKey,
        picker.dataset.defaultBg,
        picker.dataset.defaultText
      );
    });
    refreshChartIfOpen();
  };

  const savedPalette = JSON.parse(localStorage.getItem(paletteStorageKey) || '{}');
  Object.entries(savedPalette).forEach(([colorKey, shades]) => {
    if (shades && shades.bg) {
      window.applyColorToPills(colorKey, shades.bg, shades.text);
    }
  });
})();
