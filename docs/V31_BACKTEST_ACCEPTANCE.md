# V3.1 backtest acceptance

Status `BACKTEST_BLOCKED_DATA`. The acceptance command exercises the scanner, immutable research signal envelope and replay using explicitly synthetic inputs. No historical outcome, backtest admission or production BUY recommendation is authorized.

Run from `backend` in the project's Python environment:

```bash
python -m app.backtest_acceptance --output /tmp/nepse-v31-backtest-readiness.json
PYTHONPATH=tests python -m unittest test_v31_backtest_acceptance
```

The report is deterministic for this implementation. Its manifests hash the session calendar and bars, scanner inputs and frozen configuration. The output includes the final holdout boundaries, embargo, execution assumptions, each horizon's separate signal envelope, and filled/rejected/pending replay records. The command allocates the holdout once per scenario and does not expose a fitting or parameter-search interface. Operational enforcement of independently held data remains external.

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

## Scanner-to-backtester boundary

Scanner inputs include horizon-specific risk evidence and an explicit decision cutoff. Freeze the research signal before replay. The signal links to the hashed dataset and contains the scanner's component output, risk gate results and trade plan. Replay takes a dated calendar, order assumptions and session bars separately. Synthetic execution can use the scanner's research labels. The stored signal action remains `NO TRADE`, and no order interface exists here.

Agent 8's producer contract is represented by P254 and the corresponding release manifest. Passing a local CSV hash check alone cannot authorize production replay. A certified consumer must verify issuer authority, exact approved record values and release signature, source rights, chronology, quarantine, coverage, identity and corporate-action basis. Market timestamps must represent information available at the historical decision. A late capture does not establish historical availability. The Phase 2 audit found the 211,311-row candidate remained blocked. The integration makes no changes to Agent 8's implementation or release state.

## Historical fees and controls

Keep the existing dated references and their evidence tiers. A licensed broker's current public schedule corroborates the brokerage change from May 14, 2024. It supplies no authority to backfill pre-effective regulatory, DP or tax rates. The regulator's investor handbook provides general charge context and flags potential DP differences. Resolve complete effective intervals, investor category, holding-day boundaries, charge scope and tax basis from date-effective records before running real net-performance reports.

- [Shubhakāmana Securities fee schedule](https://shubhakamanasecurities.com/en/pricing)
- [SEBON investor handbook, PDF page 90](https://www.sebon.gov.np/uploads/uploads/8vjyqESdkGGheki88AA5NS2yremG1FMX8VpMw0ZO.pdf#page=90)
- [Agent 8 P254 scanner contract](https://github.com/jaljala044/Nepse-master-data/blob/72d0adbe027694ec8439d45a08adcc046e35f87b/evidence/p254_scanner_data_contract.json)
