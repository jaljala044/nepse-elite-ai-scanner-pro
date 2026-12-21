# Agent 11 — Independent Quantitative Acceptance & Regression QA (checkpoint)

Assignment V4.0. Repo: jaljala044/nepse-elite-ai-scanner-pro (local: "/Users/mac/Desktop/Nepse Elite V3.01/nepse-elite-ai-scanner-pro").

## PR landscape (verified 2026-12-02)
- PR #545 Agent3 backtesting engine: branch `agent3/quantitative-backtesting-engine` @ `7b91becbd7`, base `six-strategy-backtest-comparison`, draft.
  Files: backend/app/{backtesting_engine,idpat_backtest,scanner_backtest}.py; tests test_agent3_backtesting_engine.py, test_idpat_risk_backtest.py, test_scanner_backtest_comparison.py; docs AGENT3_QUANTITATIVE_BACKTESTING_ENGINE.md, IDPAT_4_RISK_BACKTEST.md, SIX_STRATEGY_BACKTEST_COMPARISON.md.
- PR #546 Agent9 integration: `agent9/final-application-integration` @ `e6f414803b`, base main, draft.
- PR #549 MY B06-B10 QA: `b06-b10-backtest-qa-pr` @ `defd9c7246`, base main, draft, CI all green.
  Modules: backend/app/{backtest_qa_bias,horizon_performance,portfolio_simulation,signal_evaluation,backtest_robustness}.py; tests/fixtures/backtest_synthetic.py; tests/test_backtest_qa_b06_b10.py (37 tests).

## Known issues / decisions
- Accidental commit `4b2602b5` on agent9 = duplicate of my B06-B10 work (parallel branch switch mid-work). Agent9 built `ce225f75`+ on top. DO NOT revert; content identical, harmless duplication. Document in QA report.
- Q01–Q18 defect list NOT yet located: PR #549 has zero review comments. Search agent3 branch docs, PR bodies, issues next.
- BT01–BT26 = Agent3 acceptance test IDs — likely enumerated in docs/AGENT3_QUANTITATIVE_BACKTESTING_ENGINE.md or PR #545 body.
- Local checkout currently on agent9/final-application-integration — DO NOT switch; use `git worktree add` for QA branch work per assignment.
- GitHub authentication: use the configured GitHub connector or an approved credential manager; never print, copy into logs, or expose credential values. `gh` CLI was not installed at this checkpoint.
- Tests: unittest only (no pytest). Run: `cd backend && python3 -m unittest discover -s tests` (CI command). My tests also runnable as `python3 -m unittest tests.test_backtest_qa_b06_b10`.
- Companion repo for data: "/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data" branch research/v301-master-admission (213,051 Tier-A admitted post release-gate).

## Task status (strict V4.0 labels)
- T01 consolidate: IN_PROGRESS (PRs inspected; Agent3 engine files located; ownership matrix pending)
- T02 Q01-Q18 repair: NOT_STARTED (defect list unlocated)
- T03 Agent3 adversarial acceptance BT01-26: NOT_STARTED
- T04 scanner/app acceptance: NOT_STARTED
- T05 evidence package + QA PR: NOT_STARTED

## Mandatory acceptance cases A-J (TASK02) — implement as QA tests:
A survivorship: delisted symbol keeps verified historical period eligibility.
B point-in-time: features published after decision ts must fail; post-signal execution data OK for outcomes only; missing timestamps fail closed.
C portfolio accounting exact numbers: cash 100k, buy 100@500 → cash 50k equity 100k; sell@550 → cash 50k unsettled 55k qty 0 equity 105k; after settlement cash 105k unsettled 0 equity 105k. Plus partial sales, fees, dup orders, settlement failures.
D risk: order exceeding sector allocation must be rejected/reduced BEFORE execution (post-hoc violation log insufficient).
E horizon isolation: 504-session horizon can't complete in 3 obs; verified session calendars; no cross-window consumption; 4 horizons separate.
F missing stop/target → unavailable/restricted, never invent %-levels.
G return math: +10/-5/0/missing → valid 3, wins 1, losses 1, BE 1, missing 1, winrate 33.3333%, expectancy 1.6667%, PF 2.
H max DD on equity 100k→120k→90k→110k = 25% (equity basis, not cumulative profit).
I stress must actually perturb authoritative simulator (costs→net returns, slippage→fills, liquidity→qty/block, delays→timing); placeholders = NOT_TESTED.
J walk-forward: real train/val/OOS partitions, horizon purging+embargo, frozen params; placeholders NOT_TESTED never PASS.

## Next actions on resume
1. `git fetch origin`; read docs/AGENT3_QUANTITATIVE_BACKTESTING_ENGINE.md + PR545 body for BT01-26/Q-lists; read backtesting_engine.py.
2. Create worktree: `git worktree add ../scanner-qa-wt b06-b10-backtest-qa-pr` (or new qa branch off it).
3. Write ownership matrix doc; fix my QA modules per cases A-J (my portfolio_sim already close to C/D spec — verify exact numbers; add missing pieces).
4. Adversarial tests vs Agent3 engine (read-only, report defects w/ repro).

## Agent3 engine details (from docs/AGENT3_QUANTITATIVE_BACKTESTING_ENGINE.md @7b91becb)
- Branch has 2 commits: 3cd7bcb9 (v1 engine) + 7b91becb (v2 hardening "Round 2" — assignment's "Round 3" may mean this or pending work).
- Modules: app/execution_cost_model.py, app/performance_analytics.py, app/backtesting_engine.py + reused scanner_backtest.replay_strategy_horizon (4 horizons, T+2 settlement), canonical_data_admission, historical_fee_reference, historical_segment_eligibility, signal_store/tracking.
- Key APIs to adversarially test: authenticate_timestamp, check_lookahead, survivorship_filter, walk_forward_partitions (purge+embargo), simulate_order (partial fills, circuit band, settlement lock, stop-gap at min(stop,open)), evaluate_exit_path, portfolio_ledger (cash/position reconciliation, MTM equity), performance_analytics v2 (Wilson CI, CAGR, Sortino, alpha/beta, cost sensitivity), classify_signal_outcome, evaluate_instrument_eligibility (always approved_backtest_eligible=False).
- Their tests: backend/tests/test_agent3_backtesting_engine.py (31 tests BT01-BT14 coverage).
- Status claimed: SYNTHETIC_TEST_PASS / READY_FOR_INDEPENDENT_REVIEW; real runs BLOCKED_EXTERNAL.
- BT15-BT26 IDs not found in doc — likely defined in assignment text itself (26 items listed under TASK03) or a later Agent3 round; map assignment's 26 bullet items to BT IDs myself.
- Q01-Q18 still unlocated — may be MY QA defects to enumerate (TASK02 says "Resolve Q01–Q18" = the 18 defect areas implied by cases A-J + checklist); define Q-register myself mapping to mandatory cases.
