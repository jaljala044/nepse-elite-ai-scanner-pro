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
assert.match(js, /request\("\/v1\/portfolios\/transactions\/reconcile-ledger",\s*\{\s*method:\s*"POST",\s*body:\s*\{\s*idempotency_key:\s*pending\.key/,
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

for (const id of [
  "portfolio-alert-form", "portfolio-alert-symbol", "portfolio-alert-type",
  "portfolio-alert-threshold", "portfolio-alert-volume", "portfolio-alert-indicator",
  "portfolio-alert-period", "portfolio-alert-direction", "portfolio-alert-level",
  "portfolio-alert-enabled", "portfolio-alert-rules",
  "portfolio-archived-alerts-load", "portfolio-archived-alerts-select",
  "portfolio-archived-alert-rules"
]) assert.match(html, new RegExp('id="' + id + '"'), "missing alert control #" + id);
for (const contract of [
  '"/alerts"', 'method: "POST"', 'method: "PATCH"', 'method: "DELETE"',
  'disabled_until_verified_market_feed', 'notification_delivery_enabled !== false',
  'Evaluation disabled; notifications disabled.'
]) assert.ok(js.includes(contract), "missing alert UI safety contract: " + contract);
assert.doesNotMatch(js, /innerHTML|insertAdjacentHTML/,
  "portfolio and alert content must be rendered through text-safe DOM APIs");

console.log("Private portfolio web contract checks passed.");

assert.match(js, /touchOption\.hidden = type === "indicator_cross"/,
  "indicator-cross rules must not expose the unsupported Touch direction");
assert.match(js, /alertDraftPortfolioId/,
  "alert drafts must remain bound to the portfolio selected when editing began");
assert.match(js, /const refreshed = await refresh\(target\)/,
  "alert toggle/delete/create must check the post-write portfolio readback result");
assert.match(js, /state\.generation !== generation \+ 1/,
  "stale alert completions must not update a newer portfolio selection");
assert.match(js, /alerts = await request\("\/v1\/portfolios\/" \+ encoded \+ "\/alerts"\)/,
  "alert endpoint must be fetched separately from core portfolio readback");
assert.match(js, /Alert settings are temporarily unavailable/,
  "alert endpoint failure must not hide the ledger or other core portfolio data");
assert.match(js, /alertCreateAttempt/,
  "uncertain alert creates must retain a retry identity until exact readback succeeds");
assert.match(js, /idempotency_key: state\\.alertCreateAttempt\\.key/,
  "alert create requests must send the stable idempotency token");
assert.match(js, /v1\\/portfolios\\/archived/,
  "owners must be able to discover archived portfolios for alert cleanup");
assert.match(js, /Delete archived alert rule/,
  "owners must be able to reclaim alert quota from archived portfolios");
assert.match(js, /"portfolio-alert-form"/,
  "authentication loss must reset unsaved private alert drafts");
assert.match(html, /id="portfolio-alert-status"/,
  "alert endpoint availability must be communicated independently of ledger status");

assert.match(html, /id="chart-period-supertrend"/,
  "portfolio UI changes must preserve the Supertrend period control used by saved layouts");
assert.match(html, /id="chart-supertrend-multiplier"/,
  "portfolio UI changes must preserve the Supertrend multiplier control used by saved layouts");
