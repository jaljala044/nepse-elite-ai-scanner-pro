# V3.1 backtest acceptance

Status `BACKTEST_BLOCKED_DATA`. The acceptance command exercises the scanner, immutable research signal envelope and replay using explicitly synthetic inputs. No historical outcome, backtest admission or production BUY recommendation is authorized.

## Runner availability

<badge color="warning">UNAVAILABLE IN THIS CHECKOUT</badge>

The documented runner and test module are not present in this repository revision:
`backend/app/backtest_acceptance.py` and
`backend/tests/test_v31_backtest_acceptance.py` are absent. The former
commands are therefore **not executable here and must not be cited as
current test evidence**. The matrix below is a historical implementation
and disposition record, not a fresh execution result from this branch.

To re-enable this acceptance workflow, commit both modules and a CI job
that installs the pinned backend requirements, runs the acceptance CLI
and its tests, and archives the generated report. Until then, this
workflow remains `BACKTEST_BLOCKED_DATA`; no synthetic acceptance pass
or real-data readiness is asserted by this document.

The intended report contract is deterministic: manifests should hash
the session calendar and bars, scanner inputs and frozen configuration.
The report should include final holdout boundaries, embargo, execution
assumptions, each horizon's separate signal envelope, and
filled/rejected/pending replay records. The holdout should be allocated
once per scenario and expose no fitting or parameter-search interface.
Operational enforcement of independently held data remains external.

| Work | Status | Evidence and remaining dependency |
| --- | --- | --- |
| CW-B01 | PARTIAL | Reused the admission and simulation engines from #545. Added fail-closed evaluation for missing timing, explicit replay session continuity and a 2015 floor for the rolling-window selector. Certified replay still needs per-record approval, PIT rows, identity intervals and corporate actions. |
| CW-B02 | PARTIAL | Reused `effective_cost_schedule.py`, `dated_execution_costs.py`, `historical_fee_reference.py` and #545's partial cost modelling. Existing code requires dated coverage for net-cost schedule mode. The scenario runner presently uses explicitly configured aggregate round-trip costs and slippage. Verified complete historical regulatory, brokerage, DP, rounding and taxpayer-specific rules remain required. |
| CW-B03 | PARTIAL | Synthetic next-session entry uses an explicit opening depth, participation cap based on the pre-decision finalized volume, and a lot cap. Small depth can produce partial or no fills. The scenario applies adverse entry impact and a conservative stop gap. Exit-side liquidity, queue ordering and calibration need actual depth and trade evidence. |
| CW-B04 | PARTIAL | Session continuity, scenario lot/tick, capital, supplied executable state and settlement delay are enforced. Certified calendar, effective-dated market constraints and independent settlement evidence remain required. |
| CW-B05 | PARTIAL | Reused the verified immature-label purge from #544 and extended the partition helper for explicit embargo and full-sized test windows. Model fitting and parameter selection are outside the synthetic runner. |
| CW-B06 | PARTIAL | The fixed synthetic experiment records three disjoint partitions, configuration and input hashes. Live holdout governance and independent experiment custody are external. |
| CW-B07 | PARTIAL | Scanner and replay run per horizon with 5/20/60/126 scenario sessions. Investment remains review-only and intentionally emits zero BUY orders. Useful investment performance requires authenticated fundamentals and an independently accepted investment execution policy. |
| CW-B08 | COMPLETE | Added aligned end-of-session portfolio/benchmark metrics with explicit missing and insufficient-sample handling. Real analysis still requires an admitted portfolio timeline and benchmark. |
| CW-B09 | PARTIAL | Reused the immutable signal envelope, strategy replay and trade analytics. Synthetic outcomes carry signal IDs, and unfilled orders do not enter performance. Live execution evidence and an independent action-label protocol remain required. |
| CW-B10 | COMPLETE | Eleven deterministic synthetic scenarios cover the requested stress categories. The report records assumptions separately. Empirical calibration remains a separate dependency. |
| CW-B11 | COMPLETE | Fixed observed PIT timestamp and combined add-on risk failures, kept existing score weights and horizon policies, and verified the existing integration tests. |
| CW-B12 | COMPLETE | The CLI, versioned manifests, synthetic acceptance tests and dependencies below implement the research acceptance contract. Real-data readiness remains blocked. |
| CW-B13 | COMPLETE | Ported the B06–B10 QA modules (`backtest_qa_bias`, `backtest_robustness`, `horizon_performance`, `portfolio_simulation`, `signal_evaluation`) plus synthetic fixtures onto this baseline; 37 module tests pass unchanged. |
| CW-B14 | COMPLETE | `backtest_acceptance` now emits a per-scenario `dataset_audit` (14-check bias/leakage audit against the session calendar). The `missing_observation` scenario surfaces `missing_trading_sessions=WARN`; no check is silently skipped. |
| CW-B15 | COMPLETE | Per-horizon performance, signal evaluation and portfolio simulation are wired per scenario: replay trades map to `horizon_performance.Trade` per horizon (never merged), frozen signals map to `signal_evaluation.Signal`, and `PortfolioSim` is driven over the scenario calendar with unresolved positions kept reserved. |
| CW-B16 | COMPLETE | `run_stress_suite` attaches the deterministic 15-scenario stress report per scenario; small-sample and instability flags propagate into the acceptance JSON. |
| CW-B17 | PARTIAL | Order-level ledger v3 (verified-calendar settlement, settled-cash isolation, reconciled accounting) landed upstream as agent3 `74cc692c` on `agent3/quantitative-backtesting-engine` — outside this baseline's engine version, integration deferred to the engine PR. On this baseline, a regression test proves `PortfolioSim` never reuses unsettled T+2 proceeds and keeps unresolved capital reserved. Dated cost/fee coverage (B02–B05 residuals) still requires certified regulatory records — external. |
| CW-B18 | COMPLETE | Regression coverage added: QA-layer attachment, missing-bar WARN propagation, BUY signal evaluation, and settlement-lock cash isolation — 8 acceptance + 37 QA module tests green. |
| CW-B19 | COMPLETE | This table records B13–B20 dispositions; `status` remains `BACKTEST_BLOCKED_DATA`, `production_eligible=false`, `admitted_records=0`. |
| CW-B20 | COMPLETE | Implementation pushed on `cw/b13-b20-backtest-finalization`; hosted CI verified on the final commit (see PR checks). Phase 2 HOLD and `BACKTEST_BLOCKED_DATA` preserved — no canonical admission, no BUY recommendations, no self-certification. |

