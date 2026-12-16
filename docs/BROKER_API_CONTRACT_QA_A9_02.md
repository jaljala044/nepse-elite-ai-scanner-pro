# Broker API contract — QA-A9-02 / P346 consumer surface

Branch: `agent5/p0-performance-qualification-v2` · Broker freeze:
master-data PR #83 @ `f3ef4208` (methodology `p346-v1`, anchor
`2026-11-27`).

All endpoints are `GET`, behind `principal(request)` auth, respond with
`Cache-Control: private, no-store`, and are **research-only**:
`production_eligible=false`, `signals_enabled=false`,
`admitted_records=0`, `certified=false`. `footprint_score` is always
`null` — broker codes are `UNVERIFIED_CODE_ONLY`; there is no ownership,
manipulation or scoring claim anywhere in this surface.

## Endpoints

### `GET /v1/research/broker-windows?window={1D|1W|1M|3M|6M|1Y|2Y}`
(Pre-existing, unchanged.) Per-broker window rows from the byte-pinned
p346 CSV. Enforced invariants: identity `UNVERIFIED_CODE_ONLY`,
`arithmetic=EXACT_INTEGER_MICRO`, restriction propagation
(`missing_source_dates` ⇔ `MISSING_SOURCE_SESSIONS`), completeness
counts reconcile to `p346_window_validation`, market net turnover sums
to zero per window.

### `GET /v1/research/broker-overview?window=&limit=` (new)
Market-wide composite over the same pinned rows:

- `totals.gross_turnover_both_sides` — sum of per-broker gross
  (buy+sell) turnover; each broker row counts both execution sides.
- `totals.net_turnover_sum` — must be `"0"` (validated).
- `totals.participation_pct_total` — not normalized to 100%.
- `concentration` — top5/top10/top25 share of summed broker gross
  turnover; descriptive channel concentration, not market share.
- `flow_labels.counts` — per-broker `net_accumulation` /
  `net_distribution` / `balanced` sign labels (descriptive only).
- `top_buyers` / `top_sellers` — ranked by `net_turnover`, each row
  carrying completeness, missing sessions and `missing_source_dates`.
- `evidence_coverage` — expected sessions, unresolved/partial rebuilt
  dates in window, per-completeness broker counts.
- `window_restrictions` + `global_restrictions` — the 12 unresolved
  restricted dates and 5 partial-rebuilt dates propagate verbatim.

### `GET /v1/research/broker-flows?window=&limit=` (new)
Buyer/seller leaderboards only (same row shape as overview rankings).

### `GET /v1/research/broker-symbol/{symbol}?window=` (new)
Symbol-level broker aggregates consumed from the **signed canonical
bundle's `broker_aggregates` dataset** via the same verified-payload
path as `canonical_runtime.research_history`:

- Symbol → `security_id` resolved server-side from
  `nepse_active_equity_manifest_2026-11-26.csv` (never client-supplied).
- Dataset admission state is honored: current generation
  `rel-2026-12-04a` declares `broker_aggregates: BLOCKED` → response is
  `UNAVAILABLE` with `reason=broker_aggregates_blocked` and
  `dataset_admission_state=BLOCKED`. Only `RESEARCH_ONLY` /
  `REFERENCE_BOUND` states with a declared payload are served.
- Rows are validated against `schemas/broker-aggregates-v1.schema.json`
  semantics: required fields, non-negative finite Decimals,
  `net_amount == buy_amount - sell_amount`, duplicate
  (security, broker, window) keys rejected.
- When Agent 8's successor generation admits the dataset, this
  endpoint serves it with no code change.

## Agent 9 frontend contract

`frontend/broker-context.js` (mode `p346`) now consumes
`broker-windows` + `broker-overview` in parallel and, when a symbol is
entered, `broker-symbol/{symbol}`. It enforces the safety contract
(`production_eligible!==false`, `signals_enabled!==false`,
`footprint_score!==null`, `admitted_records!==0` → hard error) and
renders UNAVAILABLE reasons verbatim — including
`dataset_admission_state` for the blocked symbol dataset.
`public-build/broker-context.js` regenerated (verbatim copy per
`build.mjs`).

## Agent 3 scoring interface

Broker fields exposed to scoring consumers are deliberately score-free:
`footprint_score` is always `null` with reason
`insufficient_identity_coverage`. Any future footprint score requires
effective-dated broker identity evidence (currently absent) and a new
methodology version — consumers must treat `null` as "no score", never
as neutral/zero. `flow_label` values are descriptive sign labels only
and MUST NOT be consumed as buy/sell signals.

## Reproduction

```
cd backend && python3 -m unittest tests.test_broker_api \
    tests.test_p346_broker_runtime tests.test_live_market_cache
```
