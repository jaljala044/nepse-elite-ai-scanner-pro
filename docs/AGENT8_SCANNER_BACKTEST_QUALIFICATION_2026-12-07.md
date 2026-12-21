# Agent 8 — Scanner Engine & Backtest Qualification (2026-12-07)

Branch: `agent8/scanner-backtest-qualification` (base
`origin/agent9/final-application-integration` @ `8f77d6fe`).
Scope: Phases 1–6 of the scanner/backtest qualification assignment.
All results below are **synthetic-fixture qualification** — admitted
records remain 0, production HOLD, AI/BUY DISABLED. No real historical
performance is claimed anywhere in this document.

## Phase 1 — Existing implementation discovered

Reused, not rebuilt (ownership preserved):

- **Eight-component scoring**: `backend/app/scoring_engine.py`
  (`COMPONENT_WEIGHTS` = wyckoff 25 / trend 25 / relative_strength 15 /
  broker 10 / volume 10 / liquidity 5 / sector 5 / smc 5, sum 100),
  `feature_pipeline.py`, and per-component PIT producers
  (`wyckoff_features`, `trend_features`, `relative_strength_features`,
  `footprint_features.broker_footprint_features`, `volume_vsa_features`,
  `liquidity_features`, `sector_strength_features`, `smc_features`).
- **Horizons**: `backtesting_engine.HORIZONS` session bands
  (t_plus_2 3–5, swing 5–20, positional 21–126, investment 126–504),
  `horizon_outcomes` forward-close references, `horizon_performance`
  per-horizon reports, `strategy_horizon_policy` calendar holding bands,
  `trade_plan`/`scanner_trade_plan` (entry/add-on zones, structural
  stop, T1–T3, invalidation, liquidity sides, RR ≥ 2, sizing caps),
  `investment_horizon` fundamentals-gated investment review.
- **Backtest infra**: `backtesting_engine` (Agent 3 engine v2:
  timestamp authentication, look-ahead isolation, certified-data
  admission, execution simulation, portfolio ledger, purged/embargoed
  walk-forward), `execution_cost_model`, `dated_execution_costs`,
  `effective_cost_schedule`, `walk_forward_report`,
  `backtest_robustness`, `backtest_qa_bias`,
  `canonical_data_admission`, `historical_segment_eligibility`.
- **Signal tracking**: `signal_tracking.freeze_signal` /
  `verify_signal` (sha256 envelopes, future-evidence rejection),
  `signal_store`, `signal_outcome_validation`.
- **Prior Agent 8 evidence**: branches `agent8/l4-release-status-panel`,
  `agent8/a11-retest-matrix`, `agent8/l4-typed-ingestion`,
  `agent8/s03-*-undeclared-guard`, `cw/b13-b20-backtest-finalization`,
  `agent3/quantitative-backtesting-engine` — all inspected; none
  duplicated.

## Phase 2 — Eight scoring components: QUALIFIED

The historical focused result is pinned separately: 22/22 tests passed
on commit `9048a5df42589c12e6c963bce1261e6dcd47698b`
(hosted run `48338176505`). That result does not qualify later heads.
The current branch requires its own exact-head rerun.

- Weights match spec exactly and sum to 100.
- Missing components are **never zero-imputed**: coverage is computed
  over available weights only; composite <100% coverage yields
  `Provisional`/`Unrated` and cannot produce BUY.
- BUY is fail-closed: requires complete coverage, HIGH Stage-1 quality,
  confirmed structure, verified liquidity, tradeable market, a caller-supplied
  reward/risk value ≥2R and zero hard blocks. This gate consumes the supplied
  scalar; it does not independently derive or authenticate a net reward/risk.
- Non-`observed` feature statuses (e.g. SMC `experimental_only`) are
  not admitted to the composite.
- Invalid scores (negative, >100, NaN, Inf, bool, non-numeric) raise
  `ValueError`.

## Phase 3 — Four horizons: QUALIFIED

- Horizon vocabulary `{t_plus_2, swing, positional, investment}` is
  consistent across `signal_tracking`, `trade_plan`,
  `horizon_outcomes`, `backtesting_engine`.
- Session bands verified: T+2 = 3–5, swing = 5–20, positional = 21–126,
  investment = 126–504 sessions.
- Trade plans enforce entry/add-on zones, structural stop below entry,
  strictly increasing T1–T3 targets above entry, non-empty invalidation
  conditions, caller-supplied chart-level metadata (`inferred_chart_level` +
  evidence dates ≤ cutoff); these fields are not source-authenticated by `build_trade_plan`, min 2R at worst-case entry.
- Investment horizon additionally requires verified fundamental +
  valuation evidence (`investment_horizon.generate_investment_review`
  returns withheld without it).
