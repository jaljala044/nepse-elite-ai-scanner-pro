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
const CACHE = "nepse-shell-v30";
const SHELL = [
  "./",
  "index.html",
  "styles.css",
  "phase1-shell.css",
  "phase1-shell.js",
  "app.js",
  "indicators.js",
  "chart.js",
  "lightweight.js",
  "actual-profile.js",
  "scanner.js",
  "broker-strategy.js",
  "reliability.js",
  "unified-coverage.js",
  "broker-context.js",
  "portfolio-format.js",
  "portfolio-allocation.js",
  "portfolio.js",
  "v31-research.js",
  "agent6-market.js",
  "release-status.js", "financial-dashboard.js", "live.js", "stock-details.js",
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

  // Navigation and shell assets are served from this worker's versioned
  // cache. A controller change reloads the page so one document never keeps
  // chart code from a previous shell generation after takeover.
  if (req.mode === "navigate") {
    event.respondWith(
      caches.open(CACHE).then((cache) =>
        cache.match(new URL("index.html", self.registration.scope)).then((hit) => hit || fetch(req))
      )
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
