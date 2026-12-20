"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = __dirname;
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const app = fs.readFileSync(path.join(root, "app.js"), "utf8");
const shellForTabs = fs.readFileSync(path.join(root, "phase1-shell.js"), "utf8");
const tabs = fs.readFileSync(path.join(root, "stock-detail-tabs.js"), "utf8");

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
assert.equal(html.split('src="stock-detail-tabs.js"').length - 1, 1, "Selected-stock tabs must be loaded exactly once");
for (const label of ["Overview", "Chart", "Fundamental", "Technical", "AI Analysis", "Broker", "News"]) {
  assert.ok(html.includes(">" + label + "</button>"), "selected-stock tab is missing " + label);
}
assert.ok(shellForTabs.includes('"broker-context-symbol", "news-symbol"'), "shared selection must reach broker context and company news");
assert.ok(shellForTabs.includes("nepse:symbol-open"), "symbol selection must notify dependent views");
assert.ok(tabs.includes("ArrowRight") && tabs.includes("ArrowLeft") && tabs.includes("Home") && tabs.includes("End"), "tabs must support keyboard navigation");
assert.ok(tabs.includes("UNKNOWN — no verified, point-in-time issuer financial-report feed"), "fundamentals must fail closed without verified report evidence");

const shellSource = fs.readFileSync(path.join(root, "phase1-shell.js"), "utf8");
assert.match(shellSource, /for \(const id of \["chart-symbol", "broker-symbol", "broker-context-symbol", "news-symbol", "scan-symbols"\]\)/,
  "dashboard symbol handoff must update every dependent panel");
assert.match(shellSource, /field\.dispatchEvent\(new Event\("input", \{bubbles:true\}\)\)/,
  "dashboard symbol handoff must use input invalidation paths");
assert.ok(shellSource.includes('document.dispatchEvent(new CustomEvent("nepse:symbol-open"'),
  "dashboard symbol handoff must notify selected-stock tabs");
assert.ok(shellSource.indexOf('field.dispatchEvent(new Event("input"') <
  shellSource.indexOf('const load = document.getElementById("chart-load")'),
  "dependent panels must invalidate before chart history loads");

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
  const fields = Object.fromEntries(
    ["chart-symbol", "broker-symbol", "broker-context-symbol", "news-symbol", "scan-symbols"]
      .map(id => [id, {value:"", listeners:{}, addEventListener(type, fn){this.listeners[type]=fn;},
        dispatchEvent(event){this.lastEvent=event;return true;}}])
  );
  const documentEvents = [];
  const document = {
    querySelector(s){return s==="header"?{append(){}}:{querySelectorAll(){return [];}};},
    getElementById(id){return fields[id] || null;},
    dispatchEvent(event){documentEvents.push(event);return true;},
    body:{classList:{add(){}}},
    createElement(tag){return tag==="form"?form:{};},
    createDocumentFragment(){return {children:[],append(o){this.children.push(o);}};}
  };
  class FakeEvent {constructor(type, options){this.type=type;this.bubbles=options?.bubbles===true;}}
  class FakeCustomEvent extends FakeEvent {constructor(type, options){super(type, options);this.detail=options?.detail;}}
  vm.runInNewContext(shell,{document,window:{},AbortSignal,Event:FakeEvent,CustomEvent:FakeCustomEvent,
    fetch:async url=>{endpoint=url;return {ok:true,json:async()=>payload};}});
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(endpoint,"/v1/universe");
  assert.deepEqual(options.children.map(x=>x.value),expected);
  assert.match(status.textContent,expectedMessage);
  if (expected.length) {
    fields["chart-symbol"].value = expected[0];
    fields["chart-symbol"].listeners.change({currentTarget:fields["chart-symbol"]});
    for (const id of ["chart-symbol", "broker-symbol", "broker-context-symbol", "news-symbol", "scan-symbols"]) {
      assert.equal(fields[id].value, expected[0], "shared selection must update " + id);
      if (id !== "chart-symbol") assert.equal(fields[id].lastEvent?.type, "input", id + " must use its input invalidation path");
    }
    assert.deepEqual(documentEvents.map(event=>event.type), ["nepse:symbol-open"]);
    assert.equal(documentEvents[0].detail.symbol, expected[0]);
    assert.deepEqual(Object.keys(documentEvents[0].detail), ["symbol"]);
  }
}
(async()=>{
  const valid={manifest_structurally_validated:true,promotion_allowed:false,membership_authoritatively_verified:false,record_count:2,symbols:["NABIL","CFCL"]};
  await exerciseSearch(valid,["CFCL","NABIL"],/secondary snapshot; historical data may be unavailable/);
  await exerciseSearch({...valid,promotion_allowed:true},[],/unavailable/);
  await exerciseSearch({...valid,symbols:["NABIL","NABIL"]},[],/unavailable/);
  await exerciseSearch({...valid,record_count:3},[],/unavailable/);
  await exerciseSearch({...valid,symbols:["NABIL","<invalid>"]},[],/unavailable/);
})().catch(error=>{console.error(error);process.exitCode=1;});
