"use strict";
(() => {
  const status = document.getElementById("pwa-status");

  function updateConnectionStatus() {
    if (!status) return;
    status.textContent = navigator.onLine
      ? "ONLINE — market data is never cached for offline use."
      : "OFFLINE — cached app shell only; live data is unavailable.";
  }

  window.addEventListener("online", updateConnectionStatus);
  window.addEventListener("offline", updateConnectionStatus);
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
