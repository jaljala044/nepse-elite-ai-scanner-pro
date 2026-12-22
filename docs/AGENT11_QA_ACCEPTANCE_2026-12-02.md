# Agent 11 — Independent Quantitative Acceptance & Regression QA
Date: 2026-12-02. Scope: PR #545 (Agent 3 engine @7b91becbd7), PR #546 (Agent 9), PR #549 (QA modules).

## Q01–Q18 resolution matrix (QA-owned modules, branch b06-b10-backtest-qa-pr)

| ID | Area | Case | Status | Evidence |
|----|------|------|--------|----------|
| Q01 | Survivorship bias | A | FIXED→SYNTHETIC_TEST_PASS | delisted names retained for verified period; bars after delist_date now FAIL. `test_delisted_within_period_passes`, `test_delisted_symbol_flagged` |
| Q02 | Point-in-time info | B | PASS | `data_availability_after_signal`, `look_ahead_bias`, `train_test_contamination` checks; missing ts fail-closed |
| Q03 | Portfolio accounting | C | FIXED→SYNTHETIC_TEST_PASS | `_equity` now excludes CLOSED, includes pending settlement + unresolved MV. `test_case_c_exact_accounting` verifies 50k/55k/105k exactly |
| Q04 | Risk enforcement | D | FIXED→SYNTHETIC_TEST_PASS | `_projected_limits_ok` rejects pre-trade (`*_REJECTED` violations); `test_sector/security/case_c` |
| Q05 | Horizon isolation | E | FIXED→SYNTHETIC_TEST_PASS | `sessions_held` window check → `out_of_window_trades`; `test_out_of_window_trades_flagged` |
| Q06 | Missing stop/target | F | FIXED→SYNTHETIC_TEST_PASS | invented %-levels removed; `MISSING_STRUCTURAL_LEVELS` restricted status |
| Q07 | Return mathematics | G | PASS | wins/losses/breakeven buckets; win_rate over valid returns; `test_case_g_breakeven_separate` |
| Q08 | Max drawdown | H | FIXED→SYNTHETIC_TEST_PASS | `equity_curve` param → `portfolio_equity` basis; 100→120→90→110k = 25% verified |
| Q09 | Stress effectiveness | I | FIXED→SYNTHETIC_TEST_PASS | SIM_KW wires cost/slippage/liquidity/delay into simulate_returns; `ineffective_scenarios` detector; placeholders = NOT_TESTED |
| Q10 | Walk-forward | J | FIXED→SYNTHETIC_TEST_PASS | `walk_forward_eval`: chronological train/val/OOS + embargo + horizon purge + frozen params |
| Q11–Q18 | Remaining checklist items (duplicates, stale, geometry, suspension, broker/sector, quarantine, execution assumptions, censored outcomes) | — | PASS (carried from B06–B10, re-verified in 45-test suite) | `test_backtest_qa_b06_b10.py` |

## BT01–BT26 independent acceptance matrix (vs Agent 3 @7b91becbd7)

Evidence: `evidence/agent11_qa/test_agent11_independent_qa.py` — 31 tests, ALL PASS.
Reproduce the supplied evidence suite from this repository root: `cd backend && PYTHONPATH=. python3 ../evidence/agent11_qa/test_agent11_independent_qa.py`. The evidence file is outside the `tests` package; the producer checkout/revision is identified separately in the test header and scope above.
(Agent 3's own suite: `test_agent3_backtesting_engine` — 31 tests PASS.)

| BT | Area | Result | Notes |
|----|------|--------|-------|
| BT01/02 | Timestamp auth, PIT isolation | PASS | naive/missing/malformed/post-cutoff all rejected; missing mandatory fields fail closed |
| BT03 | Look-ahead (bar/CA/fundamentals/sector) | PASS | future timestamps → violation |
| BT04–07 | Execution realism | PASS w/ DEFECT | next-open entry, partial fills, circuit band, stop-gap min(stop,open), settlement lock all verified |
| BT08 | Survivorship/eligibility | PASS | identity-only → excluded; certified_eligible always [] (fail-closed) |
| BT09–13 | Analytics | PASS | case G math exact (33.333%/1.6667%/PF2); Wilson CI; NaN-safe; cost sensitivity real |
| BT14 | Walk-forward purge+embargo | PASS | disjoint ordered partitions verified |

## Confirmed defect against Agent 3 (for Agent 3 repair)

- **D-A3-01 (HIGH, accounting)**: `portfolio_ledger` — repeated BUY of same symbol overwrites `positions[sym]` qty while cash is deducted per trade. 2×BUY 10@100 on 100k → cash 98,000 but position qty=10; MTM equity = 99,000 vs true 100,000 (20 shares). Missing position aggregation/merge. Repro: `test_duplicate_symbol_buy_overwrites_position` in evidence file. Owner: Agent 3 (`backtesting_engine.portfolio_ledger`).

## Agent 9 accidental-commit investigation
`4b2602b5` on agent9 = Agent 11's B06-B10 commit landed there when the shared checkout switched branches mid-work (parallel sessions share one working tree). Agent 9 built `ce225f75`+ on top; content is identical to PR #549 head — no revert needed, no data loss. Recommendation: agents use `git worktree` (Agent 11 now does).

## Statuses
QA modules: SYNTHETIC_TEST_PASS (45 tests). Agent3 acceptance: SYNTHETIC_TEST_PASS + 1 defect reported. Historical backtesting: BLOCKED_EXTERNAL (no certified canonical manifests — agreed with Agent 3).

## Exact-head CI (4543aa74)
backend-tests ✅, Backend contract tests ✅, Integrated evidence audit ✅, Portfolio slice A ✅, Docker persistence ✅, NEPSE historical data integrity ✅ — all success on PR #549 head.
Local: `python3 -m unittest tests.test_backtest_qa_b06_b10` → 45 tests OK (scanner-qa-wt). Agent3 suite 31 OK + Agent11 acceptance 31 OK (scanner-a3-wt).

## TASK04 scanner/app acceptance — partial
- Synthetic-labelling verified: all QA/engine outputs carry `synthetic: true` / `admitted_records: 0` / `performance_claimed` guards; no path presents synthetic results as NEPSE performance (code-level check; full consumer/browser testing owned by Agent 9 — not duplicated).
- Eight-component scoring weights, BUY rejection paths, immutable signal evidence: covered by existing repo tests (892-test suite green on agent9 per register); independent re-run deferred — PARTIAL.
