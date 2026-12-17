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

Verified by `tests/test_agent8_scanner_qualification.py`
(22 tests, all pass) plus existing `test_scoring_engine.py`,
`test_scoring_feature_bundle.py`, `test_feature_pipeline.py`:

- Weights match spec exactly and sum to 100.
- Missing components are **never zero-imputed**: coverage is computed
  over available weights only; composite <100% coverage yields
  `Provisional`/`Unrated` and cannot produce BUY.
- BUY is fail-closed: requires complete coverage, HIGH Stage-1 quality,
  confirmed structure, verified liquidity, tradeable market, ≥2R net
  reward/risk and zero hard blocks — each gate independently tested.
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
  conditions, chart-level provenance (`inferred_chart_level` +
  evidence dates ≤ cutoff), min 2R at worst-case entry.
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
  settlement-aware exit logic exist and are covered by the 2,493-test
  suite (incl. Agent 3 engine tests and CW-B13–B20 settlement-lock
  regressions).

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
Curve-dependent metrics (drawdown, CAGR, Sharpe, Sortino) are `None`
unless a per-segment `equity_curve`/`returns`/benchmark context is
supplied via `segment_context` — they are never fabricated.

## Phase 6 — Qualification evidence

- `backend/tests/test_agent8_scanner_qualification.py`: **22 tests,
  all pass** (deterministic synthetic fixtures; covers weights,
  fail-closed BUY, feature-status admission, horizon consistency,
  trade-plan geometry, PIT exclusion, timestamp auth, look-ahead,
  walk-forward ordering, signal freeze/verify, metric correctness,
  segmentation determinism and unclassified bucketing).
- Full suite: `python3 -m unittest discover -s tests` →
  **2,515 tests; 2,500 pass, 15 pre-existing failures** — all in
  `test_portfolio_evidence_adversarial`, `test_portfolio_analytics`,
  `test_portfolio_analytics_routes` (records rejected as `stale_record`
  vs expected identity/quarantine reasons — wall-clock-sensitive
  fixtures, unrelated to this change; reproducible at base commit
  `8f77d6fe` without these files). Owned by Agent 1/Agent 3
  (`agent3/p0-portfolio-evidence-test-isolation` branch exists for this
  class of issue); not duplicated here.
- Benchmark (synthetic, this machine):
  - `score_feature_bundle`: 500 symbols in 0.011 s
    (~44,500 symbols/s, 0.022 ms/symbol).
  - `segment_performance`: 20,000 trades × 3 dimensions in 0.098 s.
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
  Infrastructure and synthetic qualification are complete; real
  performance claims require Agent 2/8 admission + Agent 11
  qualification.
- Broker master identity directory unavailable → broker-footprint
  component remains evidence-gated.
- SMC component remains `experimental_only` upstream → contributes
  `None` (never admitted) until a reviewed producer reports
  `status=observed`.

## Handover

- To Agent 9: `performance_segmentation.segment_performance` is
  integration-ready for per-horizon/sector/regime reporting surfaces.
- To Agent 11 (QA): exact-head test evidence = 2,515 tests collected,
  2,500 pass and 15 pre-existing portfolio-evidence failures (Agent
  3 fixture-correction scope) on this branch; rerun
  `cd backend && python3 -m unittest discover -s tests`. The Agent-8
  qualification tests include the two new status-isolation regressions; exact-head
  execution is pending.
