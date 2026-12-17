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
assert.doesNotMatch(js, /localStorage/,
  "private portfolio contents must not be persisted in durable browser storage");
assert.match(js, /persistPendingTransactions\(nextEntries\)/,
  "account-scoped and legacy opaque retry identities must be persisted without private portfolio data");
assert.match(js, /pending = state\.pendingTransaction \|\| \{ key: idempotencyKey\(\), portfolio_id: targetPortfolioId \};/,
  "new retry envelopes must begin with only the opaque key and portfolio target before account scoping");
assert.match(js, /transactionDraftPortfolioId/,
  "transaction draft must remain bound to the portfolio selected when editing began");
assert.match(js, /preferenceDraftPortfolioId/,
  "preference draft must remain bound to the portfolio selected when editing began");
assert.match(js, /reconcile-ledger/,
  "uncertain transaction writes must use the authenticated body-based ledger reconciliation path");
assert.match(js, /reconcile-ledger/,
  "active and archived transaction recovery must verify the exact owner-scoped ledger by opaque key");
assert.doesNotMatch(js, /[?&]idempotency_key\s*=/,
  "opaque retry keys must not be placed in request URLs");
assert.doesNotMatch(js, /\/v1\/portfolios\/transactions\/idempotency(?:\/|\?)/,
  "reconciliation must not expose opaque retry keys in GET path or query routes");
assert.match(js, /const path = "\/v1\/portfolios\/transactions\/reconcile-ledger"/,
  "reconciliation endpoint must be the body-only ledger route");
assert.match(js, /request\(path,\s*\{method:"POST",body:\{idempotency_key:pending\.key\}\}\)/,
  "reconciliation must send the opaque key only in a same-origin POST body");
assert.match(js, /typeof recovery\?\.archived === "boolean"/,
  "active and archived ledger fallback must require an explicit server archive state");
assert.match(js, /item\.horizon === expectedPreference\.horizon\s*&&\s*item\.risk_preference === expectedPreference\.risk_preference/,
  "preference success must verify exact saved values, not only the symbol");
assert.match(js, /if \(error\.status === 404\)/,
  "structured 404 reconciliation responses must permit a safe retry of the original pending identity");
assert.match(js, /exact owner-scoped ledger readback/,
  "write acknowledgement must not be reported as successful ledger readback");
assert.match(js, /clearRecoveredDraftIfMatches/,
  "reconciliation must retire an unchanged submitted draft after verifying the committed transaction");
assert.match(js, /account_scope: state\.accountScope/,
  "pending retry identities must be scoped to the authenticated account");
assert.match(js, /__legacy_pending/,
  "valid v1 retry identities must be preserved and reconciled without cross-account binding");
assert.match(js, /pending\.legacy/,
  "legacy retry keys must remain separate from scoped identities until owner verification");
assert.match(html, /Market value and unrealized P&amp;L remain UNKNOWN/,
  "market valuation must remain UNKNOWN without eligible price evidence");
assert.match(html, /Transactions are append-only/,
  "UI must explain the immutable transaction ledger");
console.log("Private portfolio web contract checks passed.");
