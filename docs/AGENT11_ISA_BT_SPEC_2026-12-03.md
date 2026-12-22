# Agent 11 — ISA-BT Independent Backtesting Acceptance Specification v1.0
Date: 2026-12-03. Spec owner: Agent 11 (QA). Status: ACCEPTANCE_SPEC.
Scope: separately versioned functional acceptance cases created because the
per-ID text of BT01–BT62 was not present in any repository artifact. Original
BT identifiers are preserved: 35 mapped+tested (see
`AGENT11_BT_ENUMERATION_2026-12-03.md`), 27 UNMAPPED — no historical
definitions fabricated. This spec defines NEW identifiers ISA-BT001+ covering
the mandatory functional inventory.

Producer under test: Agent 3 `backend/app/backtesting_engine.py`,
`performance_analytics.py`, `scanner_backtest.py`, `scanner_strategy_lab.py`.
Tested head: `b9c93a73` (v5) / repair `25880264` / PR #556 head `0ce793b4`.
Test command (from the repository root): `cd backend && PYTHONPATH=. python3 ../evidence/agent11_qa/test_agent11_isa_bt.py`.
Producer revision under test is recorded separately above; the evidence file is not a `tests.*` package module.

## ISA-BT001 — Single authoritative engine
Requirement: exactly one execution/accounting engine; no parallel engines.
Evidence: consolidation `fdb6e293` — only `backtesting_engine.py` defines
`portfolio_ledger`/`simulate_order`/`run_backtest`; engine byte-identical to
`b9c93a73`; `backtest_dashboard_export.py` (0ce793b4) is export-only adapter.
Status: VERIFIED (structural + 141 tests green).

## ISA-BT002 — Authenticated historical input
Requirement: cost schedules/datasets usable for certified results only with
`status=complete` + resolved dated references; forged/missing rejected.
Evidence: BT02 mapping; forged cost schedule rejected (v3 suite).
Status: SYNTHETIC_TEST_PASS.

## ISA-BT003 — Point-in-time data availability
Requirement: evidence timestamps strictly tz-aware, ≤ decision cutoff;
missing/naive/malformed/future rejected.
Evidence: BT01/BT03 mapping; `authenticate_timestamp`, `check_lookahead`.
Status: SYNTHETIC_TEST_PASS.

## ISA-BT004 — Look-ahead prevention
Requirement: mandatory evidence fields must exist and be ≤ decision time;
future bar/CA/fundamentals/sector → violation; missing → violation.
Evidence: BT03 mapping; `corporate_action_available_at` included in
mandatory-field check (engine L85-99).
Status: SYNTHETIC_TEST_PASS (incl. new ISA test t03 CA-timestamp case).

## ISA-BT005 — Survivorship bias
Requirement: delisted names retained for verified period; bars after
`delist_date` FAIL; identity-only excluded; `certified_eligible` always [].
Evidence: BT08 mapping; `survivorship_filter`; Q01 fix in QA layer.
Status: SYNTHETIC_TEST_PASS.

## ISA-BT006 — Corporate-action adjustments
Requirement: price series consumed for backtesting must be
corporate-action-adjusted by the certified producer; engine must not silently
mix raw and adjusted prices, and CA evidence timestamps must be PIT-authenticated.
Evidence: engine consumes bars as-given (no in-engine adjustment — correct
separation); `corporate_action_available_at` PIT check verified.
Gap: no engine-level guard detecting unadjusted-bar ingestion — producer-side
responsibility (Agent 4 CA factors). Adjustment correctness itself is verified
at producer (Agent 4 @52e02cb6: 3 curated factors Decimal-exact).
Status: PARTIAL — PIT auth PASS; adjustment consumption documented;
engine-level unadjusted-bar detection NOT_IMPLEMENTED (spec gap → dependency).

## ISA-BT007 — Execution costs
Requirement: fees/slippage/cost schedules validated strictly; zero only via
explicit assumption; cost sensitivity uses gross returns.
Evidence: BT02/BT30/BT31 mapping; strict fee validation; `cost_basis`
labeling (`verified_assumption` vs `zero_cost_research_only`).
Status: SYNTHETIC_TEST_PASS (incl. new ISA test t04 cost-basis labels).

