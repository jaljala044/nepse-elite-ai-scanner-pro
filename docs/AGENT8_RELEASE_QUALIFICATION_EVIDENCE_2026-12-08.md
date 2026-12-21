# Agent 8 — Exact-Head Release Qualification Evidence (2026-12-08)

Scope: final canonical-admission qualification for scanner PR #623.
Constraints preserved: admitted_records=0, production HOLD, AI/BUY
DISABLED, $0 expenditure, no merge/deploy.

## Exact head

- Branch: `agent8/scanner-backtest-qualification`
- Historical branch point: `8f77d6fec5f85b62cf8d5b70a5dd9072ca36fd20`.
- Current temporary PR base: PR #717 owner-lane branch
  `chatgpt/agent3-portfolio-fixture-fix-20261217` @
  `fff7e7438e9ab29003c2ddb98b694bd9d02a60c4` (validation stack only; not merged).
- Historical review head: `9048a5df42589c12e6c963bce1261e6dcd47698b`
- Historical focused-test workflow: `48338176505`
- This historical head is not the current PR #623 head and does not qualify later changes.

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

## Historical test evidence — exact revision identified

- Focused `tests/test_agent8_scanner_qualification.py`: **22/22 passed**
  on `9048a5df42589c12e6c963bce1261e6dcd47698b`, hosted workflow
  `48338176505`.
- Full suite on that same historical revision: 2,515 collected;
  2,500 passed and 15 failed in the portfolio evidence/analytics test
  modules. These were stale-record wall-clock fixture failures; this is
  not a green full-suite result.
- Hosted CI on that historical revision had backend unit/contract and
  evidence-audit failures attributable to those 15 fixtures. These
  results do not qualify later PR #623 heads.

## Current PR #623 exact-head results (2026-12-17)

- At exact PR head `072afd665a95d5ee6df6026f68ebd8d45b4d4735`, hosted backend workflow `50105817089` ran 2,521 tests: 2,506 passed and 15 failed in the portfolio evidence/analytics stale-fixture tests. The Agent 8 qualification module passed 28/28 in that same run. This is a failed full-suite result, not release qualification.
- The owner-lane test-only correction is draft PR #717 at `fff7e7438e9ab29003c2ddb98b694bd9d02a60c4`. Its backend suite (2,493 tests) passed; backend contract tests, portfolio-slice tests, Docker persistence and integrated evidence audit passed. Staging deployment acceptance remains in progress. The PR is not merged and independent review is outstanding.
- PR #623's subsequent documentation-only changes require a fresh exact-head CI run. Do not combine the historical `9048a5df` result with current-head evidence or claim full-suite success until the owner correction is incorporated and the resulting exact PR #623 head passes.

## Temporary validation stack (2026-12-17)

PR #717 was merged into `agent9/final-application-integration` at
`de0a53ab998870b8b5c60f1ee7d0c6fb161bac7c`. PR #623 has been retargeted
to that accepted integration branch; it no longer depends on the temporary
PR #717 base. Current PR #623 head is
`2073ac5f43ddcc85efdd2e0eb4c20b6d447ee6bb`. Its parent head
`64b879bda1464a15f59952a143977e83f3e3d49a` had 5/5 hosted workflow groups
successful; this documentation-only head still requires exact-head CI.
Fresh CodeRabbit review and Agent 7's
original 40-item independent acceptance remain outstanding.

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

Primary missing-turnover population reconciles exactly to 127,777:
34,362 AVAILABLE_NOT_IMPORTED (≥2-source exact) + 88,560 single-source
+ 1,712 SOURCE_CONFLICT + 3,143 uncovered = 127,777.
The additional 8 ROUNDING_VARIANCE and 2 FLOORSHEET_CONFLICT counts are
not added to that unique-row total. The earlier note cited Agent-3 overlay
digest `4c5e84ec…09b9a`, but the artifact itself is not present in the
accessible branch files; whether those exception annotations overlap the
primary buckets cannot be verified. Treat them as unverified annotations,
not separate rows, until the overlay is recovered.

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
  validates the raw SHA-256 and byte count, rights/source-validation/finality
  fields, required source metadata, manifest and row availability timestamps
  against an explicit decision cutoff, verified session calendar, expected
  security identity, row schema, OHLC geometry, volume/turnover values,
  duplicate keys and minimum coverage. It does not accept or enforce a
  segment-eligibility gate or orphan blocker identities; those remain separate
  and are not established by this validator.
