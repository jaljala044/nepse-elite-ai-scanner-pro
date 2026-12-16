/* NEPSE research terminal service worker — zero-cost PWA shell.
 *
 * Security contract:
 * - Only same-scope GET requests for the static application shell are
 *   intercepted. API endpoints (/health, /v1/*) are OUTSIDE this scope
 *   and are never cached: market data and portfolio responses always come
 *   from the network and are never replayed as current.
 * - The shell cache is versioned; activating a new worker deletes older
 *   caches so stale application code cannot persist after updates.
 * - Offline: navigation falls back to the cached shell, which renders its
 *   honest "API unavailable" states — cached recommendations are never
 *   presented as current market signals.
 */
"use strict";
const CACHE = "nepse-shell-v32";
const SHELL = [
  "./",
  "index.html",
  "styles.css",
  "phase1-shell.css",
  "phase1-shell.js?v=32",
  "app.js?v=32",
  "indicators.js?v=32",
  "chart.js?v=32",
  "lightweight.js?v=32",
  "actual-profile.js?v=32",
  "scanner.js?v=32",
  "broker-strategy.js?v=32",
  "reliability.js?v=32",
  "unified-coverage.js?v=32",
  "broker-context.js?v=32",
  "portfolio-format.js?v=32",
  "portfolio-allocation.js?v=32",
  "portfolio.js?v=32",
  "v31-research.js?v=32",
  "agent6-market.js?v=32",
  "release-status.js?v=32", "historical-certification.js?v=32", "financial-dashboard.js?v=32", "live.js?v=32", "stock-details.js?v=32",
  "news.js?v=32",
  "manifest.webmanifest",
  "icons/icon-192.png",
  "icons/icon-512.png",
  "icons/icon-maskable-512.png"
];
const SCOPE = new URL(self.registration.scope).pathname;
const SHELL_URLS = new Set(SHELL.map((path) =>
  new URL(path, self.registration.scope).href));

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith("nepse-shell-") && k !== CACHE).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return;
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;
  if (!url.pathname.startsWith(SCOPE)) return; // API and other routes untouched

  // Navigation remains network-first; offline fallback is scoped to this
  // worker's own shell cache, never an unrelated origin-wide cache.
  if (req.mode === "navigate") {
    event.respondWith(
      fetch(req).catch(() => caches.open(CACHE).then((cache) =>
        cache.match(new URL("index.html", self.registration.scope))))
    );
    return;
  }

  // Only allowlisted, exact shell assets may be intercepted or cached.
  // Non-shell same-origin GETs (including sensitive future endpoints) go
  // directly to the network; other Cache Storage namespaces are untouched.
  if (!SHELL_URLS.has(url.href)) return;
  event.respondWith(
    caches.open(CACHE).then((cache) => cache.match(req).then((hit) => {
      if (hit) return hit;
      return fetch(req).then((res) => {
        if (res.ok) event.waitUntil(cache.put(req, res.clone()));
        return res;
      });
    }))
  );
});
