"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = __dirname;
const drawing = fs.readFileSync(path.join(root, "chart-drawing-tools.js"), "utf8");
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const build = fs.readFileSync(path.join(root, "build.mjs"), "utf8");
const chart = fs.readFileSync(path.join(root, "chart.js"), "utf8");
const requiredTools = [
  "trend","ray","extended","horizontal","h-ray","vertical","info-line","angle",
  "channel","disjoint-channel","reg-channel","flat-channel","fib","fib-ext","fib-fan","fib-arc","fib-circle","fib-channel","fib-speed","fib-wedge","fib-time",
  "rectangle","rotated-rectangle","ellipse","triangle","polygon","polyline","brush",
  "price-range","date-range","date-price","forecast-range","bar-pattern","long","short",
  "text","anchored-text","price-label","arrow","callout","flag","icon","pin","image",
  "sr-zone","sd-zone","order-block","breaker-block","mitigation-block","fvg","ifvg","liquidity","pd-array","inducement","swing","structure",
  "elliott","elliott-abc","abcd","xabcd","three-drives","cypher","hs"
];
for (const tool of requiredTools) assert.ok(drawing.includes('"'+tool+'"'), "missing drawing tool: "+tool);
for (const behavior of [
  'localStorage.setItem(key()', 'localStorage.getItem(key()', 'pointermove',
  'pointerup', 'data-handle', 'function styleSelected', 'function history',
  'function reorder', 'function beginDrag', 'nepse-chart-data',
  'extendLeft', 'extendRight', 'STORE+S.symbol', 'panel.insertBefore(toolbar,wrap)',
  'flat-channel', 'S.lastStored', 'drawings changed in another tab', 'nextSymbol',
  'ev.detail.symbol', 'suppressClick', 'pointercancel', 'points.length!==required()',
  'p.date<S.rows[0].date', 'dateDelta'
]) assert.ok(drawing.includes(behavior), "missing drawing behavior: "+behavior);
assert.ok(!drawing.includes('d.frame===S.frame'), "drawings must remain visible across timeframes");
assert.ok(html.includes('src="chart-drawing-tools.js"'), "drawing module must load in the app");
assert.ok(build.includes('"chart-drawing-tools.js"'), "drawing module must be included in production build");
assert.ok(chart.includes("frame,symbol"), "chart data event must publish the loaded symbol identity");
console.log("Chart drawing toolkit contract: "+requiredTools.length+" tools and persistence/editing contracts passed.");
