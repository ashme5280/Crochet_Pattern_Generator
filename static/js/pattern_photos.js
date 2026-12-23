(function () {
  const cardEl = document.getElementById("progress-photos-card");
  if (!cardEl) return;

  const patternId = cardEl.dataset.patternId;
  const formEl = document.getElementById("progress-photo-upload-form");
  const submitBtn = document.getElementById("progress-photo-submit-btn");
  const statusEl = document.getElementById("progress-photo-status");
  const visibilitySelect = document.getElementById("progress-photo-visibility");
  const kindSelect = document.getElementById("progress-photo-kind");
  const rowInput = document.getElementById("progress-photo-row");
  const privacyHintEl = document.getElementById("progress-photo-privacy-hint");
  const myGridEl = document.getElementById("my-progress-photos-grid");
  const communityGridEl = document.getElementById("pattern-community-photos-grid");
  const communityCountEl = document.getElementById("community-photo-count");

  let myPhotoKindFilter = "";
  let communityPhotoKindFilter = "";

  function setStatus(message, isError = false) {
    if (!statusEl) return;
    statusEl.textContent = message;
    statusEl.style.color = isError ? "#b91c1c" : "#047857";
  }

  function updatePrivacyHint() {
    if (!privacyHintEl || !visibilitySelect) return;
    if (visibilitySelect.value === "public") {
      privacyHintEl.textContent =
        "Community photos stay hidden from other members until approved by an admin. EXIF/GPS metadata is stripped on upload.";
    } else {
      privacyHintEl.textContent =
        "Private photos are visible only to your account. EXIF/GPS camera metadata is automatically stripped on upload.";
    }
  }

  function syncTabActiveState(selector, activeKind) {
    document.querySelectorAll(selector).forEach((btn) => {
      const isActive = (btn.dataset.photoKind || "") === activeKind;
      btn.classList.toggle("active", isActive);
      btn.setAttribute("aria-selected", isActive ? "true" : "false");
    });
  }

  function buildKindBadge(photoKind) {
    const isFinished = photoKind === "finished";
    const badge = document.createElement("span");
    badge.textContent = isFinished ? "FO" : "WIP";
    badge.style.cssText = isFinished
      ? "background:#dcfce7; color:#166534; font-size:0.7rem; font-weight:700; padding:0.12rem 0.45rem; border-radius:999px;"
      : "background:#e0f2fe; color:#075985; font-size:0.7rem; font-weight:700; padding:0.12rem 0.45rem; border-radius:999px;";
    return badge;
  }

  function formatModerationBadge(photo) {
    const span = document.createElement("span");
    span.style.cssText = "font-size:0.72rem; font-weight:600; padding:0.12rem 0.45rem; border-radius:999px;";
    if (photo.visibility === "private") {
      span.textContent = "Private";
      span.style.background = "#f3f4f6";
      span.style.color = "#374151";
    } else if (photo.moderation_status === "approved") {
      span.textContent = "Approved";
      span.style.background = "#dcfce7";
      span.style.color = "#166534";
    } else if (photo.moderation_status === "rejected") {
      span.textContent = "Rejected";
      span.style.background = "#fee2e2";
      span.style.color = "#991b1b";
    } else {
      span.textContent = "Pending Review";
      span.style.background = "#fef3c7";
      span.style.color = "#92400e";
    }
    return span;
  }

  function buildPhotoCard(photo, { isOwner }) {
    const card = document.createElement("div");
    card.style.cssText =
      "border:1px solid #e5e7eb; border-radius:8px; overflow:hidden; background:#fff; display:flex; flex-direction:column;";

    const img = document.createElement("img");
    img.src = photo.image_url;
    img.alt = photo.caption || "Crochet progress photo";
    img.loading = "lazy";
    img.style.cssText = "width:100%; height:165px; object-fit:cover; display:block;";

    const body = document.createElement("div");
    body.style.cssText = "padding:0.6rem; display:flex; flex-direction:column; gap:0.4rem; flex:1;";

    const badgesRow = document.createElement("div");
    badgesRow.style.cssText = "display:flex; align-items:center; justify-content:space-between; gap:0.35rem; flex-wrap:wrap;";
    badgesRow.appendChild(buildKindBadge(photo.photo_kind || "progress"));
    if (isOwner) {
      badgesRow.appendChild(formatModerationBadge(photo));
    }
    body.appendChild(badgesRow);

    const metaParts = [];
    if (photo.photo_kind === "finished") {
      metaParts.push("Finished Object");
    } else if (photo.row_number) {
      metaParts.push(`Row ${photo.row_number}`);
    }
    if (!isOwner && photo.author_name) {
      metaParts.push(photo.author_name);
    }
    if (metaParts.length) {
      const meta = document.createElement("div");
      meta.textContent = metaParts.join(" · ");
      meta.style.cssText = "font-size:0.75rem; color:#4b5563; font-weight:600;";
      body.appendChild(meta);
    }

    if (photo.caption) {
      const caption = document.createElement("p");
      caption.textContent = photo.caption;
      caption.style.cssText = "margin:0; font-size:0.8rem; color:#1f2937; word-break:break-word;";
      body.appendChild(caption);
    }

    if (isOwner && photo.moderation_status === "rejected" && photo.rejection_reason) {
      const reason = document.createElement("p");
      reason.textContent = `Reason: ${photo.rejection_reason}`;
      reason.style.cssText = "margin:0; font-size:0.74rem; color:#991b1b;";
      body.appendChild(reason);
    }

    if (isOwner) {
      const actions = document.createElement("div");
      actions.style.cssText =
        "display:flex; flex-wrap:wrap; gap:0.35rem; margin-top:auto; padding-top:0.35rem;";

      const visBtn = document.createElement("button");
      visBtn.type = "button";
      visBtn.className = "toolbar-btn secondary";
      visBtn.style.cssText = "padding:0.22rem 0.48rem; font-size:0.73rem;";
      visBtn.textContent = photo.visibility === "private" ? "Share" : "Make Private";
      visBtn.onclick = () =>
        toggleVisibility(photo.id, photo.visibility === "private" ? "public" : "private");
      actions.appendChild(visBtn);

      const kindBtn = document.createElement("button");
      kindBtn.type = "button";
      kindBtn.className = "toolbar-btn secondary";
      kindBtn.style.cssText = "padding:0.22rem 0.48rem; font-size:0.73rem;";
      const isFinished = photo.photo_kind === "finished";
      kindBtn.textContent = isFinished ? "Mark as WIP" : "Mark as FO";
      kindBtn.onclick = () => updatePhotoKind(photo.id, isFinished ? "progress" : "finished");
      actions.appendChild(kindBtn);

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "reset-all-btn";
      delBtn.style.cssText = "padding:0.22rem 0.48rem; font-size:0.73rem; margin-left:auto;";
      delBtn.textContent = "Delete";
      delBtn.onclick = () => deletePhoto(photo.id);
      actions.appendChild(delBtn);

      body.appendChild(actions);
    }

    card.append(img, body);
    return card;
  }

  async function loadMyPhotos() {
    if (!myGridEl) return;
    const qs = myPhotoKindFilter ? `?photo_kind=${encodeURIComponent(myPhotoKindFilter)}` : "";
    const resp = await fetch(`/api/patterns/${patternId}/photos/mine${qs}`, {
      credentials: "same-origin",
    });
    if (!resp.ok) {
      myGridEl.innerHTML = '<p style="margin:0; font-size:0.85rem; color:#b91c1c;">Could not load your photos.</p>';
      return;
    }

    const photos = await resp.json();
    myGridEl.innerHTML = "";
    if (!photos.length) {
      const msg =
        myPhotoKindFilter === "finished"
          ? "No finished object photos uploaded for this pattern yet."
          : myPhotoKindFilter === "progress"
          ? "No WIP photos uploaded for this pattern yet."
          : "You haven't uploaded any progress photos for this pattern yet.";
      myGridEl.innerHTML = `<p style="margin:0; font-size:0.85rem; color:#6b7280;">${msg}</p>`;
      return;
    }

    photos.forEach((photo) => myGridEl.appendChild(buildPhotoCard(photo, { isOwner: true })));
  }

  async function loadCommunityPhotos() {
    if (!communityGridEl) return;
    const qs = communityPhotoKindFilter
      ? `?photo_kind=${encodeURIComponent(communityPhotoKindFilter)}`
      : "";
    const resp = await fetch(`/api/patterns/${patternId}/community-photos${qs}`, {
      credentials: "same-origin",
    });
    if (!resp.ok) {
      communityGridEl.innerHTML =
        '<p style="margin:0; font-size:0.85rem; color:#b91c1c;">Could not load community photos.</p>';
      return;
    }

    const photos = await resp.json();
    if (communityCountEl && !communityPhotoKindFilter) {
      communityCountEl.textContent = String(photos.length);
    }

    communityGridEl.innerHTML = "";
    if (!photos.length) {
      communityGridEl.innerHTML =
        '<p style="margin:0; font-size:0.85rem; color:#6b7280;">No approved community photos match this filter yet.</p>';
      return;
    }

    photos.forEach((photo) =>
      communityGridEl.appendChild(buildPhotoCard(photo, { isOwner: false }))
    );
  }

  async function toggleVisibility(photoId, nextVisibility) {
    const resp = await fetch(`/api/progress-photos/${photoId}/visibility`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ visibility: nextVisibility }),
    });
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({}));
      setStatus(err.detail || "Could not update photo visibility.", true);
      return;
    }
    setStatus(
      nextVisibility === "public"
        ? "Submitted for admin approval."
        : "Moved back to private photos."
    );
    await Promise.all([loadMyPhotos(), loadCommunityPhotos()]);
  }

  async function updatePhotoKind(photoId, nextKind) {
    const resp = await fetch(`/api/progress-photos/${photoId}/kind`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify({ photo_kind: nextKind }),
    });
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({}));
      setStatus(err.detail || "Could not update photo type.", true);
      return;
    }
    setStatus(nextKind === "finished" ? "Marked as Finished Object (FO)." : "Marked as WIP.");
    await Promise.all([loadMyPhotos(), loadCommunityPhotos()]);
  }

  async function deletePhoto(photoId) {
    if (!confirm("Delete this photo permanently?")) return;
    const resp = await fetch(`/api/progress-photos/${photoId}`, {
      method: "DELETE",
      credentials: "same-origin",
    });
    if (!resp.ok && resp.status !== 204) {
      const err = await resp.json().catch(() => ({}));
      setStatus(err.detail || "Could not delete photo.", true);
      return;
    }
    setStatus("Photo deleted.");
    await Promise.all([loadMyPhotos(), loadCommunityPhotos()]);
  }

  window.setMyPhotoKindFilter = function (kind) {
    myPhotoKindFilter = kind || "";
    syncTabActiveState(".photo-kind-tab", myPhotoKindFilter);
    loadMyPhotos();
  };

  window.setCommunityPhotoKindFilter = function (kind) {
    communityPhotoKindFilter = kind || "";
    syncTabActiveState(".community-kind-tab", communityPhotoKindFilter);
    loadCommunityPhotos();
  };

  if (visibilitySelect) {
    visibilitySelect.addEventListener("change", updatePrivacyHint);
    updatePrivacyHint();
  }

  if (formEl) {
    formEl.addEventListener("submit", async (event) => {
      event.preventDefault();
      const fileInput = document.getElementById("progress-photo-file");
      const file = fileInput?.files?.[0];
      if (!file) {
        setStatus("Please choose an image file first.", true);
        return;
      }

      const formData = new FormData();
      formData.append("file", file);
      formData.append("visibility", visibilitySelect?.value || "private");

      const photoKind = kindSelect?.value || "progress";
      formData.append("photo_kind", photoKind);

      const captionVal = document.getElementById("progress-photo-caption")?.value?.trim();
      if (captionVal) formData.append("caption", captionVal);

      const rowVal = rowInput?.value?.trim();
      if (photoKind === "progress" && rowVal) {
        formData.append("row_number", rowVal);
      }

      if (submitBtn) submitBtn.disabled = true;
      setStatus("Uploading and stripping EXIF metadata...");

      try {
        const resp = await fetch(`/api/patterns/${patternId}/photos`, {
          method: "POST",
          body: formData,
          credentials: "same-origin",
        });
        if (!resp.ok) {
          const err = await resp.json().catch(() => ({}));
          setStatus(`Upload failed (${resp.status})${err.detail ? `: ${err.detail}` : ""}`, true);
          return;
        }
        formEl.reset();
        if (typeof window.syncPhotoRowInputState === "function") {
          window.syncPhotoRowInputState();
        }
        updatePrivacyHint();
        setStatus(
          photoKind === "finished"
            ? "Finished object photo uploaded."
            : "Progress photo uploaded."
        );
        await Promise.all([loadMyPhotos(), loadCommunityPhotos()]);
      } finally {
        if (submitBtn) submitBtn.disabled = false;
      }
    });
  }

  syncTabActiveState(".photo-kind-tab", "");
  syncTabActiveState(".community-kind-tab", "");
  loadMyPhotos();
  loadCommunityPhotos();
})();
