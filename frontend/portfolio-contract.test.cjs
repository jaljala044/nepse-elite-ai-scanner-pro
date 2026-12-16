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
  "portfolio-pref-risk", "portfolio-form-status"
]) {
  assert.match(html, new RegExp('id="' + id + '"'), "missing portfolio control #" + id);
}
for (const contract of [
  'method = "GET"', 'method: "POST"', 'method: "PATCH"', 'method: "DELETE"',
  'method: "PUT"', 'credentials: "same-origin"', 'cache: "no-store"',
  'idempotency_key:', 'textContent', 'positions.valuation_note'
]) assert.ok(js.includes(contract), "missing portfolio workflow contract: " + contract);
assert.doesNotMatch(js, /localStorage/,
  "private portfolio data must not be persisted in local storage");
assert.match(js, /sessionStorage\.getItem\(PENDING_TX_KEY\)/,
  "opaque transaction idempotency identity must survive a same-tab reload");
assert.match(js, /sessionStorage\.setItem\(PENDING_TX_KEY, key\)/,
  "pending retry identity must be persisted without transaction or portfolio contents");
assert.match(js, /state\.transactionDraftPortfolioId \|\| state\.activeId/,
  "transaction submission must retain its original portfolio target");
assert.match(js, /targetPortfolioId !== state\.activeId/,
  "portfolio switching after draft entry must reject silent retargeting");
assert.match(js, /await loadPortfolio\(targetPortfolioId, targetGeneration\)/,
  "write acknowledgement must be followed by exact-target ledger readback");
assert.match(js, /completePendingTransactionKey\(\)/,
  "idempotency identity may rotate only after successful ledger readback");
assert.match(html, /Market value and unrealized P&amp;L remain UNKNOWN/,
  "market valuation must remain UNKNOWN without eligible price evidence");
assert.match(html, /Transactions are append-only/,
  "UI must explain the immutable transaction ledger");
console.log("Private portfolio web contract checks passed.");