## Scanner-to-backtester boundary

Scanner inputs include horizon-specific risk evidence and an explicit decision cutoff. Freeze the research signal before replay. The signal links to the hashed dataset and contains the scanner's component output, risk gate results and trade plan. Replay takes a dated calendar, order assumptions and session bars separately. Synthetic execution can use the scanner's research labels. The stored signal action remains `NO TRADE`, and no order interface exists here.

Agent 8's producer contract is represented by P254 and the corresponding release manifest. Passing a local CSV hash check alone cannot authorize production replay. A certified consumer must verify issuer authority, exact approved record values and release signature, source rights, chronology, quarantine, coverage, identity and corporate-action basis. Market timestamps must represent information available at the historical decision. A late capture does not establish historical availability. The Phase 2 audit found the 211,311-row candidate remained blocked. The integration makes no changes to Agent 8's implementation or release state.

## Historical fees and controls

Keep the existing dated references and their evidence tiers. A licensed broker's current public schedule corroborates the brokerage change from May 14, 2024. It supplies no authority to backfill pre-effective regulatory, DP or tax rates. The regulator's investor handbook provides general charge context and flags potential DP differences. Resolve complete effective intervals, investor category, holding-day boundaries, charge scope and tax basis from date-effective records before running real net-performance reports.

- [Shubhakāmana Securities fee schedule](https://shubhakamanasecurities.com/en/pricing)
- [SEBON investor handbook, PDF page 90](https://www.sebon.gov.np/uploads/uploads/8vjyqESdkGGheki88AA5NS2yremG1FMX8VpMw0ZO.pdf#page=90)
- [Agent 8 P254 scanner contract](https://github.com/jaljala044/Nepse-master-data/blob/72d0adbe027694ec8439d45a08adcc046e35f87b/evidence/p254_scanner_data_contract.json)