- Dataset hashes: the previously cited overlay digest `4c5e84ec…09b9a`
  is not verifiable from the accessible branch; certification sidecar
  `ff578749…` and audit registers `SHA256SUMS.txt` (27 artifacts) remain
  separately recorded.
- PIT: this validator checks manifest/row `available_at` and source
  `published_at` against its required explicit decision cutoff. Separate
  `authenticate_timestamp`, `check_lookahead` and `build_as_of_snapshot`
  helpers exist, but this report does not claim they form a single
  end-to-end segment-eligibility gate. The `eligible_as_of` helper checks
  `available_at` against the cutoff only; it does not enforce the ledger's
  `point_in_time` label. `point_in_time=UNVERIFIED` on all ledger rows
  means no record can currently satisfy PIT-gated consumers.
- CA certification: `ca_clearance=UNVERIFIED` on all rows →
  `adjusted_series_eligible=UNVERIFIED`; adjusted series cannot feed
  scoring/backtesting.

## Rejection guarantees (tested)

- `validate_and_admit_ohlcv_csv` fails closed for its implemented checks:
  raw hash/byte-count mismatch, rights/source/finality failures, missing
  source metadata, invalid or post-cutoff manifest/row timestamps, missing
  or unverified session calendar, identity/date/duplicate/OHLC/volume/turnover
  row failures, and coverage below threshold. It does not check segment
  eligibility or orphan blocker identities; no such guarantee is claimed.
- Research-only records: `score_scan` applies caller-supplied coverage,
  quality, structure, liquidity, market-status, reward/risk-scalar and
  hard-block fields; it does not independently authenticate those inputs.
  `freeze_signal` rejects BUY/SELL actions outright; `build_trade_plan` requires
  `eligible=True` input plus geometry fields; it does not independently
  authenticate provenance, so `plan_ready` is not proof of verified source
  lineage. The `authenticate_timestamp` helper rejects a timestamp later than an
  explicitly supplied `decision_cutoff`; when no cutoff is supplied, it
  accepts timezone-aware future timestamps. This test set does not establish
  end-to-end rejection of
  unauthorized datasets at the dataset stage; no real dataset records were
  supplied to that path, so no such guarantee is claimed.

## Pending

- Agent 1/3 fixture correction is committed to PR #593 at
  `ae65ebaa63c70497c6458be2b8f268a58c08c2d0`; its exact-head CI and
  incorporation into PR #623's base remain pending.
- Fresh exact-head CI and CodeRabbit/Agent 8/11 independent acceptance
  remain required for the current PR #623 head.

## Follow-up: completed-trade metric isolation (2026-12-17)

A subsequent independent review found that unresolved/censored records with finite return fields could enter segment metrics. The segmentation layer now uses an explicit accepted status vocabulary: only `COMPLETED` enters completed-trade metrics; `UNRESOLVED` and `CENSORED` are counted separately; missing and unknown statuses are withheld. Each segment reports raw trade count, completed trade count, valid return samples and withheld-status counts. Sample sufficiency is based on completed valid returns. Regression tests inject positive and negative finite returns on unresolved/censored records plus an unknown status and verify that completed win rate, expectancy, profit factor, reward/risk, exit hit rates and cost sensitivity remain unchanged.

