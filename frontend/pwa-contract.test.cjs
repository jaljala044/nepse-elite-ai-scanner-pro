"use strict";
// Zero-cost PWA contract test: manifest validity, icon integrity,
// service-worker security boundary (no API caching), offline shell
// completeness, and installability hooks. Run: node pwa-contract.test.cjs
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = __dirname;
const read = (name) => fs.readFileSync(path.join(root, name), "utf8");

// ---- Manifest -----------------------------------------------------------
const manifest = JSON.parse(read("manifest.webmanifest"));
for (const field of ["name", "short_name", "description", "start_url", "scope", "display"]) {
  assert.ok(manifest[field], "manifest missing " + field);
}
assert.equal(manifest.display, "standalone", "manifest must use standalone display for installability");
assert.equal(manifest.start_url, manifest.scope, "start_url must stay inside the registered scope");
assert.ok(manifest.icons.length >= 2, "manifest needs at least 192 and 512 icons");

const iconSizes = new Map();
for (const icon of manifest.icons) {
  const file = path.join(root, icon.src);
  assert.ok(fs.existsSync(file), "manifest icon missing on disk: " + icon.src);
  const buf = fs.readFileSync(file);
  assert.equal(buf.subarray(0, 8).toString("hex"), "89504e470d0a1a0a", icon.src + " is not a PNG");
  const width = buf.readUInt32BE(16);
  const height = buf.readUInt32BE(20);
  assert.equal(width, height, icon.src + " must be square");
  assert.ok(icon.sizes.includes(width + "x" + height), icon.src + " sizes metadata mismatch");
  iconSizes.set(width, icon);
}
assert.ok(iconSizes.has(192), "need a 192x192 icon");
assert.ok(iconSizes.has(512), "need a 512x512 icon");
assert.ok(manifest.icons.some((i) => i.purpose === "maskable"), "need a maskable icon for Android adaptive icons");

// ---- index.html installability hooks ------------------------------------
const html = read("index.html");
assert.match(html, /rel="manifest" href="manifest\.webmanifest"/, "index.html must link the manifest");
assert.match(html, /rel="apple-touch-icon"/, "index.html must provide an apple-touch-icon for iOS Add to Home Screen");
assert.match(html, /name="apple-mobile-web-app-capable" content="yes"/, "iOS standalone flag missing");
assert.match(html, /name="mobile-web-app-capable" content="yes"/, "Android standalone flag missing");
assert.match(html, /name="theme-color"/, "theme-color missing");
assert.match(html, /id="update-status"/, "service-worker update notice needs a dedicated status element");
assert.match(html, /getElementById\("update-status"\)/, "controllerchange must not overwrite connection status");
assert.doesNotMatch(html, /getElementById\("connection"\).*A new app version is ready/, "update notice must not replace API connection status");
assert.equal(read("public-build/index.html"), html, "production HTML must match source HTML");

// ---- app.js service-worker registration ----------------------------------
const app = read("app.js");
assert.match(app, /serviceWorker" in navigator/, "app.js must feature-detect serviceWorker");
assert.match(app, /navigator\.serviceWorker\.register\("sw\.js\?v=32"\)/, "app.js must register the current versioned service worker");
assert.equal(read("public-build/app.js"), app, "production app.js must match source");
assert.equal(read("public-build/sw.js"), read("sw.js"), "production service worker must match source");
assert.equal(read("public-build/chart.js"), read("chart.js"), "production chart script must match source");
assert.equal(read("public-build/indicators.js"), read("indicators.js"), "production indicator library must match source");

// ---- Service worker security contract ------------------------------------
const sw = read("sw.js");
assert.match(sw, /const CACHE = "nepse-shell-v\d+"/, "cache name must be versioned for invalidation");
assert.match(sw, /self\.skipWaiting\(\)/, "new worker must skip waiting so updates activate");
assert.match(sw, /caches\.delete/, "activate must delete stale caches");
assert.match(sw, /req\.method !== "GET"/, "non-GET requests must never be intercepted");
assert.match(sw, /url\.origin !== self\.location\.origin/, "cross-origin requests must pass through");
assert.match(sw, /startsWith\(SCOPE\)/, "requests outside the app scope (API) must not be cached");
assert.match(sw, /req\.mode === "navigate"/, "navigation must be network-first with shell fallback");
// The fetch handler must not cache API paths: /v1 and /health live outside SCOPE,
// and the handler returns early for anything not under SCOPE.
assert.ok(!/caches\.(open|match|put)\([^)]*v1\//.test(sw), "API responses must never enter the cache");

// ---- Offline shell completeness ------------------------------------------
const shellMatch = sw.match(/const SHELL = \[([\s\S]*?)\];/);
assert.ok(shellMatch, "sw.js must declare a SHELL asset list");
const shellAssets = [...shellMatch[1].matchAll(/"([^"]+)"/g)].map((m) => m[1]);
const htmlAssets = [...html.matchAll(/(?:src|href)="([^"]+\.(?:js|css)(?:\?[^"]*)?)"/g)].map((m) => m[1]);
const build = read("build.mjs");
const copiedAssets = build.match(/for\(const name of \[([^\]]+)\]\)\{/);
assert.ok(copiedAssets, "build must declare shell copy list");
const buildAssets = [...copiedAssets[1].matchAll(/"([^"]+)"/g)].map(m => m[1]);
const filePath = (asset) => asset.split("?")[0];
for (const asset of htmlAssets) {
  const file = filePath(asset);
  assert.ok(buildAssets.includes(file), "index.html asset missing from build copy list: " + asset);
  assert.ok(shellAssets.includes(asset), "index.html asset missing from service-worker SHELL: " + asset);
  assert.ok(fs.existsSync(path.join(root, file)), "shell asset missing on disk: " + asset);
}
for (const asset of shellAssets) {
  if (asset.startsWith("icons/")) continue;
  assert.ok(fs.existsSync(path.join(root, filePath(asset))), "SHELL lists missing file: " + asset);
}
const cacheVersion = sw.match(/const CACHE = "nepse-shell-v(\d+)"/)?.[1];
assert.ok(cacheVersion, "service-worker cache version missing");
const scriptAssets = htmlAssets.filter((item) => /\.js(?:\?|$)/.test(item));
assert.ok(scriptAssets.length > 0, "index.html must load local scripts");
for (const asset of scriptAssets) {
  assert.match(asset, new RegExp("\\?v=" + cacheVersion + "$"), "script URL and service-worker cache release must match: " + asset);
}
assert.ok(shellAssets.includes("manifest.webmanifest"), "manifest must be in the offline shell");

console.log("pwa-contract: all assertions passed (" + shellAssets.length + " shell assets, " + manifest.icons.length + " icons)");