## ISA-BT008 — Settlement accounting
Requirement: settlement advances ONLY through verified session dates;
settled/unsettled buckets separate; split reconciliation residual = 0.
Evidence: BT45 mapping; `_session_settle_date`; CASE D split verification.
FIX_VERIFIED at `c60df885` (PR #561): settlement driver now iterates the
union of valuation dates and ALL verified session dates. Independent repro:
marks end sess[5], verified sessions to sess[14], settle sess[7] mark-free
-> final_settled_cash=105,000, unsettled=[], final_equity=105,000 (was
50,000). accounting_cutoff (last verified session 2024-01-16) now exposed
separately from last_valuation (2024-01-07). Agent 3's prior test that
codified the defect was corrected in the same delivery.
Status: VERIFIED_COMPLETE (synthetic).

## ISA-BT009 — Available trading cash
Requirement: BUY funded only by settled cash; unsettled proceeds cannot fund
buys; `available_trading_cash` distinguished from last-valuation cash.
Evidence: BT05/06/15–23 mapping; `test_buy_requires_settled_cash_only`;
D-A3-02 labels (`final_settled_cash`/`available_trading_cash`/`last_valuation`).
Status: SYNTHETIC_TEST_PASS for restriction logic; cash AMOUNT correctness
gated by ISA-BT008 defect.

## ISA-BT010 — Position sizing
Requirement: risk-based sizing; rejected orders cannot modify positions.
Evidence: BT04–07 mapping; `test_risk_sizing`, `test_rejected_order_cannot_modify_positions`.
Status: SYNTHETIC_TEST_PASS.

## ISA-BT011 — Portfolio exposure
Requirement: sector/position exposure = remaining qty × current PIT marks;
missing marks fail closed; no cost-basis substitution.
Evidence: BT27/28 mapping; CASE B/F.
Status: SYNTHETIC_TEST_PASS.

## ISA-BT012 — Liquidity and slippage
Requirement: participation-cap partial fills; liquidity missing → reject;
slippage applied via verified assumption; circuit band enforced.
Evidence: BT04–07 mapping; `round_trip_slippage_pct` plumbing;
`test_partial_fill`, `test_liquidity_missing_rejected`, `test_circuit_blocked`.
Status: SYNTHETIC_TEST_PASS.

## ISA-BT013 — Entry and exit ordering
Requirement: entry only at next session open after signal; no entry before
signal; stop-gap exits at min(stop,open); time exits.
Evidence: BT04–07 mapping; `test_buy_next_session_open`,
`test_entry_before_signal_impossible`, `test_stop_gap_no_guaranteed_fill`.
Status: SYNTHETIC_TEST_PASS.

## ISA-BT014 — Walk-forward validation
Requirement: chronological train/validation/OOS with frozen parameters.
Evidence: BT14 mapping; `walk_forward_eval`.
Status: SYNTHETIC_TEST_PASS.

## ISA-BT015 — Purged training/testing partitions
Requirement: purge + embargo session gaps; disjoint ordered partitions.
Evidence: BT08/09 mapping; `walk_forward_partitions`.
Status: SYNTHETIC_TEST_PASS.

## ISA-BT016 — Out-of-sample performance
Requirement: OOS partition reported separately; censored outcomes separated;
never mixed into certified claims.
Evidence: partition labels enforced (`explicit_partition_required`);
`classify_signal_outcome` censored handling.
Status: SYNTHETIC_TEST_PASS.

## ISA-BT017 — Trade-level reconciliation
Requirement: independent rebuild of holdings+cash from immutable events;
per-account settled/unsettled/holdings verification; tamper → nonzero residual.
Evidence: BT33 mapping; `independent_reconciliation` (v5 per-account split).
Status: SYNTHETIC_TEST_PASS.

## ISA-BT018 — Drawdown and recovery
Requirement: MTM max drawdown over equity curve; recovery behavior reported.
Evidence: `max_drawdown_mtm` verified (100→120→90→110 = 25% exact).
RESOLVED at `c60df885`: `drawdown_profile` adds max_dd, dd duration,
time-underwater %, current/unrecovered dd, longest recovery, recovery
factor. Independently verified on curve [100,120,90,110,100,130]:
max_dd=25.0%, duration=3, underwater=50%, recovery=3, factor=1.2 — all
exact. Status: SYNTHETIC_TEST_PASS.

## ISA-BT019 — Profit factor
Requirement: PF computed over valid returns only; reference math exact.
Evidence: case G analytics (PF=2 exact); missing returns excluded.
Status: SYNTHETIC_TEST_PASS.

## ISA-BT020 — Expectancy
Requirement: expectancy = mean net return over valid samples; reference exact
(2.5% case verified).
Status: SYNTHETIC_TEST_PASS.

## ISA-BT021 — Win rate
Requirement: win rate over valid (non-missing, non-breakeven-separate) returns;
Wilson CI; NaN-safe.
Evidence: 33.333%/1.6667% case exact; breakeven bucketed separately.
Status: SYNTHETIC_TEST_PASS.

## ISA-BT022 — BUY/SELL/HOLD accuracy
Requirement: directional accuracy computed separately per side; HOLD
performance separated from time-exit trades.
Evidence: v4 `_side_acc`/`_hold_perf`; `test_separate_buy_sell_accuracy`.
Status: SYNTHETIC_TEST_PASS.

## ISA-BT023 — Target and stop execution
Requirement: stop-gap fills at min(stop,open) — never guaranteed stop;
target/stop provenance verified ≤ decision time.
Evidence: `evaluate_exit_path`; `_verified` provenance checks in replay.
Status: SYNTHETIC_TEST_PASS.

## ISA-BT024 — Four-horizon performance
Requirement: t_plus_2 / swing / positional / investment evaluated separately
with horizon-appropriate session windows.
Evidence: `HORIZONS` min/max windows; `run_strategy_horizons` iterates all
4 horizons × partitions; horizon window enforcement (v5); new ISA test t02
verifies 4×N result structure + cost-basis labels on empty input.
Status: SYNTHETIC_TEST_PASS.

## ISA-BT025 — Regime sensitivity
Requirement: performance reported across market regimes where regime
evidence exists; regime absence must not silently produce regime claims.
RESOLVED at `c60df885`: `backtest_dashboard_export` gates regime labels to
SUPPORTED_REGIMES {bull,accumulation,markup,sideways,distribution,
markdown,correction}; missing/unrecognized -> "unknown", never inferred
from price action; `by_regime` metric breakdown emitted. regime label is
producer-supplied evidence, not engine-inferred.
Status: SYNTHETIC_TEST_PASS.

## ISA-BT026 — Missing-data restrictions
Requirement: missing marks/fees/liquidity/sector mapping → reject or
fail-closed; never zero-fill, never cost-basis substitute for risk auth.
Evidence: BT01/07/27/28 mappings; `mark_evidence_certified` flag;
missing sector mark blocks (CASE F).
Status: SYNTHETIC_TEST_PASS.

## ISA-BT027 — Deterministic reproduction
Requirement: identical inputs → byte-identical outputs; no wall-clock,
randomness, or dict-order dependence in results.
Evidence: engine is pure functions over Decimal inputs; new ISA test t01
asserts two identical ledger runs produce identical JSON serialization.
Status: SYNTHETIC_TEST_PASS.

## Summary
- PASS (26): ISA-BT001–005, 007, 008, 009–017, 018, 019–024, 025, 026, 027
- PARTIAL (1): ISA-BT006 (producer-side adjustment verified; engine
  unadjusted-bar guard absent)
Total: 26 PASS + 1 PARTIAL = 27 requirements.
Updated 2026-12-03 L4 @c60df885: D-A3-02 FIX_VERIFIED, ISA-BT018/025 resolved.
