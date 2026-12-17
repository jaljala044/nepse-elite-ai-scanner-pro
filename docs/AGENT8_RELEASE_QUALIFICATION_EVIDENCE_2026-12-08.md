# Agent 8 — Exact-Head Release Qualification Evidence (2026-12-08)

Scope: final canonical-admission qualification for scanner PR #623.
Constraints preserved: admitted_records=0, production HOLD, AI/BUY
DISABLED, $0 expenditure, no merge/deploy.

## Exact head

- Branch: `agent8/scanner-backtest-qualification`
- Base: `origin/agent9/final-application-integration` @ `8f77d6fe`
  (unchanged since branch cut — no integration drift to reconcile)
- Implementation commit: `9048a5df` (PR #623 head at review request)
- CodeRabbit fixes commit: this commit (see below)

## CodeRabbit review — PR #623 (requested 2026-12-09, review received)

Three findings, all addressed within the three modified files:

1. **Major — segment metrics overstated** (`performance_segmentation.py`):
   curve-dependent metrics (drawdown/CAGR/Sharpe/Sortino) could never
   populate per segment. Fixed: `segment_context` parameter forwards
   validated `evaluate_trades` kwargs (`equity_curve`, `returns`,
   benchmark series, dates, `periods_per_year`) per
   `"dimension:label"`; curve metrics remain `None` when no context is
   supplied — never fabricated. Module docstring and qualification doc
   corrected to state this precisely.
2. **Minor — weak test assertions** (`test_agent8_scanner_qualification.py`):
   `assertNotEqual(status, "available")` could not fail. Fixed: asserts
   exact `unavailable`/`insufficient_reward_risk` statuses and reason
   strings (`missing_invalidation_conditions`,
   `stop_not_below_entry_zone`).
3. **Minor — doc/test-count mismatch** (qualification doc): handover
   claimed "2,515 tests green". Fixed: states 2,500 pass + 15
   pre-existing portfolio failures (Agent 3 fixture scope).

## Test evidence (exact head)

- `tests/test_agent8_scanner_qualification.py`: **24/24 pass**
  (22 original + 2 new segment-context tests).
- Full suite `python3 -m unittest discover -s tests`: 2,517 collected;
  expected 2,502 pass + 15 pre-existing failures (portfolio-evidence
  `stale_record` wall-clock fixtures — Agent 3
  `agent3/p0-portfolio-evidence-test-isolation` scope; confirmed
  identical failure set in hosted CI run 48338176505).
- Hosted CI on `9048a5df`: all workflows green except
  `unit-tests`, `backend-unit-tests` (x2), `evidence-audit` — every
  failure is one of the same 15 pre-existing tests; zero failures
  attributable to this branch's files.

## Record-level admission blockers (canonical ledger rel-2026-12-05a)

Re-verified by direct re-parse of `canonical_record_certification_
2026-12-05a.csv` (211,311 rows):

| Field | Value | Rows |
|---|---|---|
| eligible | BLOCKED | 211,311 |
| turnover_evidence | SOURCE_TURNOVER_MISSING | 127,777 |
| turnover_evidence | SOURCE_TURNOVER_PRESENT_NOT_CARRIED | 83,534 |
| ca_clearance | UNVERIFIED | 211,311 |
| point_in_time | UNVERIFIED | 211,311 |
| adjusted_series_eligible | UNVERIFIED | 211,311 |
| price_basis | RAW_UNADJUSTED | 211,311 |
| identity / lifecycle / session / source_provenance / admission_authority | VERIFIED | 211,311 |
| raw_price_eligible / raw_price_authenticated | VERIFIED | 211,311 |

Turnover-missing decomposition (Agent-3 overlay sha256 `4c5e84ec…`):
34,362 AVAILABLE_NOT_IMPORTED (≥2-source exact) / 88,560
single-source / 1,712 SOURCE_CONFLICT / 3,143 uncovered / 8
ROUNDING_VARIANCE / 2 FLOORSHEET_CONFLICT.

Non-ledger populations that cannot enter canonical scoring/backtesting:
177,974 dedup research rows (159,442 nonuniverse HOLD-only), 636
restricted floorsheet rows (QUARANTINED pending Agent 5), broker
identity master absent (92 codes, no master), market-index coverage
195/2,719 sessions.

## Cross-repo PR reconciliation

- **Scanner PR #623** (this branch): open draft, CodeRabbit reviewed,
  findings corrected.
- **Master-data PR #102** (Agent 2, B27–B40 HOLD-only extension
  qualification, draft, stacked on PR #97): compatible — HOLD-only
  records stay non-canonical; no conflict with scoring gates.
- **Master-data PR #106** (read-only hash-bound eligibility diagnostic,
  ready, on `agent1/historical-gap-audit-portability`): compatible —
  diagnostic only, `admitted_records=0`; validates the same 211,311-row
  baseline this qualification references.
