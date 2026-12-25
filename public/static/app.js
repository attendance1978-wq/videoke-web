// Stop double submits.
document.querySelectorAll("form[data-once]").forEach((form) =>
  form.addEventListener("submit", () => {
    const button = form.querySelector("button.primary");
    setTimeout(() => (button.disabled = true), 0);
  }));
window.addEventListener("pageshow", () =>
  document.querySelectorAll("button.primary").forEach((b) => (b.disabled = false)));

// Fullscreen needs a tap, and some phones do not offer it at all.
const full = document.getElementById("fullscreen");
if (full && document.fullscreenEnabled) {
  full.hidden = false;
  full.addEventListener("click", () => {
    const task = document.fullscreenElement
      ? document.exitFullscreen()
      : document.documentElement.requestFullscreen();
    task.catch(() => {});
  });
  document.addEventListener("fullscreenchange", () =>
    (full.textContent = document.fullscreenElement ? "Exit fullscreen" : "Fullscreen"));
}

async function keepAwake() {
  if (document.body.dataset.keepAwake !== "on" || !("wakeLock" in navigator)) return;
  try { await navigator.wakeLock.request("screen"); } catch { /* battery saver etc. */ }
}
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") keepAwake();
});
keepAwake();
