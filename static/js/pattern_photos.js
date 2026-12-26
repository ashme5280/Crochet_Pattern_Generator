(function () {
  const cardEl = document.getElementById("progress-photos-card");
  if (!cardEl) return;

  const patternId = cardEl.dataset.patternId;
  const patternTitle =
    document.querySelector("h1")?.textContent?.trim() ||
    document.title.replace(/\s*—\s*Customized Pattern$/i, "").trim() ||
    "this pattern";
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

  // Lightbox state for pattern pages (skips if page already provides its own opener)
  const lbEl = document.getElementById("ashme-lightbox");
  const lbImg = document.getElementById("ashme-lb-img");
  const lbCounter = document.getElementById("ashme-lb-counter");
  const lbCaption = document.getElementById("ashme-lb-caption");
  const lbClose = lbEl?.querySelector(".ashme-lb__close");
  const lbPrev = lbEl?.querySelector(".ashme-lb__prev");
  const lbNext = lbEl?.querySelector(".ashme-lb__next");
  const zoomInBtn = document.getElementById("ashme-lb-zoom-in");
  const zoomOutBtn = document.getElementById("ashme-lb-zoom-out");
  const zoomResetBtn = document.getElementById("ashme-lb-zoom-reset");

  let lbItems = [];
  let lbIndex = 0;
  let lbScale = 1;

  function applyLbTransform() {
    if (!lbImg) return;
    lbImg.style.transform = `scale(${lbScale})`;
    lbImg.style.transformOrigin = "center center";
    if (zoomResetBtn) zoomResetBtn.textContent = `${Math.round(lbScale * 100)}%`;
  }

  function renderLightboxItem() {
    if (!lbEl || !lbImg || !lbItems.length) return;
    const item = lbItems[lbIndex];
    lbImg.src = item.src;
    lbImg.alt = item.alt || "Pattern photo";
    if (lbCounter) lbCounter.textContent = `${lbIndex + 1} / ${lbItems.length}`;
    if (lbCaption) lbCaption.textContent = item.alt || "";
    lbScale = 1;
    applyLbTransform();
  }

  function collectPatternLightboxItems(clickedImg) {
    const container =
      clickedImg.closest("#my-progress-photos-grid, #pattern-community-photos-grid, .section-card, #progress-photos-card") ||
      document;
    const imgs = Array.from(container.querySelectorAll("img")).filter(
      (img) => !img.closest("#ashme-lightbox, dialog") && img.getAttribute("src")
    );
    return imgs.map((img) => ({
      src: img.currentSrc || img.src,
      alt: img.alt || "",
    }));
  }

  function openLightboxForImage(clickedImg) {
    if (!lbEl || !lbImg) return;
    if (typeof window.openAshmeLightbox === "function") {
      window.openAshmeLightbox(clickedImg);
      return;
    }
    lbItems = collectPatternLightboxItems(clickedImg);
    const targetSrc = clickedImg.currentSrc || clickedImg.src;
    lbIndex = Math.max(
      0,
      lbItems.findIndex((i) => i.src === targetSrc)
    );
    renderLightboxItem();
    lbEl.hidden = false;
  }

  function closeLightbox() {
    if (!lbEl) return;
    lbEl.hidden = true;
    lbScale = 1;
    applyLbTransform();
  }

  if (lbEl && !lbEl.dataset.patternLbBound) {
    lbEl.dataset.patternLbBound = "1";
    lbClose?.addEventListener("click", closeLightbox);
    lbEl.addEventListener("click", (e) => {
      if (e.target === lbEl) closeLightbox();
    });
    lbPrev?.addEventListener("click", () => {
      if (!lbItems.length) return;
      lbIndex = (lbIndex - 1 + lbItems.length) % lbItems.length;
      renderLightboxItem();
    });
    lbNext?.addEventListener("click", () => {
      if (!lbItems.length) return;
      lbIndex = (lbIndex + 1) % lbItems.length;
      renderLightboxItem();
    });
    zoomInBtn?.addEventListener("click", () => {
      lbScale = Math.min(4, Number((lbScale + 0.25).toFixed(2)));
      applyLbTransform();
    });
    zoomOutBtn?.addEventListener("click", () => {
      lbScale = Math.max(0.5, Number((lbScale - 0.25).toFixed(2)));
      applyLbTransform();
    });
    zoomResetBtn?.addEventListener("click", () => {
      lbScale = 1;
      applyLbTransform();
    });
    document.addEventListener("keydown", (e) => {
      if (lbEl.hidden) return;
      if (e.key === "Escape") closeLightbox();
      if (e.key === "ArrowLeft") lbPrev?.click();
      if (e.key === "ArrowRight") lbNext?.click();
    });
  }

  if (!document.body.dataset.patternImgZoomBound) {
    document.body.dataset.patternImgZoomBound = "1";
    document.addEventListener("click", (e) => {
      const img = e.target.closest("img");
      if (!img) return;
      if (img.closest("#ashme-lightbox, dialog, button, a")) return;
      if (!img.closest("#progress-photos-card, .section-card, #pattern-app")) return;
      openLightboxForImage(img);
    });
  }

  function positionShareMenu(menu, trigger) {
    if (!menu || !trigger) return;
    const rect = trigger.getBoundingClientRect();
    const menuWidth = 160;
    const gap = 6;
    const viewportW = window.innerWidth || document.documentElement.clientWidth;
    const viewportH = window.innerHeight || document.documentElement.clientHeight;

    if (menu.parentElement !== document.body) {
      menu._originParent = trigger.closest(".photo-share-wrap");
      document.body.appendChild(menu);
    }

    menu.style.position = "fixed";
    menu.style.zIndex = "10000";
    menu.style.minWidth = `${menuWidth}px`;
    menu.style.display = "flex";
    menu.style.flexDirection = "column";
    menu.style.gap = "0.2rem";

    let left = rect.left;
    if (left + menuWidth > viewportW - 8) {
      left = Math.max(8, viewportW - menuWidth - 8);
    }
    menu.style.left = `${Math.round(left)}px`;

    menu.style.top = "0px";
    const menuHeight = menu.offsetHeight || 140;
    const spaceAbove = rect.top;
    const spaceBelow = viewportH - rect.bottom;

    if (spaceAbove >= menuHeight + gap || spaceAbove >= spaceBelow) {
      menu.style.top = `${Math.max(8, Math.round(rect.top - menuHeight - gap))}px`;
    } else {
      menu.style.top = `${Math.min(viewportH - menuHeight - 8, Math.round(rect.bottom + gap))}px`;
    }
  }

  function closeAllShareMenus(exceptMenu = null) {
    document.querySelectorAll(".photo-share-menu").forEach((menu) => {
      if (menu === exceptMenu) return;
      menu.hidden = true;
      menu.style.display = "none";
      const trigger = menu._triggerEl;
      if (trigger) {
        trigger.setAttribute("aria-expanded", "false");
        if (menu._originParent && menu.parentElement !== menu._originParent) {
          menu._originParent.appendChild(menu);
        }
      }
    });
  }

  if (!document.body.dataset.photoShareMenuBound) {
    document.body.dataset.photoShareMenuBound = "1";
    document.addEventListener("click", (e) => {
      const toggle = e.target.closest("[data-share-menu-toggle]");
      if (toggle) {
        e.stopPropagation();
        const wrap = toggle.closest(".photo-share-wrap");
        const menu = wrap?.querySelector(".photo-share-menu") || toggle._menuEl;
        if (!menu) return;
        toggle._menuEl = menu;
        menu._triggerEl = toggle;

        const willOpen = menu.hidden;
        closeAllShareMenus(willOpen ? menu : null);
        menu.hidden = !willOpen;
        if (willOpen) {
          positionShareMenu(menu, toggle);
          toggle.setAttribute("aria-expanded", "true");
        } else {
          closeAllShareMenus();
        }
        return;
      }

      if (!e.target.closest(".photo-share-menu")) {
        closeAllShareMenus();
      }
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeAllShareMenus();
    });
    window.addEventListener("scroll", () => closeAllShareMenus(), { passive: true });
    window.addEventListener("resize", () => closeAllShareMenus(), { passive: true });
  }

  if (!document.body.dataset.photoShareCopyBound) {
    document.body.dataset.photoShareCopyBound = "1";
    document.addEventListener("click", async (e) => {
      const btn = e.target.closest("[data-copy-share]");
      if (!btn) return;
      const url = btn.dataset.copyShare;
      const text = btn.dataset.shareText || "";
      if (!url) return;

      const combined = text ? `${text}\n${url}` : url;
      if (navigator.share && /Mobi|Android/i.test(navigator.userAgent)) {
        try {
          await navigator.share({ title: document.title, text, url });
          return;
        } catch (_) {}
      }

      try {
        await navigator.clipboard.writeText(combined);
        const prev = btn.textContent;
        btn.textContent = "Copied!";
        setTimeout(() => {
          btn.textContent = prev;
        }, 1500);
      } catch (_) {}
    });
  }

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

  function buildShareRow(photo) {
    const wrap = document.createElement("div");
    wrap.className = "photo-share-wrap";
    wrap.style.cssText = "position:relative; display:inline-flex; align-items:center;";

    if (photo.moderation_status !== "approved" || !photo.share_url) {
      const note = document.createElement("span");
      note.textContent = "Shareable after approval";
      note.style.cssText = "font-size:0.72rem; color:#6b7280;";
      wrap.appendChild(note);
      return wrap;
    }

    const kindLabel = photo.photo_kind === "finished" ? "finished object" : "WIP progress";
    const shareText = `My ${kindLabel} on ${patternTitle}! Check it out at patterns.ashme5280.com #ashme5280`;
    const encodedUrl = encodeURIComponent(photo.share_url);
    const encodedText = encodeURIComponent(shareText);
    const encodedMedia = encodeURIComponent(photo.image_url || "");

    const toggleBtn = document.createElement("button");
    toggleBtn.type = "button";
    toggleBtn.className = "toolbar-btn secondary";
    toggleBtn.style.cssText = "padding:0.22rem 0.48rem; font-size:0.73rem;";
    toggleBtn.textContent = "Share";
    toggleBtn.setAttribute("aria-expanded", "false");
    toggleBtn.dataset.shareMenuToggle = "1";
    wrap.appendChild(toggleBtn);

    const menu = document.createElement("div");
    menu.className = "photo-share-menu";
    menu.hidden = true;
    menu.style.cssText =
      "display:none; min-width:160px; background:#fff; border:1px solid #d1d5db;" +
      "border-radius:8px; padding:0.3rem; box-shadow:0 8px 20px rgba(15,23,42,0.14);" +
      "flex-direction:column; gap:0.2rem;";

    const copyBtn = document.createElement("button");
    copyBtn.type = "button";
    copyBtn.className = "toolbar-btn secondary";
    copyBtn.style.cssText =
      "width:100%; justify-content:flex-start; padding:0.28rem 0.5rem; font-size:0.73rem;";
    copyBtn.textContent = "Copy Link";
    copyBtn.dataset.copyShare = photo.share_url;
    copyBtn.dataset.shareText = shareText;
    menu.appendChild(copyBtn);

    const links = [
      {
        label: "Facebook",
        href: `https://www.facebook.com/sharer/sharer.php?u=${encodedUrl}&quote=${encodedText}`,
      },
      {
        label: "X",
        href: `https://twitter.com/intent/tweet?url=${encodedUrl}&text=${encodedText}`,
      },
      {
        label: "Pinterest",
        href: `https://pinterest.com/pin/create/button/?url=${encodedUrl}&media=${encodedMedia}&description=${encodedText}`,
      },
    ];

    links.forEach(({ label, href }) => {
      const a = document.createElement("a");
      a.className = "toolbar-btn secondary";
      a.style.cssText =
        "width:100%; justify-content:flex-start; padding:0.28rem 0.5rem; font-size:0.73rem; text-decoration:none;";
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      a.href = href;
      a.textContent = label;
      menu.appendChild(a);
    });

    wrap.appendChild(menu);
    return wrap;
  }

  function buildPhotoCard(photo, { isOwner }) {
    const card = document.createElement("div");
    card.style.cssText =
      "border:1px solid #e5e7eb; border-radius:8px; overflow:hidden; background:#fff; display:flex; flex-direction:column;";

    const img = document.createElement("img");
    img.src = photo.image_url;
    img.alt = photo.caption || "Crochet progress photo";
    img.loading = "lazy";
    img.style.cssText = "width:100%; height:165px; object-fit:cover; display:block; cursor:zoom-in;";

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

      actions.appendChild(buildShareRow(photo));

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

  window.uploadPatternMedia = async function uploadPatternMedia(kind = "additional", inputEl = null) {
    const appEl = document.getElementById("pattern-app");
    const resolvedPatternId = appEl?.dataset?.patternId || patternId || "";
    if (!resolvedPatternId) return;

    const resolvedInput =
      inputEl ||
      (kind === "profile"
        ? document.getElementById("profile-photo-file")
        : document.getElementById("additional-photo-file"));

    const file = resolvedInput?.files?.[0];
    if (!file) return;

    const formData = new FormData();
    formData.append("file", file);
    formData.append("kind", kind);

    // Replace these two suffixes with the actual routes from your FastAPI router.
    const endpoint =
      kind === "profile"
        ? `/api/admin/patterns/${encodeURIComponent(resolvedPatternId)}/profile-photo`
        : `/api/admin/patterns/${encodeURIComponent(resolvedPatternId)}/photos`;

    try {
      const resp = await fetch(endpoint, {
        method: "POST",
        credentials: "include",
        body: formData,
      });
      if (!resp.ok) {
        const text = await resp.text().catch(() => "");
        throw new Error(`Media upload failed (${resp.status}): ${text}`);
      }
      window.location.reload();
    } catch (err) {
      console.error(err);
      setStatus(err.message || "Could not upload photo.", true);
    } finally {
      if (resolvedInput) resolvedInput.value = "";
    }
  };

  window.uploadOriginalPatternPdf = async function uploadOriginalPatternPdf(inputEl) {
    const form = inputEl?.closest("form") || document.getElementById("upload-original-pdf-form");
    const pdfStatusEl = document.getElementById("upload-original-pdf-status");
    const labelEl = form?.querySelector(".upload-pdf-label");
    const file = inputEl?.files?.[0];
    if (!file || !form) return;

    const actionUrl = form.getAttribute("action");
    if (!actionUrl) return;

    const formData = new FormData();
    formData.append("file", file);

    if (pdfStatusEl) {
      pdfStatusEl.textContent = "Uploading PDF…";
      pdfStatusEl.style.color = "#4b5563";
    }
    if (labelEl) labelEl.textContent = "Uploading…";

    try {
      const resp = await fetch(actionUrl, {
        method: "POST",
        credentials: "include",
        body: formData,
      });
      if (!resp.ok) {
        const text = await resp.text().catch(() => "");
        throw new Error(`PDF upload failed (${resp.status}): ${text}`);
      }
      if (pdfStatusEl) {
        pdfStatusEl.textContent = "Uploaded. Reloading…";
        pdfStatusEl.style.color = "#047857";
      }
      window.location.reload();
    } catch (err) {
      console.error(err);
      if (pdfStatusEl) {
        pdfStatusEl.textContent = err.message || "PDF upload failed.";
        pdfStatusEl.style.color = "#b91c1c";
      }
    } finally {
      if (labelEl) labelEl.textContent = "Upload Original PDF";
      if (inputEl) inputEl.value = "";
    }
  };

  window.openCustomerGalleryPicker = async function openCustomerGalleryPicker(target = "profile") {
    const appEl = document.getElementById("pattern-app");
    const resolvedPatternId = appEl?.dataset?.patternId || patternId || "";
    if (!resolvedPatternId) return;

    const resp = await fetch(`/api/patterns/${encodeURIComponent(resolvedPatternId)}/photos/mine`, {
      credentials: "same-origin",
    });
    if (!resp.ok) {
      setStatus("Could not load your uploaded photos for this pattern.", true);
      return;
    }

    const photos = await resp.json();
    if (!Array.isArray(photos) || !photos.length) {
      setStatus("No uploaded photos found for this pattern yet.", true);
      return;
    }

    const choice = prompt(
      "Enter the photo ID to use:\n" +
        photos.map((p) => `${p.id}: ${p.caption || p.photo_kind || "photo"}`).join("\n")
    );
    if (!choice) return;

    const saveResp = await fetch(
      `/api/admin/patterns/${encodeURIComponent(resolvedPatternId)}/profile-photo`,
      {
        method: "POST", // or PATCH / PUT to match your FastAPI router
        headers: { "Content-Type": "application/json" },
        credentials: "include",
        body: JSON.stringify({ photo_id: choice.trim(), target }),
      }
    );
    if (!saveResp.ok) {
      const text = await saveResp.text().catch(() => "");
      setStatus(`Could not set ${target} photo (${saveResp.status}): ${text}`, true);
      return;
    }
    window.location.reload();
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
