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
  "private portfolio data must not be persisted in durable browser storage");
assert.match(js, /sessionStorage\.setItem\(PENDING_TX_KEY, JSON\.stringify\(\{ key: state\.transactionKey, portfolioId \}\)\)/,
  "only the opaque idempotency key and target portfolio identity may survive a reload");
assert.doesNotMatch(js, /sessionStorage\.setItem\([^,]+,\s*JSON\.stringify\(\s*(body|transaction|payload)/i,
  "transaction payloads must never be persisted in browser storage");
assert.match(js, /const targetPortfolioId = state\.activeId/,
  "writes must capture their intended portfolio before awaiting");
assert.match(js, /state\.transactionPortfolioId !== targetPortfolioId/,
  "pending transaction retries must remain bound to their original portfolio");
assert.match(js, /const readbackConfirmed = await refresh\(targetPortfolioId\)/,
  "write acknowledgement must be followed by readback of the exact target portfolio");
assert.ok(js.indexOf("clearPendingTransaction();") > js.indexOf("const readbackConfirmed = await refresh(targetPortfolioId)"),
  "idempotency identity must only clear after exact ledger readback succeeds");
assert.match(js, /Write acknowledged, but exact-portfolio ledger readback is not confirmed/,
  "failed readback must not be reported as transaction success");
assert.match(html, /Market value and unrealized P&amp;L remain UNKNOWN/,
  "market valuation must remain UNKNOWN without eligible price evidence");
assert.match(html, /Transactions are append-only/,
  "UI must explain the immutable transaction ledger");
console.log("Private portfolio web contract checks passed.");
