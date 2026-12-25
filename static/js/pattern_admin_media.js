(() => {
  let activeGalleryTarget = "profile";

  function getPatternId() {
    const appEl = document.getElementById("pattern-app") || document.body;
    return (appEl?.dataset?.patternId || window.PATTERN_ID || "").trim();
  }

  function mediaEndpoint(patternId, target) {
    return target === "profile"
      ? `/api/admin/patterns/${patternId}/profile-photo`
      : `/api/admin/patterns/${patternId}/gallery-photos`;
  }

  async function uploadOriginalPatternPdf(inputEl) {
    const file = inputEl?.files?.[0];
    if (!file) return;

    const formEl = inputEl.closest("form");
    const labelEl = formEl?.querySelector(".upload-pdf-label");
    const statusEl = document.getElementById("upload-original-pdf-status");
    const prevLabel = labelEl ? labelEl.textContent : "Upload Original PDF";

    if (labelEl) labelEl.textContent = "Uploading PDF...";
    if (statusEl) statusEl.textContent = "";

    try {
      const resp = await fetch(formEl.action, {
        method: "POST",
        body: new FormData(formEl),
        credentials: "same-origin",
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.detail || `Upload failed (${resp.status})`);
      }
      if (statusEl) statusEl.textContent = "Uploaded to R2.";
      window.location.reload();
    } catch (err) {
      if (statusEl) statusEl.textContent = err.message || "Upload failed.";
      if (labelEl) labelEl.textContent = prevLabel;
    } finally {
      inputEl.value = "";
    }
  }

  async function uploadPatternMedia(target) {
    const patternId = getPatternId();
    if (!patternId) return;
    const inputId = target === "profile" ? "profile-photo-file" : "gallery-photo-file";
    const fileInput = document.getElementById(inputId);
    const file = fileInput?.files?.[0];
    if (!file) return;

    const formData = new FormData();
    formData.append("file", file);

    try {
      const resp = await fetch(mediaEndpoint(patternId, target), {
        method: "POST",
        body: formData,
        credentials: "same-origin",
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        alert(err.detail || "Failed to upload photo.");
        return;
      }
      window.location.reload();
    } catch {
      alert("Network error while uploading photo.");
    } finally {
      fileInput.value = "";
    }
  }

  async function openCustomerGalleryPicker(target) {
    const patternId = getPatternId();
    if (!patternId) return;
    activeGalleryTarget = target;
    const modal = document.getElementById("customer-gallery-modal");
    const titleEl = document.getElementById("gallery-picker-title");
    const gridEl = document.getElementById("gallery-picker-grid");
    if (!modal || !titleEl || !gridEl) return;

    titleEl.textContent = target === "profile"
      ? "Set Profile Photo from Customer Gallery"
      : "Add Photo from Customer Gallery";
    gridEl.innerHTML = '<p class="meta">Loading customer photos...</p>';
    modal.style.display = "flex";

    try {
      const resp = await fetch(`/api/admin/patterns/${patternId}/gallery-candidates?scope=all`, {
        credentials: "same-origin",
      });
      if (!resp.ok) {
        gridEl.innerHTML = '<p class="meta">Could not load customer gallery photos.</p>';
        return;
      }

      const photos = await resp.json();
      if (!photos.length) {
        gridEl.innerHTML = '<p class="meta">No customer photos uploaded for this pattern yet.</p>';
        return;
      }

      gridEl.innerHTML = "";
      photos.forEach((photo) => {
        const card = document.createElement("div");
        card.style.cssText = "border:1px solid #e5e7eb; border-radius:8px; padding:0.5rem; display:flex; flex-direction:column; gap:0.4rem;";

        const img = document.createElement("img");
        img.src = photo.image_url;
        img.alt = photo.caption || "Customer photo";
        img.style.cssText = "width:100%; height:110px; object-fit:cover; border-radius:6px;";

        const meta = document.createElement("div");
        meta.style.cssText = "font-size:0.75rem; color:#4b5563; line-height:1.3;";
        const who = photo.uploader_email ? `${photo.author_label} (${photo.uploader_email})` : photo.author_label;
        meta.textContent = `${who}${photo.row_number ? ` · Row ${photo.row_number}` : ""}`;

        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "toolbar-btn";
        btn.textContent = target === "profile" ? "Use as Profile" : "Add Photo";
        btn.onclick = () => selectCustomerGalleryPhoto(photo.storage_key);

        card.append(img, meta, btn);
        gridEl.appendChild(card);
      });
    } catch {
      gridEl.innerHTML = '<p class="meta">Network error loading customer gallery photos.</p>';
    }
  }

  function closeCustomerGalleryPicker() {
    const modal = document.getElementById("customer-gallery-modal");
    if (modal) modal.style.display = "none";
  }

  async function selectCustomerGalleryPhoto(storageKey) {
    const patternId = getPatternId();
    if (!patternId) return;
    const formData = new FormData();
    formData.append("storage_key", storageKey);

    try {
      const resp = await fetch(mediaEndpoint(patternId, activeGalleryTarget), {
        method: "POST",
        body: formData,
        credentials: "same-origin",
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        alert(err.detail || "Could not apply selected photo.");
        return;
      }
      closeCustomerGalleryPicker();
      window.location.reload();
    } catch {
      alert("Network error while applying selected photo.");
    }
  }

  async function removeGalleryPhoto(storageKey) {
    const patternId = getPatternId();
    if (!patternId) return;
    if (!confirm("Remove this photo from the pattern gallery strip?")) return;
    try {
      const resp = await fetch(`/api/admin/patterns/${patternId}/gallery-photos`, {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ storage_key: storageKey }),
        credentials: "same-origin",
      });
      if (resp.ok) {
        window.location.reload();
      }
    } catch {
      alert("Network error while removing photo.");
    }
  }

  window.uploadOriginalPatternPdf = uploadOriginalPatternPdf;
  window.uploadPatternMedia = uploadPatternMedia;
  window.openCustomerGalleryPicker = openCustomerGalleryPicker;
  window.closeCustomerGalleryPicker = closeCustomerGalleryPicker;
  window.selectCustomerGalleryPhoto = selectCustomerGalleryPhoto;
  window.removeGalleryPhoto = removeGalleryPhoto;
})();
