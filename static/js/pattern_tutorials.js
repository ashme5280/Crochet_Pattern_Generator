function loadSelectedTutorialVideo() {
  const selectEl = document.getElementById("tutorial-video-select");
  const wrapEl = document.getElementById("tutorial-player-wrap");
  if (!selectEl || !wrapEl) return;

  const videoId = (selectEl.value || "").trim();
  if (!videoId) return;

  const opt = selectEl.selectedOptions[0];
  const startSec = Number(opt?.dataset?.start || 0);
  const params = new URLSearchParams({
    rel: "0",
    autoplay: "1",
  });
  if (startSec > 0) params.set("start", String(startSec));

  const iframe = document.createElement("iframe");
  iframe.src = `https://www.youtube-nocookie.com/embed/${encodeURIComponent(videoId)}?${params.toString()}`;
  iframe.title = opt?.textContent?.trim() || "YouTube tutorial";
  iframe.allow = "accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture";
  iframe.allowFullscreen = true;
  iframe.style.cssText = "width:100%; aspect-ratio:16/9; border:0; display:block;";

  wrapEl.replaceChildren(iframe);
}
