function syncPhotoRowInputState() {
  const kindEl = document.getElementById("progress-photo-kind");
  const rowEl = document.getElementById("progress-photo-row");
  if (!kindEl || !rowEl) return;
  const isFinished = kindEl.value === "finished";
  rowEl.disabled = isFinished;
  if (isFinished) {
    rowEl.value = "";
    rowEl.placeholder = "N/A for Finished Object";
  } else {
    rowEl.placeholder = "e.g. 42";
  }
}

document.addEventListener("DOMContentLoaded", syncPhotoRowInputState);