- Protective exits are never blocked by minimum holding bands
  (`strategy_horizon_policy`).

## Phase 4 — Backtest infrastructure: QUALIFIED

- `authenticate_timestamp`: rejects missing/malformed/naive/post-cutoff
  timestamps; decision-cutoff isolation enforced.
- `check_lookahead`: mandatory evidence fields must be present and
  ≤ decision time.
- `build_as_of_snapshot`: records without `available_at` are never
  selected; future records excluded (adversarial test included).
- `build_walk_forward_report`: expanding chronological folds, train-only
  prevalence baseline, per-fold test-window assertions, quarantine
  lineage enforcement.
- Costs/settlement: `execution_cost_model`, `dated_execution_costs`,
  `effective_cost_schedule`, settlement-session constants and
  settlement-aware exit logic exist. The previously stated 2,493-test
  suite total has no retained exact revision/workflow identifier in this
  report and is withdrawn as qualification evidence; current-head CI is
  recorded separately below.

## Phase 5 — Performance metrics: QUALIFIED + EXTENDED

`performance_analytics.evaluate_trades` already implements win rate
(+Wilson CI), average gain/loss, profit factor, max drawdown (MTM),
expectancy, sample size, reward/risk, BUY/SELL accuracy, HOLD
performance and target/stop/time-exit hit rates — missing returns are
excluded from denominators, never zero-filled.

**New in this branch**: `app/performance_segmentation.py` —
`segment_performance()` produces the required **by-horizon, by-sector
and by-market-regime** breakdowns by running the BT09–BT13 trade-level
metric set independently per segment. Segments are never merged;
missing labels land in `unclassified`. Only the explicit
`COMPLETED` status is eligible for completed-trade metrics;
`UNRESOLVED` and `CENSORED` are counted separately, while missing or
unknown statuses are withheld and reported as `withheld_status_count`.
Every segment reports raw `trade_count`, `completed_trade_count`,
`valid_return_samples`, and unresolved/censored/withheld counts.
Insufficient-sample checks use completed valid-return samples only.
Drawdown and CAGR require a per-segment `equity_curve`. Sharpe and Sortino
require explicitly supplied periodic `returns` plus a verified
`periods_per_year`; irregular trade-level returns are never annualized.
Benchmark-relative metrics require explicit strategy/benchmark returns and
appropriate date alignment. Missing inputs remain unavailable.

## Phase 6 — Qualification evidence

- `backend/tests/test_agent8_scanner_qualification.py`: historical
  **22/22 PASS** on commit
  `9048a5df42589c12e6c963bce1261e6dcd47698b`, hosted workflow
  `48338176505` (synthetic fixtures only). This is not a current-head
  test result; the later current branch contains 32 test methods and must
  be judged only by its own exact-head workflow evidence.
- Full suite: `python3 -m unittest discover -s tests` →
  The prior PR #623 head `072afd665a95d5ee6df6026f68ebd8d45b4d4735`
  ran in hosted workflow `50105817089`: 2,521 tests collected, 2,506
  passed and 15 failed. The Agent 8 qualification module itself passed
  28/28 tests on that same run. All 15 are in the portfolio evidence/analytics
  test modules and are stale-record fixture failures, not Agent 8 tests.
  This is exact-head failure evidence, not a passing qualification. The
  owner-lane fixture correction PR #717 has since merged into
  `agent9/final-application-integration` at
  `de0a53ab998870b8b5c60f1ee7d0c6fb161bac7c`; PR #623 is now retargeted
  to that accepted base.
- Benchmark (synthetic, this machine):
  - Earlier local benchmark notes (500-symbol scoring and 20,000-trade
    segmentation) are exploratory measurements only; machine/run metadata
    was not retained, so they are not reproducible qualification evidence.
- Adversarial missing-data/PIT coverage: future `available_at`,
  missing `available_at`, naive/future timestamps, post-cutoff
  evidence dates, quarantined forecast rows — all rejected.

## BLOCKED items (honest status)

