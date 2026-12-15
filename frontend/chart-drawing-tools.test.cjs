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
  'localStorage.setItem(session.key,next)', 'localStorage.getItem(storageKey)', 'pointermove',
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


/* Exercise the actual rendering/translation expressions from the drawing module.
 * These are narrow geometry checks, not browser interaction acceptance. */
const vm = require("node:vm");
const fan = drawing.match(/case "fib-fan":case "fib-speed":case "fib-wedge":\{([^}]+\}\);)break;\}/);
assert.ok(fan, "Fibonacci guide renderer must be present");
function fanLines(x1,y1,x2,y2) {
  const lines = [];
  vm.runInNewContext(fan[1], {x1,y1,x2,y2,line:(...args)=>lines.push(args)});
  return lines;
}
assert.deepEqual(fanLines(10,20,30,60).at(-1), [10,20,30,60]);
assert.notDeepEqual(fanLines(10,20,30,60), fanLines(10,20,40,80));
const translation = drawing.match(/const move=(old=>\(\{date:shift===0\?old\.date:[^\n]+?price:old\.price\+delta\}\));/);
assert.ok(translation, "canonical anchor translation must be present");
function translate(old, shift, dateDelta, delta) {
  return vm.runInNewContext(translation[1], {shift,dateDelta,delta})(old);
}
const anchor = {date:"2026-11-03",price:100};
const vertical = translate(anchor,0,0,5);
assert.equal(vertical.date,anchor.date);
assert.equal(vertical.price,105);
const horizontal = translate(anchor,7,7*86400000,0);
assert.equal(horizontal.date,"2026-11-10");
assert.equal(horizontal.price,100);
assert.ok(drawing.includes("i===S.drag.handle?move(v):v"));

assert.ok(drawing.includes('navigator.locks.request(session.key,{mode:"exclusive"}'));
assert.ok(drawing.includes('readStored(session.key,session.symbol)!==session.expected'));
assert.ok(drawing.includes('session.queue=session.queue.then'));
assert.ok(drawing.includes('if(storageSession===session)'));
assert.ok(drawing.includes('Safe cross-tab storage unavailable'));
