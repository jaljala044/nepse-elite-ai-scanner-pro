"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const root = __dirname;
const workerSource = fs.readFileSync(path.join(root, "service-worker.js"), "utf8");
const page = fs.readFileSync(path.join(root, "index.html"), "utf8");
const manifest = JSON.parse(fs.readFileSync(path.join(root, "manifest.webmanifest"), "utf8"));
const build = fs.readFileSync(path.join(root, "build.mjs"), "utf8");

function createWorkerHarness() {
  const listeners = {};
  const stored = new Map();
  const deleted = [];
  let cacheName = null;
  const cache = {
    async addAll(urls) {
      for (const url of urls) stored.set(String(url), { url:String(url), shell:true });
    },
    async match(request) {
      const key = typeof request === "string" ? request : request.url;
      return stored.get(key) || null;
    },
    async put(request, response) {
      stored.set(typeof request === "string" ? request : request.url, response);
    }
  };
  const caches = {
    async open(name) { cacheName = name; return cache; },
    async keys() { return ["old-cache", "nepse-terminal-shell-v0", cacheName]; },
    async delete(name) { deleted.push(name); return true; },
    async match(request) { return cache.match(request); }
  };
  const self = {
    registration:{scope:"https://app.example.test/terminal/"},
    clients:{claim:async()=>{}},
    skipWaiting:async()=>{},
    addEventListener(type, handler) { (listeners[type] ||= []).push(handler); }
  };
  vm.runInNewContext(workerSource, {
    self, caches, URL,
    fetch:async request => ({ok:true,type:"basic",url:request.url,clone(){return this;}})
  });
  return {listeners,caches,cache,stored,deleted,get cacheName(){return cacheName;}};
}

async function main() {
  assert.match(page, /rel="manifest" href="\.\/manifest\.webmanifest"/);
  assert.match(page, /src="pwa\.js" defer/);
  assert.match(page, /id="pwa-install"/);
  assert.match(build, /"service-worker\.js"/);
  assert.match(build, /"manifest\.webmanifest"/);
  assert.match(build, /"app-icon\.svg"/);
  assert.equal(manifest.start_url, "./");
  assert.equal(manifest.scope, "./");
  assert.equal(manifest.display, "standalone");
  assert.ok(manifest.icons.some(icon => icon.src === "./app-icon.svg"));
  assert.ok(manifest.icons.some(icon => icon.src === "./app-icon-192.png" && icon.sizes === "192x192" && icon.type === "image/png"));
  assert.ok(manifest.icons.some(icon => icon.src === "./app-icon-512.png" && icon.sizes === "512x512" && icon.type === "image/png"));

  const worker = createWorkerHarness();
  let installPromise;
  worker.listeners.install[0]({waitUntil(value){installPromise=value;}});
  await installPromise;
  assert.equal(worker.cacheName, "nepse-terminal-shell-v1");

  const cachedUrls = [...worker.stored.keys()];
  assert.ok(cachedUrls.some(url => url.endsWith("/terminal/index.html")));
  assert.ok(cachedUrls.some(url => url.endsWith("/terminal/chart.js")));
  assert.ok(cachedUrls.some(url => url.endsWith("/terminal/app-icon-192.png")));
  assert.ok(cachedUrls.some(url => url.endsWith("/terminal/app-icon-512.png")));
  assert.ok(cachedUrls.some(url => url.endsWith("/terminal/vendor/lightweight-charts.standalone.production.mjs")));
  assert.ok(cachedUrls.every(url => new URL(url).origin === "https://app.example.test"));
  assert.ok(cachedUrls.every(url => !new URL(url).pathname.startsWith("/v1/")));
  assert.ok(cachedUrls.every(url => !new URL(url).search));

  let activationPromise;
  worker.listeners.activate[0]({waitUntil(value){activationPromise=value;}});
  await activationPromise;
  assert.ok(worker.deleted.includes("nepse-terminal-shell-v0"));
  assert.ok(!worker.deleted.includes("old-cache"));

  const apiEvent = {
    request:{method:"GET",mode:"cors",url:"https://app.example.test/v1/market-health"},
    respondWith(){throw new Error("API requests must not be intercepted or cached");}
  };
  worker.listeners.fetch[0](apiEvent);

  const postEvent = {
    request:{method:"POST",mode:"cors",url:"https://app.example.test/terminal/transactions"},
    respondWith(){throw new Error("Non-GET requests must not be intercepted");}
  };
  worker.listeners.fetch[0](postEvent);

  let assetResponse;
  worker.listeners.fetch[0]({
    request:{method:"GET",mode:"cors",url:"https://app.example.test/terminal/styles.css"},
    respondWith(value){assetResponse=value;}
  });
  const asset = await assetResponse;
  assert.equal(asset.url, "https://app.example.test/terminal/styles.css");

  let navigationResponse;
  const offlineWorker = createWorkerHarness();
  const offlineListeners = {};
  vm.runInNewContext(workerSource, {
    self:{registration:{scope:"https://app.example.test/terminal/"},clients:{claim:async()=>{}},skipWaiting:async()=>{},addEventListener(type,handler){(offlineListeners[type] ||= []).push(handler);}},
    caches:offlineWorker.caches, URL,
    fetch:async()=>{throw new Error("offline");}
  });
  let offlineInstall;
  offlineListeners.install[0]({waitUntil(value){offlineInstall=value;}});
  await offlineInstall;
  offlineListeners.fetch[0]({
    request:{method:"GET",mode:"navigate",url:"https://app.example.test/terminal/"},
    respondWith(value){navigationResponse=value;}
  });
  const fallback = await navigationResponse;
  assert.equal(fallback.url, "https://app.example.test/terminal/index.html");

  console.log("PWA shell privacy tests passed: install, activation cleanup, static assets, offline navigation, and no API/POST caching.");
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