- **Real historical backtest performance: BLOCKED.** admitted_records=0;
  canonical generation rel-2026-12-05a holds 211,311 records all
  `eligible=BLOCKED` (127,777 SOURCE_TURNOVER_MISSING; CA clearance
  UNVERIFIED; adjusted series ineligible). Per the cross-repo audit
  (`Nepse-master-data` PR #103), 160 canonical-missing OHLCV sessions
  and the 177,974-row dedup population are unresolved ledger gaps.
  Infrastructure has synthetic test coverage only; real performance
  claims require Agent 2/8 admission + Agent 11 qualification.
- Broker master identity directory unavailable → broker-footprint
  component remains evidence-gated.
- SMC component remains `experimental_only` upstream → contributes
  `None` (never admitted) until a reviewed producer reports
  `status=observed`.

## Handover

- To Agent 9: `performance_segmentation.segment_performance` is
  integration-ready for per-horizon/sector/regime reporting surfaces.
- To Agent 11 (QA): exact PR #623 head `072afd665a95d5ee6df6026f68ebd8d45b4d4735`
  / workflow `50105817089` = 2,521 collected, 2,506 passed, 15 portfolio
  stale-fixture failures; the Agent 8 qualification module passed 28/28 on
  that run. PR #717 fixture correction was later merged into the accepted
  integration base. PR #623 current head
  `2073ac5f43ddcc85efdd2e0eb4c20b6d447ee6bb` now has 5/5 hosted workflow
  groups successful after the base retarget. Fresh CodeRabbit review and
  Agent 7's original 40-item independent acceptance remain outstanding.


## Exact-head follow-up — 2026-12-19

The earlier 22/22 focused result is historical only: it belongs to
`9048a5df42589c12e6c963bce1261e6dcd47698b` / workflow
`48338176505`. The 2,521-test full-suite result belongs to
`072afd665a95d5ee6df6026f68ebd8d45b4d4735` / workflow
`50105817089` (2,506 passed, 15 failed); it is not green qualification.
The current PR head before this follow-up, `3d7ef504d439628f8dce41a6c2366ec0ed3208d1`,
has five hosted acceptance workflows passing, but later commits below
must be qualified separately.

The segmented evaluator accepts context by exact `dimension:label`.
It withholds Sharpe/Sortino without explicit periodic returns, validates
return/date cardinality, and does not reuse an aggregate equity curve
across segments. This follow-up additionally validates ISO date strings
before benchmark alignment and rejects incomplete undated equity curves
containing null observations; the evaluator otherwise compresses those
observations and understates elapsed periods.

The scoring BUY test exercises the supplied reward/risk scalar only;
it does not establish net-after-cost reward/risk. The scoring function
derives coverage from supplied component values/weights; callers do not
supply a coverage field. `build_trade_plan` validates geometry and
caller-supplied evidence metadata, not source provenance. Timestamp
authentication rejects future timestamps only when an explicit decision
cutoff is supplied. Dataset admission checks its documented manifest,
row and calendar conditions; it does not enforce the separate segment
eligibility or point_in_time ledger flags. Optional `published_at` is
cutoff-checked only when present. These limits are not promoted as
end-to-end production guarantees.

Current PR #623 head on 2026-12-21 is
`2073ac5f43ddcc85efdd2e0eb4c20b6d447ee6bb`, based on
`agent9/final-application-integration` at
`de0a53ab998870b8b5c60f1ee7d0c6fb161bac7c`. Hosted PR workflows were 5/5 SUCCESS on parent head
`64b879bda1464a15f59952a143977e83f3e3d49a`; the current documentation-only
head `2073ac5f43ddcc85efdd2e0eb4c20b6d447ee6bb` requires its own exact-head
workflow run. The original Agent 7 40-item acceptance
and fresh CodeRabbit review are still pending; retain the 14/40 baseline.
No real historical performance, data admission, BUY authorization or
production deployment is established.


## Exact-head integration reconciliation — 2026-12-21

- PR #717 was merged into `agent9/final-application-integration` at
  `de0a53ab998870b8b5c60f1ee7d0c6fb161bac7c`. Its three-file fixture
  correction is already integrated; it must not be repeated.
- PR #623 was retargeted from the temporary
  `chatgpt/agent3-portfolio-fixture-fix` base to
  `agent9/final-application-integration` at that accepted base commit.
- Current PR #623 head remains
  `40eda47a20f582bb8abe9c941770e2af1812f695`. Five PR-triggered workflow
  groups previously succeeded on this exact head (backend tests, backend
  contract tests, Docker persistence, integrated evidence audit, staging
  deployment acceptance). Those runs predate the base retarget; the
  repository does not automatically create new PR workflow runs for a
  base-only retarget. Exact-head requalification after the base refresh is
  therefore still required and must not be inferred from the prior 5/5.
- CodeRabbit's last published review was on an earlier commit. Its two
  equity-curve findings were addressed by the later dated-gap and invalid
  observation regressions, but a fresh review of the current exact head
  remains outstanding.
- Agent 7's original 40-item independent acceptance remains outstanding;
  retain the historical 14/40 baseline and do not self-approve. Agent 8/11
  independent acceptance remains outstanding.
- Research-only restrictions are unchanged: no real historical performance
  claim, no data admission, no BUY authorization, no production deployment,
  and no additional expenditure.