This is synthetic code qualification only. The earlier 22/22 result applies only to `9048a5df42589c12e6c963bce1261e6dcd47698b` / workflow `48338176505` and does not qualify the current head. The 15 portfolio fixture failures were traced to fixed 2026-11-28 evidence being evaluated against the 10-day production freshness limit on 2026-12-17. The owner-lane test correction is in draft PR #717 at `fff7e7438e9ab29003c2ddb98b694bd9d02a60c4`; backend tests (2,493 run), contract tests, portfolio-slice tests, Docker persistence and integrated evidence audit pass; staging acceptance remains in progress. Canonical admitted records remain zero; production HOLD and AI/BUY disabled.


## Follow-up: periodic-ratio evidence boundary (2026-12-17)

The segment evaluator now supplies an explicit empty periodic-return series when a segment context omits `returns`, preventing `evaluate_trades` from falling back to irregular per-trade outcomes for annualized Sharpe/Sortino. An equity curve may support drawdown/CAGR, but does not by itself establish a periodic return series. Explicit periodic returns plus `periods_per_year` remain supported. Two regression tests cover withholding ratios without periodic returns and allowing them when explicit observations are supplied.

This code and its tests are committed on the working follow-up branch; exact-head hosted CI, incremental CodeRabbit review, and independent Agent 8/11 acceptance remain pending. The prior 22/22 and 2,515-suite results above are historical only.


## Claim corrections and current qualification boundary — 2026-12-19

This section supersedes any broader or conflicting wording above.

- The focused 22/22 test result belongs only to commit
  `9048a5df42589c12e6c963bce1261e6dcd47698b` / workflow
  `48338176505`. The 24/24 browser result is a separate frontend result
  and is not an Agent 8 scanner-test count.
- The 2,521-test backend run belongs to
  `072afd665a95d5ee6df6026f68ebd8d45b4d4735` /
  workflow `50105817089`: 2,506 passed and 15 failed. The 15 failures
  were portfolio freshness fixtures. Do not label that full suite green.
- The current PR #623 temporary base is PR #717's fixture-fix branch at
  `fff7e7438e9ab29003c2ddb98b694bd9d02a60c4`. The original historical
  merge base is not the current PR base. Code, tests and docs changed after
  the old 072afd6 run; none of its results qualify the later tree.
- Trade-plan geometry accepts caller-provided `level_status` and
  `evidence_dates`; it does not authenticate source provenance. A
  `plan_ready` result is not a verified-lineage receipt.
- The canonical OHLCV admission validator checks its documented manifest,
  source/rights/finality fields, timestamps when supplied, calendar, row
  schema, OHLCV/turnover constraints, duplicate keys and coverage. It does
  not enforce the separate segment-eligibility gate or the ledger's
  `point_in_time` label. The backtest dataset stage must not be described
  as rejecting every unauthorized or ineligible dataset.
- `published_at` is cutoff-checked only when the field is present. The
  timestamp helper rejects a future timestamp only when an explicit
  decision cutoff is supplied. The `eligible_as_of` helper checks
  `available_at`; it does not enforce the ledger's `point_in_time` label.
- Duplicate-key and coverage guarantees require canonical date strings.
  Noncanonical date encodings must not be described as safely deduplicated
  unless normalized before key comparison.
- The scoring engine derives coverage from the supplied component values
  and their weights; coverage is not a caller-supplied input field.
  Reward/risk qualification tests cover the supplied scalar threshold only,
  not net-after-cost reward/risk calculation.
- The earlier turnover decomposition's four primary categories sum to
  127,777. The additional 8 rounding-variance and 2 floorsheet-conflict
  annotations are overlapping/unverified annotations, not additional
  unique missing-turnover rows.
- The earlier 24/24 and 22/22 figures must remain attached to their own
  test suites, commits and workflow IDs. They are not interchangeable.

Current PR #623 head after the 2026-12-19 follow-up integration is
`d81e142cc0fc525c82488134a3cd9d8dacbcfb3f`. It contains the segmented
metric context and additional date/curve/baseline regressions. Exact-head
hosted CI and independent acceptance for this SHA are pending; no prior
workflow is claimed for it.
