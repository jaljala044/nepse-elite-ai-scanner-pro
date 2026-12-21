"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = __dirname;
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const app = fs.readFileSync(path.join(root, "app.js"), "utf8");
const chart = fs.readFileSync(path.join(root, "chart.js"), "utf8");
const build = fs.readFileSync(path.join(root, "build.mjs"), "utf8");

for (const id of [
  "api-status",
  "market-health",
  "market-health-note",
  "market-health-detail",
  "market-data-freshness",
  "market-data-freshness-note",
  "connection",
  "equities",
  "reviewed"
]) {
  assert.match(html, new RegExp('id="' + id + '"'), "dashboard is missing #" + id);
}

for (const endpoint of [
  'get("/health")',
  'get("/v1/research/readiness")',
  'get("/v1/market-health")',
  'get("/v1/symbols")'
]) {
  assert.ok(app.includes(endpoint), "dashboard must fetch " + endpoint);
}

assert.ok(
  app.includes('score===null||score===undefined?"UNKNOWN":String(score)'),
  "null market-health score must remain UNKNOWN"
);
assert.ok(
  app.includes('d.production_recommendations_enabled===true?"Enabled":"Disabled"'),
  "recommendation state must follow backend authorization"
);
assert.ok(
  app.includes('d.ranking_enabled===true?"ON":"OFF"'),
  "ranking state must follow backend authorization"
);

assert.equal(html.split('href="phase1-shell.css"').length - 1, 1, "Phase 1 stylesheet must be loaded exactly once");
assert.equal(html.split('src="phase1-shell.js"').length - 1, 1, "Phase 1 shell script must be loaded exactly once");
for (const id of ["chart-zoom-in", "chart-zoom-out", "chart-zoom-reset", "chart-zoom-status"]) assert.ok(html.includes('id="' + id + '"'), "chart zoom control missing #" + id);
assert.ok(chart.includes("function zoomBy") && chart.includes("function resetZoom"), "chart zoom handlers must exist");
assert.equal(html.split('src="broker-layouts.js"').length - 1, 1, "Broker layout module must be loaded exactly once");
for (const id of ["broker-layout-name", "broker-layout-save", "broker-layout-list", "broker-layout-load", "broker-layout-delete", "broker-layout-status"]) {
  assert.ok(html.includes('id="' + id + '"'), "broker research layout control is missing #" + id);
}
assert.ok(build.includes('"broker-layouts.js"'), "production build must include broker layouts");

const shellSource = fs.readFileSync(path.join(root, "phase1-shell.js"), "utf8");
const tabsSource = fs.readFileSync(path.join(root, "stock-detail-tabs.js"), "utf8");
assert.equal(html.split('src="stock-detail-tabs.js"').length - 1, 1, "Selected-stock tabs must be loaded exactly once");
for (const label of ["Overview", "Chart", "Fundamental", "Technical", "AI Analysis", "Broker", "News"]) assert.ok(html.includes(">" + label + "</button>"), "selected-stock tab missing " + label);
assert.ok(shellSource.includes("function selectSymbol") && shellSource.includes("!symbols.has(symbol)"), "shared symbol selection must validate candidate membership");
assert.ok(shellSource.includes('new CustomEvent("nepse:symbol-open"'), "shared selection must notify selected-stock views");
assert.ok(tabsSource.includes("ArrowRight") && tabsSource.includes("ArrowLeft") && tabsSource.includes("Home") && tabsSource.includes("End"), "tabs must support keyboard navigation");
assert.ok(tabsSource.includes("UNKNOWN — no verified, point-in-time issuer financial-report feed"), "fundamentals must fail closed without verified evidence");

const packageJson = JSON.parse(fs.readFileSync(path.join(root, "package.json"), "utf8"));
assert.equal(
  packageJson.scripts.check.split("node --check phase1-shell.js").length - 1,
  1,
  "Phase 1 shell syntax check must be registered exactly once"
);

console.log("Dashboard API contract smoke checks passed.");

const vm = require("node:vm");
const shell = fs.readFileSync(path.join(root, "phase1-shell.js"), "utf8");
async function exerciseSearch(payload, expected, expectedMessage) {
  const status = {textContent:"", hidden:true};
  const options = {children:[], replaceChildren(fragment){this.children = fragment ? fragment.children : [];}};
  const input = {value:""};
  const form = {setAttribute(){}, querySelector(s){return s==="input"?input:s==="datalist"?options:status;}, addEventListener(){}};
  let endpoint;
  const document = {
    querySelector(s){return s==="header"?{append(){}}:{querySelectorAll(){return [];}};},
    body:{classList:{add(){}}},
    getElementById(){return null;},
    createElement(tag){return tag==="form"?form:{};},
    createDocumentFragment(){return {children:[],append(o){this.children.push(o);}};}
  };
  vm.runInNewContext(shell,{document,window:{},AbortSignal,fetch:async url=>{endpoint=url;return {ok:true,json:async()=>payload};}});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(endpoint,"/v1/universe");
  assert.deepEqual(options.children.map(x=>x.value),expected);
  assert.match(status.textContent,expectedMessage);
}
(async()=>{
  const valid={manifest_structurally_validated:true,promotion_allowed:false,membership_authoritatively_verified:false,record_count:2,symbols:["NABIL","CFCL"]};
  await exerciseSearch(valid,["CFCL","NABIL"],/secondary snapshot; historical data may be unavailable/);
  await exerciseSearch({...valid,promotion_allowed:true},[],/unavailable/);
  await exerciseSearch({...valid,symbols:["NABIL","NABIL"]},[],/unavailable/);
  await exerciseSearch({...valid,record_count:3},[],/unavailable/);
  await exerciseSearch({...valid,symbols:["NABIL","<invalid>"]},[],/unavailable/);
})().catch(error=>{console.error(error);process.exitCode=1;});
