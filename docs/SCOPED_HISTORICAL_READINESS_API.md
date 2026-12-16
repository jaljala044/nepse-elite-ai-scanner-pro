# Scoped historical readiness API

**Issue:** #20  
**Status:** research-only diagnostic boundary; no backtest, training, canonical admission or trade authorization.

## Request

`POST /v1/research/scoped-history`

The existing `BrokerResearchSecurity` middleware protects this route. Set the server-side `NEPSE_BROKER_RESEARCH_TOKEN` and send exactly one bearer token. The middleware applies its existing body-size, rate-limit and private/no-store response controls.

Example request:

```json
{
  "symbol": "NABIL",
  "available_as_of": "2026-11-30T12:00:00Z",
  "years": 3
}
```

Only `symbol`, a timezone-aware point-in-time cutoff, and the 3- or 5-year window are accepted. Extra fields are rejected. Clients cannot submit prices, lifecycle dates, calendar sessions, rights assertions, evidence hashes, warm-up requirements or eligibility booleans.

## Server-owned inputs

The route reads the versioned repository evidence inputs:

- `data/reference/nepse_session_calendar.csv`
- `data/reference/nepse_equity_lifecycle_coverage_input_2026-11-26.csv`
- `data/reference/scanner_canonical_reviewed_rows.json`

The exact bytes are SHA-256 identified in the response. A file that changes during read is rejected. The lifecycle adapter will only pass inputs to `review_scoped_history` after the manifest contains primary first-trade evidence, immutable in-repository raw artifacts with matching hashes, a complete effective-dated lifecycle event artifact, an independently hashed suspension ledger and a rights-evidence artifact. Canonical OHLCV rows must be already admitted by the server-owned reviewed manifest and carry matching security identity, point-in-time availability, approved source identity, raw source artifact/hash, rights artifact/hash, price-basis artifact/hash, corporate-action artifact/hash and adjustment basis.

The route uses fixed server policy: 200 pre-window traded warm-up sessions and 120 in-window traded sessions. Clients cannot lower these thresholds.

## Current evidence boundary

The current reviewed OHLCV manifest contains zero canonical rows. The current lifecycle coverage input has 237 unverified rows and 44 secondary-evidence rows; it does not contain the required primary raw-artifact and complete-event fields. The current session calendar has project-accepted archive dates and verified closures, but no exchange-verified open sessions in the retained file.

Consequently the current route returns `status=blocked`, `decision=NO_TRADE`, and explicit blockers for the affected symbol. This is expected fail-closed behavior, not a service defect. Do not infer no-trade sessions from missing OHLCV, weekdays, archive file presence, or project-accepted dates.

## Response boundary

A fully evidenced segment can become `eligible_for_independent_review` only. Even then the API always returns:

- `approved_backtest=false`
- `canonical_promotion_allowed=false`
- `training_allowed=false`
- `production_eligible=false`
- `buy_authorized=false`
- `decision=NO_TRADE`

An eligible review candidate is not independent approval. Promotion, training, backtest qualification and recommendation activation remain separate release gates.

## Regression coverage

`backend/tests/test_scoped_history_api.py` uses synthetic fixtures only. It covers bearer authentication, caller-forged evidence rejection, cutoff validation, immutable source-read checks, fail-closed current evidence, and the adapter's fixed warm-up/session policy. These tests do not claim real-data coverage or independent source approval.
