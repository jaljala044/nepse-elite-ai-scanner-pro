# Agent 3 — Quantitative Backtesting Engine

Branch `agent3/quantitative-backtesting-engine`, based on
`six-strategy-backtest-comparison` (merged PR #210 line — contains
`scanner_backtest`, `scanner_strategy_lab`, `canonical_data_admission`,
`historical_fee_reference`, signal store/tracking, feature modules).

All outputs are **synthetic/research scenarios** — `admitted_records=0`,
`performance_claimed=False` semantics. No real NEPSE performance is
claimed; certified canonical data remains gated upstream.

## T01 — Inventory (what already existed, reused not duplicated)

| Capability | Existing module | Status |
|---|---|---|
| PIT replay, 4 horizons, settlement lock | `scanner_backtest.replay_strategy_horizon` | reused |
| Six-strategy lab + component features | `scanner_strategy_lab` | reused |
| OOS comparison | `scanner_strategy_comparison` | reused |
| Canonical OHLCV admission (hash/rights/finality/availability) | `canonical_data_admission` | reused |
| Dated brokerage caps + CGT reference | `historical_fee_reference` | reused |
| Signal ledger | `signal_store` / `signal_tracking` | reused |
| Feature components (Wyckoff/SMC/VSA/RS/broker) | `wyckoff_features`, `smc_*`, `volume_vsa_features`, `relative_strength_features`, `broker_*` | reused |
| Execution-cost scenario + portfolio ledger | `execution_backtest`, `portfolio_backtest` | **open PRs #129/#140 — not on this base; engine provides equivalent evidence-gated model** |

## New modules

- `app/execution_cost_model.py` — effective-dated cost schedule.
  Brokerage via dated SEBON caps; CGT via `resident_tax_reference`;
  regulatory fees, slippage, participation cap, circuit band require
  `evidence_status=verified` overrides else `unverified` →
  `status=incomplete` and `estimate_round_trip_cost_pct` returns None
  (never treats missing costs as zero). T+2 settlement constant.
- `app/performance_analytics.py` — win rate, avg gain/loss, profit
  factor, expectancy, max drawdown, CAGR, Sharpe, Sortino,
  reward/risk, exit-reason hit rates, BUY/SELL accuracy, HOLD
  performance, sample size; `insufficient_sample` explicit below
  threshold (default 30).
- `app/backtesting_engine.py` — orchestrator:
  - `load_certified_ohlcv` → `canonical_data_admission` (rejects
    unauthorized/tampered/unavailable datasets)
  - `check_lookahead` → decision-date isolation for bars, corporate
    actions, fundamentals, sector classifications
  - `survivorship_filter` → identity-universe restriction;
    delisted securities retained when certified (no current-status
    bias); falls back to `IDENTITY_ONLY_UNVERIFIED` without resolver
  - `walk_forward_partitions` → chronological train/val/OOS folds,
    strict ordering, no future leakage
  - `run_strategy_horizons` → wraps `replay_strategy_horizon` for
    T+2/swing/positional/investment; zero-cost runs labelled
    `zero_cost_research_only`
  - `portfolio_risk_simulate` → position sizing, sector
    concentration, max concurrent, stop-loss, cash buffer, blocked-
    signal reasons; positions stay open until exit date so overlap
    correctly blocks
  - `evaluate_components` → strategy-lab component evaluation
    (weights untouched)
  - `classify_signal_outcome` → early/late/immediate timing classes
    for the immutable signal ledger

## T11 — Adversarial coverage (synthetic, labelled)

`tests/test_agent3_backtesting_engine.py` — 20 tests: look-ahead
leakage (bar/CA/fundamentals/sector), invalid decision times,
unverified cost components, verified-override completion, override
rejection, chronological partition ordering, insufficient history,
portfolio caps/concurrency/cash buffer, metric math, insufficient
samples, duplicate signals, missing bars, zero-cost labelling,
early/late outcome classification, entry-before-signal.

## Honest status

`BACKTEST_BLOCKED_DATA` for real NEPSE runs: canonical OHLCV
admission requires manifests with `rights_status=approved`,
`source_validation_status=verified`, `finality_status=final` and
availability ≤ decision cutoff — none are certified yet. The engine
is executable and tested on synthetic fixtures only.

## Round 2 — v2 hardening (BT01–BT14)

- `authenticate_timestamp`: strict tz-aware ISO; missing/malformed/
  naive/post-cutoff all rejected.
- `check_lookahead`: mandatory evidence fields must exist and be
  ≤ decision time; missing → violation.
- `evaluate_instrument_eligibility`: delegates to real
  `historical_segment_eligibility.evaluate_historical_segment`;
  identity-only records rejected; module itself returns
  `approved_backtest_eligible=False` always (exploratory only).
- `simulate_order`: BUY/SELL/HOLD; risk-based sizing; participation-
  cap partial fills; circuit band; settlement lock; stop-gap exits
  at min(stop, open) — never guaranteed stop; cost schedule must
  authenticate (`status=complete` + resolved dated references) else
  rejected.
- `evaluate_exit_path`: settlement-lock stop handling, gap-through
  fills, time exits.
- `portfolio_ledger`: auditable cash/position ledger, settlement-
  restricted proceeds, mark-to-market equity, reconciliation
  residual.
- `walk_forward_partitions`: purge + embargo session gaps.
- `performance_analytics` v2: valid-sample denominators (missing
  returns excluded, never zero), Wilson CI, actual-elapsed CAGR,
  MTM drawdown, separate BUY/SELL accuracy, HOLD performance,
  benchmark-relative alpha/beta, cost sensitivity, JSON-safe
  `_clean` (no NaN/Infinity).
- 31 tests (BT01–BT14 coverage), all synthetic-labelled.

Status: SYNTHETIC_TEST_PASS / READY_FOR_INDEPENDENT_REVIEW.
Real NEPSE runs remain BLOCKED_EXTERNAL (no certified canonical
manifests).
