# Agent 3 — P0 Quantitative Runtime & Execution Defect Closure (2026-12-05)

Branch: `agent3/p0-quantitative-runtime` (off `origin/main`).
Historical engine freeze `9bd1f1da` (PR #564) untouched — verified
separately on `agent3/l5-historical-portfolio-validation`.

## T01 — Walk-forward lineage failures (Agent-9 head bb9fc358+)

Reproduced: with `NEPSE_QUARANTINE_LEDGER*` configured, four
`test_walk_forward_report` tests and two `test_scenario_validation`
tests failed on missing `symbol`/`constituent_sessions` lineage.
Lineage validation itself is correct and was NOT weakened — fixtures
now carry valid synthetic lineage (`_row`/`_lineage` helpers), so the
stricter path is exercised under BOTH configured and unconfigured
registries. Full discover under a pinned synthetic ledger: the only
remaining failures were the unattributable-row crash (fixed, see T04
class note) and the known host-TZ defect (fixed below).

## T02 — Historical execution safety (frozen head 9bd1f1da)

Retested on `/tmp/l5-wt` @ `9bd1f1da`: `test_da3_closure_level4`,
`test_agent3_backtesting_engine`, `test_postfreeze_verification`,
`test_backtest_realism_stress_level5` — 118 tests green (3 env-gated
skips). Membership digest, suspension restrictions, forged-fill
rejection, tampered-generation rejection and tradeable-session rules
unchanged.

## T03 — Settlement-without-valuation-mark (D-A3-02)

Verified ALREADY CLOSED at `c60df885` on the L5 branch:
`portfolio_ledger` drives `_settle_through` over the union of
valuation dates and the VERIFIED session calendar; settlement only
advances on verified sessions; `final_settled_cash`,
`available_trading_cash`, `last_valuation`, `unsettled_proceeds` and
`final_equity` are reported as five distinct measures.
`test_da3_closure_level4.py` covers T+2 weekend/holiday skip,
mark-free settlement sessions, simultaneous settlements, partial
execution, incomplete-calendar fail-closed, unsettled-cannot-fund-buy
and open-position coexistence — all green. No code change needed;
no test was weakened.

## T04 — Quarantine test isolation + unattributable-row defect

1. `test_unconfigured_registry_blocks_verified_mark` (Agent-10/11
   adversarial file, identical blob across agent branches) failed
   under any configured `NEPSE_QUARANTINE_*` env — test isolation
   defect, NOT portfolio logic. `resolve_price_mark` correctly fails
   closed unconfigured and resolves via the pinned ledger when
   configured. Hermetic env isolation applied on branch
   `agent3/p0-portfolio-evidence-test-isolation` (off Agent-10 head
   `23741b10`); 31 tests green under both env states.
2. REAL DEFECT fixed in `app/quarantine_guard.py`:
   `filter_quarantined_feature_rows` crashed the whole feature
   pipeline (`ValueError: missing quarantine lookup symbol`) whenever
   a pinned ledger was configured and a market row lacked symbol or
   canonical date — e.g. designed `identity_status=unmapped` broker
   rows. Rows the (symbol, day) ledger cannot attribute now pass the
   ledger check as inapplicable (they still face explicit quarantine
   markers and every downstream admission contract); attributed rows
   are filtered exactly as before. Regression test added.

## T05 — Market health & sector rotation

`market_health_pipeline.build_market_health_snapshot` already
orchestrates the five evidence-gated components (NEPSE index trend,
breadth, turnover, sector participation, volatility) over verified
session calendars with record-level provenance; `/v1/market-health`
honestly reports `insufficient_evidence` rather than computing
unsupported scores. `verified_sector_rotation` covers sector
relative strength. 156 targeted tests green. No unsupported market
score is calculated anywhere.

## T06 — Scanner integration

`app/scoring_engine.py` implements the frozen weights verbatim:
wyckoff 25, trend 25, relative_strength 15, broker 10, volume 10,
liquidity 5, sector 5, smc 5. Missing components are NEVER imputed
as neutral — `coverage_pct`, `missing_components`, `coverage_status`
(insufficient/provisional/complete) are exposed; BUY requires
complete coverage + HIGH stage-1 + confirmed structure + liquidity +
tradeable market + >=2R + no hard blocks. `build_component_scores`
rejects non-`observed` upstream statuses (SMC `experimental_only`
not admitted). Weights unchanged.

## T07 — Four-horizon research engine

- `horizon_outcomes.HORIZONS`: t_plus_2, swing, positional,
  investment — forward close-reference measurement on verified
  sessions only.
- `early_entry_exit_signals.HORIZONS`: t_plus_2, swing, positional —
  evidence-gated entry/stop/invalidation/targets/reward-risk plans;
  every price level requires verified chart provenance.
- `trade_geometry.plan_long`: t_plus_2, swing geometry.
- `strategy_horizon_policy`: swing/positional holding bands.
- GAP (reported, not invented): no evidence-backed trade-plan
  interface exists for the `investment` horizon — horizon outcome
  measurement exists, plan geometry does not. Per "unsupported
  levels remain unavailable", no investment-horizon rules were
  fabricated; flagged for Agent-11/product decision.

## T08 — Historical runner & performance statistics

`performance_statistics.summarize` + `risk_adjusted` compute
win rate, expectancy, profit factor, drawdown, Sharpe/Sortino/IR only
from `closed_scenario` hypothetical trades with exact verified-session
calendar matching — otherwise `unavailable`/`insufficient_history`.
Real certified backtesting remains BLOCKED (`eligible_records=0`,
unsigned approvals rejected) per the frozen L5 runner.

## T09 — Research signal journal

`signal_tracking.freeze_signal` + `signal_store` (append-only
DuckDB): content-addressed immutable records preserving decision
time, horizon, action (NO TRADE only), methodology, evidence with
availability cutoffs, details payload, research_only classification;
`verify_signal` hash-checks on read; production recommendations
rejected at freeze and store time. Generation identity flows through
`details` (caller-supplied); scores/coverage likewise — no historical
signal is mutated by outcomes (outcomes stored separately,
content-addressed).

## T10 — Runtime API delivery for Agent 9

Standalone modules ready for registration (Agent-9 owns app
registration only):

| Service | Module | Contract |
|---|---|---|
| Market health | `app.market_health_pipeline.build_market_health_snapshot` | kwargs in → research_only snapshot out; raises on invalid calendar |
| Sector rotation | `app.verified_sector_rotation` + `sector_strength_features` | point-in-time manifests → research_only rotation |
| Scanner scoring | `app.scoring_engine.score_feature_bundle` / `score_scan` | feature_bundle + gates → composite/coverage/action |
| Research ranking | `app.feature_pipeline.build_feature_snapshot` → `component_candidates` | records + decision_time + expected_symbols → per-symbol component bundles |
| Trade plan | `app.early_entry_exit_signals` + `app.trade_geometry.plan_long` | verified evidence → NO_TRADE default, BUY only with full gates |
| Historical runner | L5 `app.historical_backtest_runner` (PR #564) | BLOCKED_EXTERNAL until eligible_records>0 + authenticated approval |
| Signal journal | `app.signal_store.store_signal` / `verify_signal` | envelope → immutable research_only record |

## T11 — Evidence

- This branch: walk-forward/scenario lineage fixtures, quarantine
  unattributable-row fix + regression, broker_daily_history UTC pin
  (same fix as L5 `cb9b06ff`-era), requirements pin
  `opentelemetry-api<1.46` (fastapi telemetry 500 incident,
  fastapi/fastapi#16871 — on PR #572 branch).
- `agent3/p0-portfolio-evidence-test-isolation`: T04 hermetic fix.
- L5 frozen head retest: 118 tests green.
- Main-based targeted suite: 156 + 38 tests green, with and without
  configured quarantine ledger.

Frozen: scoring weights, admitted_records=0, production AI + BUY
DISABLED, no merges, $0 spend.
