"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = __dirname;
const html = fs.readFileSync(path.join(root, "index.html"), "utf8");
const js = fs.readFileSync(path.join(root, "portfolio.js"), "utf8");
for (const id of [
  "portfolio-create-form", "portfolio-create-name", "portfolio-select",
  "portfolio-management", "portfolio-rename-form", "portfolio-archive",
  "portfolio-transaction-form", "portfolio-tx-symbol", "portfolio-tx-side",
  "portfolio-tx-quantity", "portfolio-tx-price", "portfolio-tx-fees",
  "portfolio-tx-date", "portfolio-preference-form", "portfolio-pref-horizon",
  "portfolio-pref-risk", "portfolio-form-status", "portfolio-breakeven-symbol", "portfolio-sell-fee-bps", "portfolio-sell-tax-bps", "portfolio-fixed-sell-fee", "portfolio-breakeven-result"
]) {
  assert.match(html, new RegExp('id="' + id + '"'), "missing portfolio control #" + id);
}
for (const contract of [
  'method = "GET"', 'method: "POST"', 'method: "PATCH"', 'method: "DELETE"',
  'method: "PUT"', 'credentials: "same-origin"', 'cache: "no-store"',
  'idempotency_key:', 'textContent', 'positions.valuation_note'
]) assert.ok(js.includes(contract), "missing portfolio workflow contract: " + contract);
assert.doesNotMatch(js, /localStorage|sessionStorage/,
  "private portfolio data must not be persisted in browser storage");
assert.match(html, /Market value and unrealized P&amp;L remain UNKNOWN/,
  "market valuation must remain UNKNOWN without eligible price evidence");
assert.match(html, /Transactions are append-only/,
  "UI must explain the immutable transaction ledger");
console.log("Private portfolio web contract checks passed.");
