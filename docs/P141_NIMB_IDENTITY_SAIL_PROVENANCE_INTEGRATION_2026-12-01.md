# P141 — NIMB identity boundary & SAIL provenance integration — 2026-12-01

Integrates the completed master-data findings **P137** (NIMB ticker-reuse
boundary), **P138** (SAIL primary trading-start adjudication) and **P139**
(OHLCV single-lineage / floorsheet independence) into the scanner's
identity, lifecycle and two-source verification paths.

Evidence basis (master-data repo, branch `research/v301-master-admission`):

- `docs/P137_NIMB_TICKER_REUSE_BOUNDARY_2026-11-30.md` +
  `evidence/nimb_ticker_reuse_boundary_2026-11-30.json`
  (sha256 `eb37bb64…`)
- `docs/P138_SAIL_TRADING_START_ADJUDICATION_2026-11-30.md` +
  `data/evidence/raw/nepse/security-classification/2026-11-28/parsed-classification.json`
  (sha256 `1b265854…`)
- `docs/P139_FLOORSHEET_LINEAGE_SYMBOL_OMISSION_AUDIT_2026-11-30.md`

## NIMB ticker-reuse boundary

P137 established that Chukul's NIMB bar series is predecessor-security
contamination:

- predecessor-security bars end **2023-01-10**;
- the 44-day merger-transition window (2023-01-11 → 2023-02-22) contains
  **zero** NIMB bars;
- successor-security (security_id 132, Nepal Investment Mega Bank) bars
  begin **2023-02-23**;
- zero pre-boundary NIMB transactions exist in either floorsheet archive.

Integration:

- `data/reference/nepse_ticker_reuse_boundaries.json` — checked-in
  boundary registry (predecessor end, successor start, transition window,
  evidence references). Source records are never deleted or rewritten;
  contaminated bars are re-attributed, not erased.
- `backend/app/symbol_identity_boundaries.py` — registry loader +
  `(symbol, session_date)` classifier returning
  `PREDECESSOR_SECURITY_CONTAMINATION`, `IDENTITY_TRANSITION_GAP` or
  `SUCCESSOR_SECURITY`. Malformed registries fail closed (`ValueError`).
- `backend/app/ohlcv_evidence_pipeline.py` — every parsed OHLCV row is
  classified; contaminated rows are quarantined with
  `predecessor_security_contamination`, transition-window rows with
  `identity_transition_gap`, and each row carries an `identity_boundary`
  annotation. The checked-in registry is the default; callers may pass
  `identity_boundaries` explicitly (including `[]` to disable in tests).
- The lifecycle register already pins NIMB `valid_from=2023-02-23`
  (commit `69e28092`), so `broker_lifecycle_gate` returns
  `before_reported_trading_start` for any window starting before the
  successor listing — contaminated history cannot reach downstream
  indicators, returns or backtests through either path.

## SAIL provenance upgrade

P138 verified against the official NEPSE security-classification capture:

- `tradingStartDate = 2025-11-23`, `permittedToTrade = Y`,
  `security id 9301`.
- 2025-11-23 was a verified trading session; three independent floorsheet
  lineages record **zero SAIL contracts** — a verified zero-trade debut,
  not missing data. First executed trades: 2025-11-24 @ 301.70.

Integration: the SAIL row in
`data/reference/nepse_equity_lifecycle_coverage_input_2026-11-26.csv` was
upgraded from `verified_secondary_notice` to `verified_primary_notice`
with the classification-API URI, raw-capture hash and zero-trade-debut
note. `valid_from` remains **2025-11-23** (exchange trade-eligibility
date), not the first-executed-trade date and not `listingDate`
(2025-11-21). No other unverified equity was promoted.

## P139 lineage safeguards (enforced, not just documented)

`backend/app/historical_market_data_policy.py` now canonicalizes OHLCV
upstreams for `record_type="chart"`: every evidence-verified mirror
identity (chukul, menace, aabishkar2/zeuton, sharehub(_ltp),
sharesansar(_history), the jaljala/kaggle/rajeevpaudel/hist archive
aliases) collapses to `nepse_ohlcv_history_api`, so mirrored archives
can never satisfy the two-independent-source gate. Floorsheet observations
are untouched — transaction tapes remain the independent evidence layer.
The HLBSL era-omission finding is **not** generalized to other symbols.

## Tests

- `backend/tests/test_symbol_identity_boundaries.py` — registry load,
  boundary dates, transition window, successor start, fail-closed parse.
- `backend/tests/test_ohlcv_evidence_pipeline.py::NimbIdentityBoundaryPipelineTests`
  — contaminated/gap/successor row disposition end-to-end.
- `backend/tests/test_sail_lifecycle_provenance.py` — register ↔ official
  capture agreement, primary precedence, zero-trade debut in-scope.
- `backend/tests/test_historical_market_data_policy.py` — mirror-collapse
  enforcement and floorsheet independence preserved.

## Remaining blockers (unchanged gates)

- `admitted=0` pending human-signed `release_gate_approval.json`.
- NEPSE authenticated daywise summaries still required for turnover
  conflicts (credentials not held).
- 77 unverified equities still need primary debut/commencement notices.
- 2.9 GB staging-partition policy awaits owner decision.
