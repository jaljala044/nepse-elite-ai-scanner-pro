"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = __dirname;
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const app = fs.readFileSync(path.join(root, "app.js"), "utf8");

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

const packageJson = JSON.parse(fs.readFileSync(path.join(root, "package.json"), "utf8"));
assert.equal(
  packageJson.scripts.check.split("node --check phase1-shell.js").length - 1,
  1,
  "Phase 1 shell syntax check must be registered exactly once"
);


const htmlIds = new Set([...html.matchAll(/\\bid="([^"]+)"/g)].map(match => match[1]));
const duplicateIds = [...html.matchAll(/\\bid="([^"]+)"/g)].map(match => match[1])
  .filter((id, index, all) => all.indexOf(id) !== index);
assert.deepEqual(duplicateIds, [], "dashboard HTML must not duplicate element IDs");

const scriptPaths = [...html.matchAll(/<script[^>]+src="([^"]+)"/g)]
  .map(match => match[1])
  .filter(source => !/^https?:\\/\\//.test(source));
const dynamicContracts = new Map([
  ["phase1-search-status", { source: "phase1-shell.js", marker: 'id="phase1-search-status"' }]
]);
for (const source of scriptPaths) {
  const script = fs.readFileSync(path.join(root, source), "utf8");
  const references = [];
  for (const pattern of [
    /(?:byId|element|el|getElementById)\\(\\s*["']([^"']+)["']\\s*\\)/g,
    /querySelector\\(\\s*["']#([A-Za-z][\\w-]*)["']\\s*\\)/g
  ]) {
    for (const match of script.matchAll(pattern)) references.push(match[1]);
  }
  for (const id of new Set(references)) {
    if (htmlIds.has(id)) continue;
    const dynamic = dynamicContracts.get(id);
    assert.ok(dynamic && dynamic.source === source && script.includes(dynamic.marker),
      source + " references missing dashboard element #" + id);
  }
}
for (const [id, contract] of dynamicContracts) {
  const script = fs.readFileSync(path.join(root, contract.source), "utf8");
  assert.ok(script.includes(contract.marker), "dynamic dashboard element #" + id + " must be created by its owning script");
}

console.log("Dashboard API and DOM contract smoke checks passed.");