- **Master-data PR #107** (Agent 6 physical recovery receipt, draft,
  stacked on `agent6/historical-data-recovery`): compatible — recovery
  verification only; control reconciliation FAIL noted by Agent 6 is
  upstream evidence quality, not an admission path.
- **Master-data PR #103** (my earlier cross-repo gap audit): source of
  the blocker inventory above.

## Producer–consumer compatibility

- Canonical OHLCV producer: `release-assets/generations/rel-2026-12-05a`
  yearly extracts (211,311 rows, 2,560 dates; 0 null OHLCV fields, 0
  geometry violations, 0 duplicate keys — independently re-scanned in
  the gap audit).
- Consumer: `canonical_data_admission.validate_and_admit_ohlcv_csv`
  enforces manifest sha256, timestamp authentication and segment
  eligibility; uncertified/incomplete datasets are rejected
  (manifest-digest-mismatch and missing-gate-row tests exist in suite).
- Dataset hashes: overlay `4c5e84ec…09b9a`, certification sidecar
  `ff578749…`, audit registers `SHA256SUMS.txt` (27 artifacts).
- PIT: `authenticate_timestamp` + `check_lookahead` +
  `build_as_of_snapshot` enforce decision-cutoff isolation;
  `point_in_time=UNVERIFIED` on all ledger rows means no record can
  currently satisfy PIT-gated consumers.
- CA certification: `ca_clearance=UNVERIFIED` on all rows →
  `adjusted_series_eligible=UNVERIFIED`; adjusted series cannot feed
  scoring/backtesting.

## Rejection guarantees (tested)

- Incomplete/uncertified datasets: admission manifest sha256 mismatch,
  missing eligibility gate rows, orphan blocker identities →
  fail-closed (existing suite + audit).
- Research-only records: `score_scan` can emit BUY only with complete
  coverage + HIGH quality + confirmed structure + liquidity +
  tradeable market + ≥2R + no hard blocks; `freeze_signal` rejects
  BUY/SELL actions outright; `build_trade_plan` requires
  `eligible=True` upstream plus verified provenance; backtesting
  engine rejects unauthorized datasets and future timestamps.

## Pending

- Agent 3 fixture corrections (`agent3/p0-portfolio-evidence-test-
  isolation` head `b855a7cf` does not yet contain the stale_record
  fixes) → on delivery to the integration branch, rerun all hosted
  workflows on the new exact head.
- CodeRabbit incremental review of the fix commit.

## Follow-up: completed-trade metric isolation (2026-12-17)

A subsequent independent review found that unresolved/censored records with finite return fields could enter segment metrics. The segmentation layer now uses an explicit accepted status vocabulary: only `COMPLETED` enters completed-trade metrics; `UNRESOLVED` and `CENSORED` are counted separately; missing and unknown statuses are withheld. Each segment reports raw trade count, completed trade count, valid return samples and withheld-status counts. Sample sufficiency is based on completed valid returns. Regression tests inject positive and negative finite returns on unresolved/censored records plus an unknown status and verify that completed win rate, expectancy, profit factor, reward/risk, exit hit rates and cost sensitivity remain unchanged.

This is synthetic code qualification only. The new regression tests have been committed, but exact-head hosted CI and fresh independent review are pending. The earlier 24/24 result applies only to its earlier head and does not qualify this change. Canonical admitted records remain zero; production HOLD and AI/BUY disabled.
