"use strict";
(() => {
  const status = document.getElementById("pwa-status");
  const installButton = document.getElementById("pwa-install");
  let deferredInstallPrompt = null;

  function updateConnectionStatus() {
    if (!status) return;
    status.textContent = navigator.onLine
      ? "ONLINE — market data is never cached for offline use."
      : "OFFLINE — cached app shell only; live data is unavailable.";
  }

  window.addEventListener("online", updateConnectionStatus);
  window.addEventListener("offline", updateConnectionStatus);
  window.addEventListener("beforeinstallprompt", event => {
    event.preventDefault();
    deferredInstallPrompt = event;
    if (installButton) installButton.hidden = false;
  });
  window.addEventListener("appinstalled", () => {
    deferredInstallPrompt = null;
    if (installButton) installButton.hidden = true;
    if (status) status.textContent = "Installed — the offline app shell is ready; market data still requires a connection.";
  });
  installButton?.addEventListener("click", async () => {
    if (!deferredInstallPrompt) return;
    deferredInstallPrompt.prompt();
    const choice = await deferredInstallPrompt.userChoice;
    deferredInstallPrompt = null;
    if (installButton) installButton.hidden = true;
    if (status) status.textContent = choice.outcome === "accepted"
      ? "Installation accepted. Market data still requires a connection."
      : "Installation dismissed. You can install later from the browser menu.";
  });
  updateConnectionStatus();

  const secureOrigin = location.protocol === "https:" ||
    location.hostname === "localhost" ||
    location.hostname === "127.0.0.1";
  if (!secureOrigin || !("serviceWorker" in navigator)) {
    if (status) status.textContent += " Install/offline support is unavailable in this browser.";
    return;
  }

  navigator.serviceWorker.register("./service-worker.js", { scope: "./" })
    .then(() => updateConnectionStatus())
    .catch(() => {
      if (status) status.textContent += " Offline shell could not be installed.";
    });
})();
