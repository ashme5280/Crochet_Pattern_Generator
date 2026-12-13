document.addEventListener("DOMContentLoaded", () => {
  const card = document.getElementById("progress-photos-card");
  if (!card) return;

  const patternId = card.dataset.patternId;
  const uploadForm = document.getElementById("progress-photo-upload-form");
  const fileInput = document.getElementById("progress-photo-file");
  const visibilitySelect = document.getElementById("progress-photo-visibility");
  const rowInput = document.getElementById("progress-photo-row");
  const captionInput = document.getElementById("progress-photo-caption");
  const submitBtn = document.getElementById("progress-photo-submit-btn");
  const privacyHint = document.getElementById("progress-photo-privacy-hint");
  const statusEl = document.getElementById("progress-photo-status");
  const myGrid = document.getElementById("my-progress-photos-grid");
  const communityGrid = document.getElementById("pattern-community-photos-grid");
  const communityCountEl = document.getElementById("community-photo-count");

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (ch) => ({
      "&": "&amp;",
      "<": "&lt;",
      ">": "&gt;",
      '"': "&quot;",
      "'": "&#39;",
    }[ch]));
  }

  function setStatus(message, isError = false) {
    if (!statusEl) return;
    statusEl.textContent = message;
    statusEl.style.color = isError ? "#b91c1c" : "#065f46";
  }

  visibilitySelect?.addEventListener("change", () => {
    if (!privacyHint) return;
    if (visibilitySelect.value === "public") {
      privacyHint.textContent =
        "Community photos stay hidden from other members until approved by an admin. EXIF/GPS metadata is stripped on upload.";
    } else {
      privacyHint.textContent =
        "Private photos are visible only to your account. EXIF/GPS camera metadata is automatically stripped on upload.";
    }
  });

  function renderStatusBadge(photo) {
    if (photo.visibility === "private") {
      return `<span style="background:#f3f4f6;color:#374151;padding:0.15rem 0.45rem;border-radius:999px;font-size:0.72rem;font-weight:600;">Private</span>`;
    }
    if (photo.moderation_status === "approved") {
      return `<span style="background:#d1fae5;color:#065f46;padding:0.15rem 0.45rem;border-radius:999px;font-size:0.72rem;font-weight:600;">Shared &bull; Approved</span>`;
    }
    if (photo.moderation_status === "rejected") {
      return `<span style="background:#fee2e2;color:#991b1b;padding:0.15rem 0.45rem;border-radius:999px;font-size:0.72rem;font-weight:600;">Not Approved</span>`;
    }
    return `<span style="background:#fef3c7;color:#92400e;padding:0.15rem 0.45rem;border-radius:999px;font-size:0.72rem;font-weight:600;">Pending Admin Approval</span>`;
  }

  function renderMyPhotos(photos) {
    if (!myGrid) return;
    if (!Array.isArray(photos) || photos.length === 0) {
      myGrid.innerHTML = `<p style="margin:0;font-size:0.85rem;color:#6b7280;grid-column:1/-1;">You haven't uploaded any progress photos for this pattern yet.</p>`;
      return;
    }

    myGrid.innerHTML = photos
      .map((photo) => {
        const nextVisibility = photo.visibility === "private" ? "public" : "private";
        const toggleLabel =
          photo.visibility === "private" ? "Share to Community" : "Make Private";
        const rowBadge = photo.row_number
          ? `<span style="font-size:0.75rem;color:#4b5563;">Row ${escapeHtml(photo.row_number)}</span>`
          : "";
        const rejectionNote =
          photo.moderation_status === "rejected" && photo.rejection_reason
            ? `<p style="margin:0.3rem 0 0;font-size:0.75rem;color:#991b1b;">Reason: ${escapeHtml(photo.rejection_reason)}</p>`
            : "";

        return `
          <div data-photo-id="${escapeHtml(photo.id)}"
               style="border:1px solid #e5e7eb;border-radius:8px;overflow:hidden;background:#fff;display:flex;flex-direction:column;">
            <a href="${escapeHtml(photo.image_url)}" target="_blank" rel="noopener" style="display:block;background:#f3f4f6;">
              <img src="${escapeHtml(photo.image_url)}"
                   alt="${escapeHtml(photo.caption || "Crochet progress photo")}"
                   loading="lazy"
                   style="width:100%;height:170px;object-fit:cover;display:block;" />
            </a>
            <div style="padding:0.6rem;display:flex;flex-direction:column;gap:0.35rem;flex:1;">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:0.35rem;flex-wrap:wrap;">
                ${renderStatusBadge(photo)}
                ${rowBadge}
              </div>
              ${photo.caption ? `<p style="margin:0;font-size:0.82rem;color:#1f2937;">${escapeHtml(photo.caption)}</p>` : ""}
              ${rejectionNote}
              <div style="margin-top:auto;padding-top:0.45rem;display:flex;gap:0.4rem;flex-wrap:wrap;">
                <button type="button"
                        class="toolbar-btn secondary js-toggle-photo-vis"
                        data-photo-id="${escapeHtml(photo.id)}"
                        data-next-visibility="${nextVisibility}"
                        style="font-size:0.74rem;padding:0.2rem 0.45rem;">
                  ${toggleLabel}
                </button>
                <button type="button"
                        class="toolbar-btn secondary js-delete-photo"
                        data-photo-id="${escapeHtml(photo.id)}"
                        style="font-size:0.74rem;padding:0.2rem 0.45rem;color:#991b1b;">
                  Delete
                </button>
              </div>
            </div>
          </div>
        `;
      })
      .join("");
  }

  function renderCommunityPhotos(photos) {
    if (!communityGrid) return;
    if (communityCountEl) {
      communityCountEl.textContent = String(Array.isArray(photos) ? photos.length : 0);
    }
    if (!Array.isArray(photos) || photos.length === 0) {
      communityGrid.innerHTML = `<p style="margin:0;font-size:0.85rem;color:#6b7280;grid-column:1/-1;">No approved community photos yet—be the first to share!</p>`;
      return;
    }

    communityGrid.innerHTML = photos
      .map((photo) => {
        const metaParts = [];
        if (photo.author_name) metaParts.push(escapeHtml(photo.author_name));
        if (photo.row_number) metaParts.push(`Row ${escapeHtml(photo.row_number)}`);
        return `
          <div style="border:1px solid #e5e7eb;border-radius:8px;overflow:hidden;background:#fff;display:flex;flex-direction:column;">
            <a href="${escapeHtml(photo.image_url)}" target="_blank" rel="noopener" style="display:block;background:#f3f4f6;">
              <img src="${escapeHtml(photo.image_url)}"
                   alt="${escapeHtml(photo.caption || "Community crochet photo")}"
                   loading="lazy"
                   style="width:100%;height:170px;object-fit:cover;display:block;" />
            </a>
            <div style="padding:0.6rem;">
              <div style="font-size:0.76rem;color:#6b7280;margin-bottom:0.25rem;">
                ${metaParts.join(" &middot; ")}
              </div>
              ${photo.caption ? `<p style="margin:0;font-size:0.82rem;color:#1f2937;">${escapeHtml(photo.caption)}</p>` : ""}
            </div>
          </div>
        `;
      })
      .join("");
  }

  async function loadAllPhotos() {
    try {
      const [mineResp, commResp] = await Promise.all([
        fetch(`/api/patterns/${patternId}/photos/mine`, { credentials: "include" }),
        fetch(`/api/patterns/${patternId}/community-photos`, { credentials: "include" }),
      ]);
      if (mineResp.ok) renderMyPhotos(await mineResp.json());
      if (commResp.ok) renderCommunityPhotos(await commResp.json());
    } catch (err) {
      if (myGrid) {
        myGrid.innerHTML = `<p style="margin:0;font-size:0.85rem;color:#b91c1c;">Could not load progress photos.</p>`;
      }
    }
  }

  uploadForm?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!fileInput?.files?.length) {
      setStatus("Please choose a photo first.", true);
      return;
    }

    const formData = new FormData();
    formData.append("file", fileInput.files[0]);
    formData.append("visibility", visibilitySelect?.value || "private");
    if (rowInput?.value) formData.append("row_number", rowInput.value);
    if (captionInput?.value?.trim()) formData.append("caption", captionInput.value.trim());

    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = "Uploading...";
    }
    setStatus("Uploading and optimizing photo...");

    try {
      const resp = await fetch(`/api/patterns/${patternId}/photos`, {
        method: "POST",
        credentials: "include",
        body: formData,
      });
      if (!resp.ok) {
        const err = await resp.json().catch(() => ({}));
        throw new Error(err.detail || `Upload failed (${resp.status})`);
      }

      const created = await resp.json();
      uploadForm.reset();
      if (privacyHint) {
        privacyHint.textContent =
          "Private photos are visible only to your account. EXIF/GPS camera metadata is automatically stripped on upload.";
      }
      setStatus(
        created.visibility === "public"
          ? "Uploaded! Your photo is queued for admin approval before appearing in the community gallery."
          : "Private progress photo saved."
      );
      await loadAllPhotos();
    } catch (err) {
      setStatus(err.message || "Photo upload failed.", true);
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = "Upload Photo";
      }
    }
  });

  myGrid?.addEventListener("click", async (e) => {
    const toggleBtn = e.target.closest(".js-toggle-photo-vis");
    if (toggleBtn) {
      const photoId = toggleBtn.dataset.photoId;
      const nextVisibility = toggleBtn.dataset.nextVisibility;
      toggleBtn.disabled = true;
      try {
        const resp = await fetch(`/api/progress-photos/${photoId}/visibility`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          credentials: "include",
          body: JSON.stringify({ visibility: nextVisibility }),
        });
        if (!resp.ok) throw new Error("Could not update visibility.");
        setStatus(
          nextVisibility === "public"
            ? "Submitted to community gallery (pending admin approval)."
            : "Photo changed back to private."
        );
        await loadAllPhotos();
      } catch (err) {
        setStatus(err.message, true);
        toggleBtn.disabled = false;
      }
      return;
    }

    const deleteBtn = e.target.closest(".js-delete-photo");
    if (deleteBtn) {
      const photoId = deleteBtn.dataset.photoId;
      if (!window.confirm("Delete this progress photo permanently?")) return;
      deleteBtn.disabled = true;
      try {
        const resp = await fetch(`/api/progress-photos/${photoId}`, {
          method: "DELETE",
          credentials: "include",
        });
        if (!resp.ok) throw new Error("Could not delete photo.");
        setStatus("Progress photo deleted.");
        await loadAllPhotos();
      } catch (err) {
        setStatus(err.message, true);
        deleteBtn.disabled = false;
      }
    }
  });

  loadAllPhotos();
});
