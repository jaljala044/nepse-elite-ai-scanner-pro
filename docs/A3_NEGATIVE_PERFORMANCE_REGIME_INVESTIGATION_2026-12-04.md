# Agent 3 — Negative Exploratory Performance: Regime Investigation (2026-12-04)

Scope: explain the negative exploratory strategy performance observed
during owner testing **without** optimizing against future data.
All results below are SYNTHETIC_ONLY fixtures — certified historical
data remains BLOCKED_EXTERNAL (Agent-8 eligible_records=0), so no
claim about real NEPSE performance is made or implied.

## Method

`test_strategy_robustness_level4._bars()` synthetic uptrend (140
bars), one `trend_momentum` signal per horizon, replayed through
`scanner_backtest.replay_strategy_horizon` under each
`backtest_robustness` stress scenario (seed=7, cost=0.4%,
slippage=0.2%, sellable_after_sessions=2).

## Results (net_return_pct_compounded)

| scenario              | t+2     | swing   | positional | investment |
|-----------------------|---------|---------|------------|------------|
| baseline              | +1.51%  | +7.77%  | +24.25%    | +24.25%    |
| market_correction     | +0.30%  | +0.30%  | +0.30%     | +0.30%     |
| sideways_market       | +1.61%  | +7.88%  | +24.25%    | +24.25%    |
| sustained_uptrend     | +4.05%  | +12.09% | +24.25%    | +24.25%    |
| sharp_correction      | 0.00%   | 0.00%   | 0.00%      | 0.00%      |
| distribution_regime   | 0.00%   | 0.00%   | 0.00%      | 0.00%      |
| consecutive_losses    | 0.00%   | 0.00%   | 0.00%      | 0.00%      |
| price_gap             | -8.55%  | -8.55%  | -8.55%     | -8.55%     |

Metadata-only scenarios (higher_transaction_costs,
adverse_slippage, reduced_liquidity, delayed_entries/exits,
liquidity_contraction, false_breakout, extended_suspension,
small_sample, parameter_sensitivity, out_of_sample, walk_forward,
bootstrap_uncertainty) produce byte-identical replay output because
`replay_strategy_horizon` consumes fixed cost/slippage parameters,
not per-bar scenario metadata — a documented limitation, not a
result.

## Failure regimes identified

1. **Gap-through-stop (price_gap)**: the ONLY negative regime.
   Overnight gap through the stop fills at bar open below the stop
   (stop_gap rule — guaranteed stop price never assumed). Loss is
   identical across horizons because the gap hits before any
   horizon-dependent exit logic. This is the dominant tail risk for
   any long-only stop-based strategy on NEPSE, where circuit-breaker
   gaps are common.
2. **Correction/distribution regimes**: returns compress to ~0%
   (time-exit at flat prices) — edge disappears but no loss on this
   fixture. Real corrections with gap risk would likely be negative.
3. **Transaction-cost sensitivity** (swing horizon): net return
   declines ~linearly with round-trip cost+slippage —
   8.42% @ 0/0 → 7.77% @ 0.4/0.2 → 6.81% @ 1.0/0.5 → 5.22% @ 2.0/1.0.
   The t+2 horizon (+1.51% baseline) has the thinnest margin: at
   ~1.4% combined round-trip cost+slippage it approaches breakeven
   and beyond that goes negative. **This is the most plausible
   explanation for negative exploratory performance**: realistic
   NEPSE transaction costs (brokerage + SEBON fees + taxes +
   slippage on thin floats) can exceed the short-horizon edge.

## Conclusions (research-only)

- Negative exploratory results are consistent with (a) gap-risk
  regimes and (b) cost drag overwhelming thin short-horizon edges —
  NOT evidence of a scoring defect.
- No parameter changes recommended from synthetic data alone;
  certified historical replay remains required before any
  conclusion about real strategy performance.
- Scoring weights unchanged; no optimization against future data
  was performed (single pre-registered signal per horizon).
