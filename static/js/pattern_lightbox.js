(() => {
  const lb = document.getElementById("ashme-lightbox");
  if (!lb) return;

  const imgEl = document.getElementById("ashme-lb-img");
  const counterEl = document.getElementById("ashme-lb-counter");
  const captionEl = document.getElementById("ashme-lb-caption");
  const prevBtn = lb.querySelector(".ashme-lb__prev");
  const nextBtn = lb.querySelector(".ashme-lb__next");
  const closeBtn = lb.querySelector(".ashme-lb__close");
  const zoomInBtn = document.getElementById("ashme-lb-zoom-in");
  const zoomOutBtn = document.getElementById("ashme-lb-zoom-out");
  const zoomResetBtn = document.getElementById("ashme-lb-zoom-reset");

  let groupImages = [];
  let currentIndex = 0;
  let scale = 1;

  function applyZoom(nextScale) {
    scale = Math.min(4, Math.max(0.5, nextScale));
    imgEl.style.transform = `scale(${scale})`;
    imgEl.style.cursor = scale > 1 ? "zoom-out" : "zoom-in";
    zoomResetBtn.textContent = `${Math.round(scale * 100)}%`;
  }

  function showSlide(index) {
    if (!groupImages.length) return;
    currentIndex = (index + groupImages.length) % groupImages.length;
    const target = groupImages[currentIndex];
    imgEl.src = target.dataset.fullSrc || target.currentSrc || target.src;
    imgEl.alt = target.alt || "";
    captionEl.textContent = target.dataset.caption || target.alt || "";
    counterEl.textContent = `${currentIndex + 1} / ${groupImages.length}`;
    const showNav = groupImages.length > 1;
    prevBtn.style.display = showNav ? "grid" : "none";
    nextBtn.style.display = showNav ? "grid" : "none";
    applyZoom(1);
  }

  function closeLightbox() {
    lb.hidden = true;
    imgEl.src = "";
    applyZoom(1);
    document.body.style.overflow = "";
  }

  document.addEventListener("click", (e) => {
    const clickedImg = e.target.closest("[data-lightbox-group] img");
    if (!clickedImg) return;
    const groupEl = clickedImg.closest("[data-lightbox-group]");
    groupImages = [...groupEl.querySelectorAll("img")].filter(
      (el) => el.offsetParent !== null
    );
    currentIndex = groupImages.indexOf(clickedImg);
    if (currentIndex === -1) return;
    lb.hidden = false;
    document.body.style.overflow = "hidden";
    showSlide(currentIndex);
  });

  prevBtn?.addEventListener("click", () => showSlide(currentIndex - 1));
  nextBtn?.addEventListener("click", () => showSlide(currentIndex + 1));
  closeBtn?.addEventListener("click", closeLightbox);
  zoomInBtn?.addEventListener("click", () => applyZoom(scale + 0.5));
  zoomOutBtn?.addEventListener("click", () => applyZoom(scale - 0.5));
  zoomResetBtn?.addEventListener("click", () => applyZoom(1));
  imgEl?.addEventListener("click", () => applyZoom(scale > 1 ? 1 : 2));

  lb.addEventListener("click", (e) => {
    if (e.target === lb) closeLightbox();
  });

  imgEl?.addEventListener("wheel", (e) => {
    e.preventDefault();
    applyZoom(scale + (e.deltaY < 0 ? 0.25 : -0.25));
  }, { passive: false });

  document.addEventListener("keydown", (e) => {
    if (lb.hidden) return;
    if (e.key === "Escape") closeLightbox();
    if (e.key === "ArrowLeft") showSlide(currentIndex - 1);
    if (e.key === "ArrowRight") showSlide(currentIndex + 1);
  });
})();
