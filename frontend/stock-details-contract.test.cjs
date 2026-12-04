"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = __dirname;
const read = name => fs.readFileSync(path.join(root, name), "utf8");
const html = read("index.html");
const controller = read("stock-details.js");
const build = read("build.mjs");
const worker = read("sw.js");

// Browser DOM contract: controller must bind to the section actually rendered.
assert.match(html, /<section id="stock-details"/,
  "dashboard must expose the stock-details section");
assert.match(controller, /el\("stock-details"\)/,
  "stock-details controller must bind to #stock-details");
assert.doesNotMatch(controller, /el\("stock-details-section"\)/,
  "controller must not query the obsolete section ID");

// The production build and PWA precache must both include every loaded script.
assert.match(html, /src="stock-details\.js"/,
  "dashboard must load stock-details.js");
assert.match(build, /"stock-details\.js"/,
  "production build must copy stock-details.js");
assert.match(worker, /"stock-details\.js"/,
  "PWA shell must precache stock-details.js");

// The symbol hook must call the captured original opener exactly once and
// must not re-enter the wrapper through window.__nepseOpenSymbol.
assert.match(controller, /const openProfile = window\.__nepseOpenSymbol/);
assert.match(controller, /if \(invokeProfile && typeof openProfile === "function"\) openProfile\(symbol\)/);
assert.match(controller, /window\.openStockDetails\(symbol, false\)/);
assert.doesNotMatch(controller, /window\.openStockDetails\s*=\s*function[\s\S]*?window\.__nepseOpenSymbol\(symbol\)/,
  "openStockDetails must not invoke the wrapped symbol hook recursively");

console.log("Stock-details DOM, build, PWA and symbol-hook contracts passed.");
