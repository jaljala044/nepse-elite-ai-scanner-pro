"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = __dirname;
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const app = fs.readFileSync(path.join(root, "app.js"), "utf8");

const portfolio = fs.readFileSync(path.join(root, "portfolio.js"), "utf8");
const portfolioIds = new Set(
  [...portfolio.matchAll(/byId\(["']([^"']+)["']\)/g)].map(match => match[1])
);
for (const id of ["portfolio-create-name", "portfolio-edit-name"]) portfolioIds.add(id);
for (const id of portfolioIds) {
  assert.match(html, new RegExp('id="' + id + '"'), "portfolio.js requires #" + id);
}
assert.match(html, /<div id="portfolio-entry" hidden>/,
  "portfolio-only controls must remain hidden until an owner-scoped portfolio is selected");
assert.ok(html.indexOf('id="portfolio-create"') < html.indexOf('id="portfolio-entry"'),
  "portfolio creation must remain available when the account has no portfolios");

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

const stockDetails = fs.readFileSync(path.join(root, "stock-details.js"), "utf8");
const stockDetailsBuild = fs.readFileSync(
  path.join(root, "public-build", "stock-details.js"), "utf8"
);
for (const [name, source] of [
  ["source", stockDetails],
  ["public build", stockDetailsBuild]
]) {
  const symbolOpen = source.slice(source.indexOf('document.addEventListener("nepse:symbol-open"'));
  assert.ok(symbolOpen.includes("if(pending)pending.abort()"),
    name + " must abort an in-flight daily-history request on symbol change");
  assert.ok(symbolOpen.includes("pending=null"),
    name + " must clear the prior daily-history request handle");
  assert.ok(symbolOpen.includes("historyRequestGeneration++"),
    name + " must fence late daily-history responses");
  assert.ok(symbolOpen.includes('el("sd-chart-container").replaceChildren()'),
    name + " must clear the prior symbol's daily chart");
}

console.log("Dashboard API contract smoke checks passed.");
