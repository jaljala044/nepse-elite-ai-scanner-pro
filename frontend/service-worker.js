"use strict";

const CACHE_NAME = "nepse-terminal-shell-v1";
const SCOPE_URL = new URL("./", self.registration.scope);
const PRECACHE_PATHS = [
  "./index.html",
  "./manifest.webmanifest",
  "./app-icon.svg",
  "./app-icon-192.png",
  "./app-icon-512.png",
  "./styles.css",
  "./phase1-shell.css",
  "./app.js",
  "./phase1-shell.js",
  "./stock-detail-tabs.js",
  "./indicators.js",
  "./stock-overview.js",
  "./chart.js",
  "./chart-drawing-tools.js",
  "./lightweight.js",
  "./actual-profile.js",
  "./scanner.js",
  "./market-wide-scanner.js",
  "./broker-strategy.js",
  "./reliability.js",
  "./unified-coverage.js",
  "./broker-context.js",
  "./broker-layouts.js",
  "./portfolio-format.js",
  "./portfolio-allocation.js",
  "./portfolio-break-even.js",
  "./portfolio.js",
  "./news.js",
  "./finance-news-feed.js",
  "./pwa.js",
  "./vendor/lightweight-charts.standalone.production.mjs",
  "./vendor/LICENSE",
  "./vendor/NOTICE"
];

function scopedUrl(path) {
  return new URL(path, SCOPE_URL).toString();
}

self.addEventListener("install", event => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then(cache => cache.addAll(PRECACHE_PATHS.map(scopedUrl)))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", event => {
  event.waitUntil(
    caches.keys()
      .then(keys => Promise.all(keys
        .filter(key => key.startsWith("nepse-terminal-shell-") && key !== CACHE_NAME)
        .map(key => caches.delete(key))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", event => {
  const request = event.request;
  if (!request || request.method !== "GET") return;

  const url = new URL(request.url);
  // The worker is intentionally limited to the app shell scope. API routes,
  // authentication endpoints, private data and all cross-origin requests pass
  // straight to the network and are never written to Cache Storage.
  if (url.origin !== SCOPE_URL.origin ||
      !url.pathname.startsWith(SCOPE_URL.pathname) ||
      url.pathname.startsWith("/v1/") ||
      url.pathname.startsWith("/auth/")) return;

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(() =>
        caches.match(scopedUrl("./index.html")))
    );
    return;
  }

  const isStaticAsset = /\.(?:js|css|svg|png|webmanifest|mjs|txt)$/i.test(url.pathname);
  if (!isStaticAsset) return;

  event.respondWith(
    caches.match(request).then(cached => {
      if (cached) return cached;
      return fetch(request).then(response => {
        if (response && response.ok && response.type === "basic") {
          const copy = response.clone();
          caches.open(CACHE_NAME).then(cache => cache.put(request, copy));
        }
        return response;
      });
    })
  );
});
