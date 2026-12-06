(function () {
  let chartRowMatrix = [];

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
            const count = parseInt(node.textContent.trim(), 10) || 1;
            const bg = getComputedStyle(node).backgroundColor || '#e5e7eb';
            const label = node.textContent.trim();
            for (let i = 0; i < count; i++) cells.push({ bg, label });
          } else if (node.classList.contains('repeat-group')) {
            const match = node.textContent.match(/×\s*(\d+)/);
            const times = match ? parseInt(match[1], 10) : 1;
            const innerPills = Array.from(node.querySelectorAll('.color-pill'));
            for (let t = 0; t < times; t++) {
              innerPills.forEach(pill => {
                const count = parseInt(pill.textContent.trim(), 10) || 1;
                const bg = getComputedStyle(pill).backgroundColor || '#e5e7eb';
                const label = pill.textContent.trim();
                for (let i = 0; i < count; i++) cells.push({ bg, label });
              });
            }
          }
        });

        if (cells.length > 0) {
          matrix.push({ sectionEl, sectionName, rowNum, rowLabel, cells });
        }
      });
    });
    return matrix;
  }

  window.renderTapestryChart = function () {
    const canvas = document.getElementById('tapestry-chart-canvas');
    if (!canvas) return;

    chartRowMatrix = parseRowsForChart();
    if (chartRowMatrix.length === 0) return;

    const cellSize = parseInt(document.getElementById('chart-zoom-select')?.value || '3', 10);
    const showGrid = document.getElementById('chart-gridlines')?.checked ?? true;
    const maxCols = Math.max(...chartRowMatrix.map(r => r.cells.length));
    const numRows = chartRowMatrix.length;

    canvas.width = maxCols * cellSize;
    canvas.height = numRows * cellSize;
    canvas.dataset.cellSize = String(cellSize);

    const ctx = canvas.getContext('2d');
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    chartRowMatrix.forEach((rowData, rIdx) => {
      const y = (numRows - 1 - rIdx) * cellSize;
      rowData.cells.forEach((cell, cIdx) => {
        ctx.fillStyle = cell.bg;
        ctx.fillRect(cIdx * cellSize, y, cellSize, cellSize);
      });
    });

    if (showGrid && cellSize >= 3) {
      ctx.strokeStyle = 'rgba(15, 23, 42, 0.14)';
      ctx.lineWidth = 0.5;
      ctx.beginPath();
      for (let c = 0; c <= maxCols; c++) {
        ctx.moveTo(c * cellSize, 0);
        ctx.lineTo(c * cellSize, canvas.height);
      }
      for (let r = 0; r <= numRows; r++) {
        ctx.moveTo(0, r * cellSize);
        ctx.lineTo(canvas.width, r * cellSize);
      }
      ctx.stroke();
    }
  };

  const chartCanvasEl = document.getElementById('tapestry-chart-canvas');
  if (chartCanvasEl) {
    chartCanvasEl.addEventListener('mousemove', (e) => {
      const rect = chartCanvasEl.getBoundingClientRect();
      const cellSize = parseInt(chartCanvasEl.dataset.cellSize || '3', 10);
      const col = Math.floor((e.clientX - rect.left) / cellSize);
      const visualRow = Math.floor((e.clientY - rect.top) / cellSize);
      const rIdx = chartRowMatrix.length - 1 - visualRow;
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
      const rect = chartCanvasEl.getBoundingClientRect();
      const cellSize = parseInt(chartCanvasEl.dataset.cellSize || '3', 10);
      const visualRow = Math.floor((e.clientY - rect.top) / cellSize);
      const rIdx = chartRowMatrix.length - 1 - visualRow;
      const rowData = chartRowMatrix[rIdx];
      if (!rowData) return;

      const jumpInput = rowData.sectionEl.querySelector('.jump-row-input');
      if (jumpInput && window.jumpToRow) {
        jumpInput.value = String(rowData.rowNum);
        window.jumpToRow(rowData.sectionEl);
      }
    });
  }
})();
