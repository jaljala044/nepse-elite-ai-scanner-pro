"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = __dirname;
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const app = fs.readFileSync(path.join(root, "app.js"), "utf8");
const shell = fs.readFileSync(path.join(root, "phase1-shell.js"), "utf8");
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
assert.ok(shell.includes('"broker-context-symbol", "news-symbol"'), "shared selection must reach broker context and company news");
assert.ok(shell.includes('nepse:symbol-open'), "symbol selection must notify dependent views");
assert.ok(tabs.includes('ArrowRight') && tabs.includes('ArrowLeft') && tabs.includes('Home') && tabs.includes('End'), "tabs must support keyboard navigation");
assert.ok(tabs.includes('UNKNOWN — no verified, point-in-time issuer financial-report feed'), "fundamentals must fail closed without verified report evidence");


const packageJson = JSON.parse(fs.readFileSync(path.join(root, "package.json"), "utf8"));
assert.equal(
  packageJson.scripts.check.split("node --check phase1-shell.js").length - 1,
  1,
  "Phase 1 shell syntax check must be registered exactly once"
);

console.log("Dashboard API contract smoke checks passed.");
