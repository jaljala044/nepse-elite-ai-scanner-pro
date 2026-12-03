## Agent 3 — Level 5 F01–F02 Final Handoff @ 34a8eab8 (PR #564, 2026-12-03)

Branch `agent3/l5-historical-portfolio-validation` @ `34a8eab8b880e16e2faf843a7a17bda004490899`. Status: READY_FOR_INDEPENDENT_REVIEW.

- F01 correction reconciliation: docs/F01_CORRECTION_POPULATION_RECONCILIATION_2026-12-03.md. Record-level set comparison vs Agent-10 PR #77 @0fd0d7b0 — ledger v5 1,489 rows = Agent-3 1,423 accepted + 66 rejected (60 turnover-field: canonical schema carries no turnover dimension; 6 empty original_value AHPC fail72 rows). Owner review cohort 1,397 ⊂ proposals; +26 = FAIL-72 verified-field + REBIND_SINGLE_SOURCE candidates outside owner cohort; +5 SKBBL 2014-09-18 pre-2015 cells out of impact-sim scope; impact staged 1,418 ⊂ proposals. PROPOSED status alone proven insufficient — turnover rows carry valid PROPOSED status yet rejected (2 new regression tests).
- F02 portfolio risk: portfolio_simulation aggregate open risk now FAILS CLOSED — any OPEN position missing valid stop makes aggregate unverifiable (AGGREGATE_OPEN_RISK_UNVERIFIABLE); negative computed risk cannot offset positive exposure. +6 adversarial tests: stops above entry, trailing stops, partial execution scaling, missing stops, negative-risk non-offset, overlapping horizons via horizon_exposure. Proposed limits remain research config — NOT promoted to production.
- F03 Agent-9 compat: correction_impact/market_regime_feed/signal_tracking are additive modules; API label allowlist unchanged; unavailable historical metrics stay explicitly unavailable.
- F04: PR #564 description update blocked — no GitHub token in environment; this register entry + head SHA is the Agent-11 submission. Artifact: F01 doc + test files in commit.
- F05: implementation frozen. Resume only for acceptance defects, certified datasets, verified CA evidence, consumer integration failures.

Tests: 310 targeted green. No merges, no activation, $0 spend. Certified history BLOCKED_EXTERNAL; CA manifests pending Agents 4/8/10; Agent-11 acceptance external. Production AI recommendations DISABLED.

## P3-BT Level-5 Completion — T07/T09/T12/T14/T16 (Agent 3, 2026-12-03)

Branch `agent3/l5-historical-portfolio-validation` @ `c2695417e44833748dc4b32a95cc7af63f977b21` (PR #564 draft). Exact-head CI on c2695417: 4/4 check runs SUCCESS.

- T07 certified historical data: Agent-8 PR #76 @ed9ef0c6 (master-data repo, "L3: final canonical release hardening") + agent8/l4-canonical-release-integration inspected. ALL certification summaries (rel-2026-12-02n through v) still eligible_records=0 — ca_clearance UNVERIFIED for every record (no per-record CA evidence), gate_approval unauthenticated (attestation_version_unsupported). Agent-1 P350 factual certification: 7,574/11,743 REVIEW_READY records are factual-eligibility CANDIDATES pre-authorization — explicitly NOT certification (CA_WINDOW_CONFLICT symbols incl DHEL/EBL/EDBL/GBBL/ICFC/KSBBL/MANDU/MEHL, agent10_overlap 1,168). BACKTEST_BLOCKED_DATA preserved — mandatory dimensions unsatisfied.
- T09 portfolio risk qualification: portfolio_simulation extended — Position gains stop_price/horizon/correlation_group; NEW PROPOSED research limits (max_risk_per_trade_pct, max_aggregate_open_risk_pct, max_horizon_exposure_pct, max_correlation_group_pct — labeled proposed config, NOT production policy). Aggregate open risk = sum qty*(entry-stop); unstopped positions surfaced via open_risk_unstopped_count, never assumed zero. test_portfolio_risk_matrix_level5.py: 9-test acceptance matrix — concurrent orders, partial executions (engine-level), settlement-aware cash (unsettled can't fund), sector/position caps, aggregate open risk, per-horizon capital allocation, correlation-group caps, same-capital-no-double-funding.
- T12 strategy ablation: test_strategy_ablation_level5.py — 7 deterministic tests on isolated synthetic evidence: component removal reduces coverage honestly (cluster-dedup verified: score 7350/90=81.67), removed features never neutral-filled, unverified components withhold, score=100 still RESEARCH_ONLY_NO_TRADE (risk gates unaffected), coverage threshold withholds. No scoring weights changed; historical predictive value BLOCKED_EXTERNAL.
- T14 correction impact: NEW correction_impact.py consumes Agent-10 v5 ledger schema (verified @23eaa1d3): PROPOSED-status-only admission (ADMITTED rows rejected), before/after deltas per cell, research-only replay returning corrected COPIES (inputs never mutated, conflicting proposals fail closed). Real v5 smoke: 1,489 rows -> 1,423 accepted proposals / 247 symbols / 66 rejected / admitted_records=0 (open-field repairs dominate: 1,148 open, 79 high, 79 low, 62 close, 55 volume). Agent-7 PR #70 @adbea843 (131 SFCL VERIFIED_OC recoveries) and Agent-5 PR #72 @d80bf55b (32 corrected broker dates) inspected — artifact heads recorded for replay coordination.
- T16: this register entry + PR #564 head c2695417 is the Agent-11 submission package; 295 targeted tests green.

295 targeted tests green. No merges, no production activation, $0 spend. Production AI recommendations DISABLED.

## P3-BT Level-5 Historical Strategy Validation & Portfolio Execution (Agent 3, 2026-12-03)

Branch `agent3/l5-historical-portfolio-validation` @ `75c4a4b52f470a61afcc427a6cd551bb9a033dd6` (from L4 head 23c1b9bf; PR #561 lineage preserved — separate L5 draft PR pending maintainer creation, no API token). Exact-head CI on 75c4a4b5: backend-unit-tests + tests-and-inventory SUCCESS.

Cross-agent recon: Agent-11 L5 branch already records D-A3-02 FIX_VERIFIED @c60df885 + ISA-BT006 upgraded; Agent-6 market-intelligence consumer (98841376) defines regime_v2 feed schema consumed here; no new Agent-8 certified bundle exists (PR #68 closed @afca74a8, eligible_records=0) -> T07 historical integration remains BLOCKED_EXTERNAL — BACKTEST_BLOCKED_DATA.

Deliveries:
- T06 CA ledger integration: record_date/payment_date/subscription-window validation (record<=ex enforced, window must contain ex_date); entitlements accrue on SETTLED record-date-eligible shares only — pending_qty carried untouched through bonus/split/reverse-split/rights/merger; dividend total-return verified (cash once, raw ex-marks never adjusted, no double count); reverse-split pending basis conserved pro-rata. 21 tests total.
- T08 execution realism: portfolio_ledger accepts status=cancelled orders — recorded as cancelled events, never applied, zero cash/share/settlement movement. Effective-dated costs already enforced via execution_cost_model/historical_fee_reference (brokerage_cap bounded <=2026-11-26, unverified components -> incomplete never zero).
- T10 walk-forward: horizon_partition_params() sizes purge+embargo to FULL horizon max window (t+2:5, swing:20, positional:126, investment:504 sessions) so overlapping labels never cross boundaries; investment-horizon fold test verifies disjoint partitions + full-window gaps. 9 robustness tests.
- T11 performance qualification: evaluate_trades emits explicit conventions block — annualization requires VERIFIED periods_per_year (per-trade returns never auto-annualized), CAGR actual-days basis, risk_free=0 default never invented, undefined denominators -> None, win/missing-return/benchmark semantics documented.
- T13 regime integration: NEW market_regime_feed.py adapts Agent-6 regime_v2 rows -> SUPPORTED_REGIMES with unmapped->unknown, malformed/conflicting-row rejection, CURRENT/STALE/UNKNOWN freshness vs latest verified date; regime transitions tested; feeds dashboard by_regime. 7 tests.
- T15 signal tracking: SIGNAL_DETAIL_FIELDS + OUTCOME_FIELDS contracts + validators — all T15 required fields (identity/regime/generation/methodology/components/coverage/levels/sizing/evidence-hashes/confidence/invalidation; execution/costs/outcome) reported present/missing, never defaulted. Immutability already enforced (sha256 signal IDs, append-only outcomes, no outcome-before-signal, horizon match, research-only). 5 tests.

Honest gaps: T07 certified dataset integration BLOCKED_EXTERNAL (no new Agent-8 generation; P350 candidates not independently reconciled); T09 portfolio risk covered by existing portfolio_simulation + ledger caps (concurrent orders, partial fills, settlement-aware buying power tested); T12 ablation PARTIAL — requires Agent-2 coordination + eligible dataset, no scoring weights changed; T14 correction impact BLOCKED_EXTERNAL pending Agent-10/7 artifacts; T16 Agent-11 acceptance pending.

Tests: 273 targeted green. No merges, no production activation, $0 spend.

## P3-BT Level-4 Advanced Portfolio & Strategy Qualification (Agent 3, 2026-12-03)

Branch `agent3/quantitative-strategy-validation` @ `23c1b9bf24f0f4992106906efd474b5f379c2dd7` (continued from c60df885; PR #561 draft created by ChatGPT — not duplicated). Exact-head CI on 23c1b9bf: 4/4 check runs SUCCESS (unit-tests, backend-unit-tests x2, tests-and-inventory).

Deliveries:
- T01 D-A3-02 independent closure: test_da3_closure_level4.py — 7 tests extending the Agent-11 105,000 reproduction (already passing regression). Adds: settlement after last valuation, settlement after PARTIAL execution (participation-cap fill -> only filled qty/proceeds settle), multiple settlements landing on one session, accounting_cutoff (last verified session) separated from last_valuation, settlement_beyond_calendar rejection (never extends past verified calendar), no future-session leakage (post-calendar and non-session orders rejected), missing-calendar fail-closed (unsettled buys locked forever, sells rejected).
- T02 corporate-action execution simulation: NEW app/corporate_action_ledger.py — applies confirmed PIT-visible events (available_at <= decision_time, status=confirmed only; future/unconfirmed excluded and reported) to holdings with Decimal math. Covers bonus, split, reverse split, cash dividend (cash-only, NO multiplicative factor emitted — documented limitation), rights (exercise vs insufficient-cash unexercised), merger share exchange, fractional entitlements -> cash-in-lieu at ex-mark (missing mark fails closed), trading suspensions (window check, no position mutation). Raw executed prices never mutated; price_adjustment_factor emitted per event for separate adjusted analytical series. 14 tests; equity conservation independently verified.
- T03 advanced analytics: performance_analytics gains annualized_volatility, calmar_ratio, consecutive_streaks, turnover_metrics (missing fee evidence flagged never zeroed), exposure_adjusted_performance; drawdown_profile/calmar/vol/streaks/turnover wired into evaluate_trades. Insufficient samples and undefined denominators return None explicitly. 6 tests.
- T04 robustness qualification: backtest_robustness +6 scenarios (sustained_uptrend, sharp_correction, liquidity_contraction, false_breakout, price_gap, extended_suspension). test_strategy_robustness_level4.py runs actual replay_strategy_horizon across ALL 4 horizons x 15 scenarios: deterministic reproduction (byte-identical reruns), out-of-sample partition isolation (train partition yields zero trades on OOS signals), cost/slippage monotonicity, walk-forward purge+embargo disjointness. 6 tests.
- T05 risk-gated integration: test_risk_gated_integration_level4.py — 7 tests proving orders are only constructed when build_evidence_backed_trade_plan returns RESEARCH_PLAN_ONLY; withheld plans (net R/R < 2, invalid structure, unverified/future levels) produce ZERO ledger orders across all 4 horizons; API label allowlist enforced (422 on PRODUCTION_APPROVED/LIVE); admitted_records=0, production_recommendations=False.

Tests: 250 targeted green. Honest gaps: CA module is synthetic-fixture verification only — real historical execution remains BLOCKED_EXTERNAL pending authenticated manifests (Agents 4/8/10); Agent-11 independent FIX_VERIFIED sign-off on D-A3-02 still external; Agent-6 regime feed consumption for ISA-BT025 uses verified-timestamp market_regime_of input (schema ready, real feed pending). No merges, no production activation, $0 spend.

## P3-BT Level-3 Trade Execution Integrity & Strategy Qualification (Agent 3, 2026-12-03)

Branch `agent3/quantitative-strategy-validation` @ `c60df88558423229172f83cb852fc99b8ee04989` (continued from `3e816b58`; PR #556 engine/dashboard lineage preserved). Exact-head CI on c60df885: backend-unit-tests + tests-and-inventory SUCCESS.

Deliveries:
- T01 CRITICAL D-A3-02 settlement repair (Agent-11 repro): `portfolio_ledger` settlement driver iterated only order/mark dates, so proceeds settling on mark-free verified sessions never settled (observed settled 50,000 vs expected 105,000). Fixed: settlement advances across the UNION of valuation dates and ALL verified `session_dates` (settlement only on dates in the certified calendar set); equity observations remain valuation-only; `accounting_cutoff` (last verified session) is now reported separately from `last_valuation` (valuation cutoff). Verified: no premature settlement, no double settlement, incomplete calendars still rejected at order time, unsettled proceeds and open positions coexist correctly. Agent-11 expectedFailure reproduction converted to ordinary passing regression (73 engine tests green).
- T02 mandatory risk gate: `tests/test_trade_plan_risk_gate_level3.py` — 15 tests across all 4 horizons (T+2/swing/positional/investment). Reuses `scanner_trade_plan.build_evidence_backed_trade_plan` (verified levels only, net R/R >= 2 default after costs+slippage, NO_TRADE on withheld evidence) and `scanner_risk_engine.calculate_risk_limited_position`/`evaluate_execution_constraints`. Verified: stop<entry, target ordering, net-vs-gross R/R divergence (gross pass / net fail withheld), score=1000 cannot bypass failed gates, unverified/restricted/future/malformed levels rejected, risk/cash/allocation/ADV caps independently reconciled, 2% hard cap, gap-stress monotonicity, fail-closed missing ADV/execution constraints.
- T04 ISA-BT018: `performance_analytics.drawdown_profile` — max_drawdown_pct, max_drawdown_duration, time_underwater_pct, current/unrecovered drawdown, longest_recovery, recovery_factor; Decimal-safe, nonfinite-excluded, independently verified (4 new tests).
- T04 ISA-BT025: `SUPPORTED_REGIMES` gate in dashboard — only bull/accumulation/markup/sideways/distribution/markdown/correction pass through; missing/unsupported (e.g. "bear") -> unknown; `market_regime_of` overrides trade-supplied regime. 3 new tests.

Honest gaps: T03 corporate-action-safe execution — consumer already fail-closed on RAW_UNADJUSTED basis + ca_clearance VERIFIED; entitlement/holdings modeling requires CA evidence that does not yet exist (BLOCKED_EXTERNAL on Agents 4/8/10 manifests). T05 draft PR for this branch: GitHub API token unavailable in this environment — PR creation requires maintainer action; branch is pushed and CI-verified. Draft PR body prepared.

Tests: 190 targeted green at commit; earlier full discovery 1,549+ with only pre-existing TZ-sensitive broker test failing locally. No merges, no production activation, $0 spend.

## P3-BT Level-2 Strategy & Portfolio Validation (Agent 3, 2026-12-03)

Branch `agent3/quantitative-strategy-validation` @ `3e816b58df63c7205e96581f211c2330510a1c67` (from consolidation head 5a419d8e; PR #556 lineage preserved). Deliveries: (1) T01 BT63-72 consumer hardening — p166.v1 HMAC attestation verification vs external operator keyring (P154/P156 rules, in-repo keyring refused), forged-summary rejection, traversal/symlink escape, required decision_cutoff, generation identity, exact eligible-count reconciliation, all-dimension VERIFIED + supported price basis, duplicate/geometry/nonfinite/volume validation, payload re-hash at read, revoked/expired auth. 23 adversarial tests. (2) T02 — 15 deterministic four-horizon acceptance tests; high score cannot override structural/provenance gates; lab withholds on missing broker evidence, distribution warning, CA restriction, insufficient history. (3) T05 — end-to-end synthetic pipeline test: bundle->consumer->bars->signal->replay->orders->ledger->analytics->dashboard->API with matching result_sha256; revoked approval blocks upstream; equity independently reconciled. (4) T03/T04 — reuse Agent-11 portfolio_simulation (exposure/sector/gross/concentration/T+2 settlement/drawdown/loss-streak/liquidity floor) + backtest_robustness (stress scenarios, bootstrap CI) + horizon_performance + signal_evaluation; 37 QA tests green, 174 targeted total. Historical predictive validation remains BLOCKED_EXTERNAL — BACKTEST_BLOCKED_DATA. Exact-head CI: completed runs SUCCESS (backend-unit-tests, tests-and-inventory). $0 spend, no merges, no activation.

## P3-BT T04 Certified-History Consumer (Agent 3, 2026-12-03)

Branch `agent3/backtest-consolidation` @ `5a419d8effc381e6307279c987ccde604edccf4f` (PR #556). New `backend/app/canonical_history_consumer.py`: fail-closed gate for Agent-8 `nepse-release-manifest/1|2` staging bundles — verifies schema/staging_only/production_activation=false, recomputes dataset_sha256, verifies every payload file SHA-256, requires authenticated gate approval + eligible_records>0, then loads engine-format bars only for certification-ledger ELIGIBLE rows with tz-aware available_at <= decision_cutoff (PIT, no future info). 11 synthetic-bundle tests green; 137 targeted tests total.

Real-bundle verification: Agent-8 `staging_bundle_rel-2026-12-02n_2026-12-02s` (PR #68 head 59c0902b) inspected -> BLOCKED: eligible_records=0, gate_approval.authenticated=false (attestation_version_unsupported), canonical payload bytes not published to consumer repo (releases/generations gitignored). Agent recon: PR #66 (Agent 1 P338-P342) and PR #63 (Agent 7 T01-T05) deliver chronology OHLCV evidence CSVs; PR #67 (Agent 10 r4) rehearsal shows consumer pipeline mechanics pass on fixtures. Certified historical backtesting remains BLOCKED_EXTERNAL — BACKTEST_BLOCKED_DATA until authenticated admission exists. Exact-head CI on 5a419d8e: 4/4 check runs SUCCESS. No merges, no activation, $0 spend.

## P3-BT Consolidation & Dashboard Acceptance (Agent 3, 2026-12-03)

Branch `agent3/backtest-consolidation` @ `2e25975364ab91179ca447e74cbc9ea02054dd09` (PR #556). Deliveries: (1) T01 reconciliation — frozen `b9c93a73` engine confirmed authoritative; PR #548 stale engine/analytics duplicates rejected; Agent-11 QA modules integrated from PR #554 (5 modules + fixtures). (2) D-A3-02 — portfolio_ledger reports five distinct measures: settled_cash/available_trading_cash/unsettled_proceeds/last_valuation/final_equity; replay cutoff preserved. (3) T01 formal tests — `test_backtest_dashboard_export.py` 14 tests + 3 TestClient API tests, all expectations independently computed. (4) T02 settlement acceptance — `TestDA3SettlementReporting` 8 tests: T+2 weekend/holiday skip, simultaneous settlements, settlement after last valuation (unsettled proceeds at end), incomplete-calendar rejection, unsettled-cannot-fund-buy, open-position coexistence, CASE A fee reconciliation. (5) T03 — `POST /v1/research/backtest-dashboard` read-only endpoint; result_label restricted to research labels; production_recommendations always False; admitted_records=0. Reproduced defect fixed: performance_analytics max_drawdown_pct crashed (None*100) on <2-point equity curves. Agent-9 branch recon: their engine already carries D-A3-02 fields + session_evidence param; ownership boundary = Agent 9 consumes the API contract, Agent 3 owns engine+adapter. test_broker_batch_manifest failure root-caused: equivalent instant rendered with local TZ offset (+04/+05:45 vs +00); passes under TZ=UTC (CI green); ownership = broker daily-history (Agent 5), NOT backtesting — handed off, no test weakened. Exact-head CI on 2e259753: 5/5 check runs SUCCESS. Tests: 72 engine + 17 dashboard/QA-targeted = 123 green; full discovery 1,549+ with only the pre-existing TZ-sensitive broker test failing locally. T03 historical remains BLOCKED_EXTERNAL — BACKTEST_BLOCKED_DATA pending Agent 8 authenticated canonical manifests. No merges, no production activation, $0 spend.

## P3-BT Research Backtesting Recon (Agent 3, 2026-12-02)

Branch `agent3/historical-research-backtesting` created @ frozen `b9c93a73`. Recon: `backend/data/nepse-api.duckdb` daily_ohlcv = 1 row (2025-01-01, 1 symbol) — NO usable 2015+ OHLCV history in this repo. p01-recovery docs hold only scattered per-date CSVs, not a usable panel. Status: T01 PARTIAL (inventory done, usable coverage ~zero); T02-T05 BLOCKED_EXTERNAL pending Agent 8 certified/research-grade historical manifests. No fabricated results; engine freeze at b9c93a73 preserved.

## P3-BT — Implementation Freeze & Acceptance Handoff (Agent 3, 2026-12-02)

FROZEN at `b9c93a73bdfedf47cc2743327fe01d1f0be1aecd` (PR #545, branch `agent3/quantitative-backtesting-engine`). All 4 CI runs green on exact head. No further code changes except independent-reproduction defect repairs (BT53-62).

### Reproduce
```
cd backend && PYTHONPATH="../../nepse-smc-data" python3 -m unittest tests.test_agent3_backtesting_engine   # 64 tests
git checkout b9c93a73bdfedf47cc2743327fe01d1f0be1aecd
```

### Pinned git blob SHA-1s (acceptance must verify these)
- app/backtesting_engine.py `6434248d0f0cb62b4873baa86c9a566bf567ab03`
- app/performance_analytics.py `89773930b30e6d4f694778f5a4fabb3573a16ec1`
- app/execution_cost_model.py `a509278279c0bb817803e58065c30f5b4d099335`
- app/historical_segment_eligibility.py `deddb9e6115697a61df35b78ba8c7f527669167a`
- app/canonical_data_admission.py `424a7f1418e6999858f996626ab3d5d949400b4e`
- app/signal_store.py `cc8e3ab2b2340e899fdf6e0cbb1db4ac368b7edf`
- app/signal_tracking.py `6c07a8fca03eb28ca6910394c6bdd000ddcae013`
- app/scanner_backtest.py `93c1fb8396655883f0673e0217276cbe3249a41d`
- app/scanner_strategy_lab.py `8a1c2fd87fbbf77151d271f3d3ba59f1c4016a6c`
- app/historical_fee_reference.py `2a5cdd9631eb99570c223c1d97a616f8286582d8`
- tests/test_agent3_backtesting_engine.py `cc3c7f1321154d290840d2a5a2c1beed2551406a`

### Mandatory fixtures (all synthetic-labelled in test file)
- CASE A fees: 100k -> buy100@500 fee100 -> sell100@550 fee110 -> settled 104,790
- CASE G/R4 ref: 100k -> buy100@500 + buy20@500 -> sell30@550 -> settled 56,500, qty 90, equity 106,000 @550
- Analytics refs: {+10%,-5%,missing} -> n=2, win 50%, exp 2.5%, PF 2; equity 100/120/90/110k -> MDD 25%; cost 10%-2%=8%
- CASE D: settle/unsettled split tamper must fail reconciliation

### External blocker
Real NEPSE backtesting BLOCKED_EXTERNAL pending Agent 8 authenticated canonical manifests (rights/finality/availability). Agent 3 standing by for BT53-62 reproductions only.

## P3-BT Round 5 — Final Execution Integrity Handoff (Agent 3, 2026-12-02)

Branch @ `b9c93a73bdfedf47cc2743327fe01d1f0be1aecd`, PR #545. CI 46905140540/46905140333/46905125099/46905125042 all SUCCESS on exact head.

- BT41-47: real per-order fees transfer via sim['fee'] (CASE A reproduced: 49900 settled -> 54890 unsettled -> 104790 final, profit 4790); zero fee only via explicit synthetic_zero_fee; settlement advances only through verified session dates; sector exposure fails closed on missing marks; orders_from_simulations rejects fee_missing.
- CASE D: independent_reconciliation now verifies settled/unsettled/holdings as separate accounts — premature-settlement tamper detected even when combined equity unchanged.
- BT48-51: horizon min/max session windows (T+2 3-5: early<3, within 3-5, late>5); certified_calendar_required rejects fallback; conflicting duplicate benchmark dates rejected; equity_completeness status (complete/incomplete/absent).
- BT52: run_integrated_pipeline chains all 15 stages end-to-end on synthetic fixtures, result hash-bound.
- Tests: 64 engine tests (was 58), 88 with adjacent suites — all pass.
- Status: SYNTHETIC_TEST_PASS / READY_FOR_INDEPENDENT_REVIEW. Real NEPSE performance BLOCKED_EXTERNAL. Frozen for Agent 11 / ChatGPT Work acceptance.

## P3-BT Round 4 — Final Execution & Accounting Acceptance (Agent 3, 2026-12-02)

Branch `agent3/quantitative-backtesting-engine` @ `cc69617d898478fea30bfe6f187e67dfd7433ca1`, PR #545 updated. CI runs 46887303119/46887303234/46887292609/46887292610 all SUCCESS on exact head.

- BT27-34: sector/position exposure now uses remaining qty x current PIT marks (CASE B verified: 50x800=40000, not stale 10000); missing sector mappings rejected; strict fee validation (missing/malformed/NaN/inf/negative rejected, explicit "0" only); orders_from_simulations bridge rejects non-filled sims; independent_reconciliation rebuilds holdings+cash from immutable events — tampered balance yields nonzero residual; mark validity enforced (missing/negative/unverified-date marks -> unmarked_positions, mark_evidence_certified=False); unverified settlement calendar -> delivery locks never release.
- BT35-39: Sharpe/Sortino/CAGR now require known observation frequency (irregular trade returns -> unavailable, never annualized as daily); capital exhaustion (equity<=0) reported explicitly; benchmark aligned by verified trading dates not position; cost sensitivity derives from gross_return_pct only; censored/invalid outcomes separated; exit-before-entry rejected.
- CASE A-H + Round-3 reference all reproduced: 100k -> settled 56500 -> equity 106000 @550.
- Tests: 58 engine tests (was 44), 82 with adjacent suites — all pass.
- Status: SYNTHETIC_TEST_PASS / READY_FOR_INDEPENDENT_REVIEW. Real NEPSE backtests remain BLOCKED_EXTERNAL. Agent 11 QA handoff: pinned SHA cc69617d, commands `cd backend && PYTHONPATH=../../nepse-smc-data python3 -m unittest tests.test_agent3_backtesting_engine`.

## P3-BT Round 3 — Accounting & Mathematical Acceptance (Agent 3, 2026-12-02)

Branch `agent3/quantitative-backtesting-engine` @ `74cc692c9f7b8887ee6640a7479e5639d89d8595`, PR #545 updated. CI runs 46873484754/46873484746/46873474992/46873474763 all SUCCESS on exact head.

- BT05/BT15-23: portfolio_ledger rewritten — chronological driver (settle -> apply orders -> daily MTM); order_id dedup; oversell & unsettled-share rejection; settled/unsettled/positions buckets; verified session-calendar settlement only (missing calendar, non-session trade date, or horizon past calendar end all fail closed); pending-buy delivery locks; sector/position caps; per-day reconciliation residual = 0. Mandatory reference reproduced exactly: 100k -> settled 56,500 -> MTM equity 106,000 @550.
- BT11/BT24-26: Sharpe denominator is now rf-independent sample std (verified: changing rf shifts only excess numerator); cost_sensitivity unit bug fixed (percent->fraction, missing returns excluded not zeroed); HOLD signals separated from time-exit trades; classify_signal_outcome uses verified session calendar with explicit basis flag.
- Tests: 44 engine tests (was 31) incl. mandatory numerical references — all pass locally; 68 with adjacent suites.
- Status: SYNTHETIC_TEST_PASS / READY_FOR_INDEPENDENT_REVIEW. Real NEPSE backtests remain BLOCKED_EXTERNAL (no certified canonical manifests).

## P3-BT Round 2 — Backtesting Engine Finalization (Agent 3, 2026-12-02)

Same branch `agent3/quantitative-backtesting-engine` @ `7b91becbd7558ac95d543e7bd1b93d5f0399a3ba`, PR #545 updated, CI runs 46848939159/46848938753/46848928469/46848928392 all SUCCESS on exact head.

- BT01-03: authenticate_timestamp (missing/malformed/naive/future rejected); check_lookahead requires all mandatory evidence ≤ decision; evaluate_instrument_eligibility delegates to real historical_segment_eligibility (identity-only rejected; approved_backtest_eligible always False).
- BT04-07: simulate_order BUY/SELL/HOLD, risk-based sizing, participation-cap partial fills, circuit bands, settlement lock, stop-gap fills at min(stop,open), authenticated cost schedules (forged→rejected); evaluate_exit_path; portfolio_ledger MTM + settlement-restricted proceeds + reconciliation residual.
- BT08-09: walk_forward_partitions with purge+embargo session gaps.
- BT09-13 analytics v2: valid-sample denominators, Wilson CI, actual-elapsed CAGR, MTM drawdown, separate BUY/SELL accuracy, HOLD perf, benchmark alpha/beta, cost sensitivity, JSON-safe output.
- BT14: integrated pipeline run on synthetic fixtures; result hash-bound methodology versioning.
- Tests: 31 engine tests (was 20) + related suites — 52 pass locally. All synthetic-labelled.
- Status: SYNTHETIC_TEST_PASS / READY_FOR_INDEPENDENT_REVIEW. Real NEPSE backtests remain BLOCKED_EXTERNAL (no certified canonical manifests; approved_backtest_eligible=False upstream).

## P3-BT — Quantitative Backtesting Engine (Agent 3, new workstream, 2026-12-02)

Repo `nepse-elite-ai-scanner-pro`, branch `agent3/quantitative-backtesting-engine` @ `3cd7bcb927f07136ec887243db9efb7e4c666730`, draft PR #545 (base `six-strategy-backtest-comparison`), CI runs 46845647488/46845647439/46845574916 all SUCCESS on exact head.

- T01: inventoried existing infra — reused scanner_backtest (PIT replay, 4 horizons, settlement lock), scanner_strategy_lab (6 strategies/components), canonical_data_admission (manifest hash/rights/finality/availability), historical_fee_reference (dated brokerage+CGT), signal_store/tracking. Execution/portfolio modules exist only in open PRs #129/#140 — engine provides equivalent evidence-gated model, no duplication.
- T02: load_certified_ohlcv delegates to canonical_data_admission — unauthenticated datasets rejected.
- T03: check_lookahead (bar/CA/fundamentals/sector availability vs decision time) + survivorship_filter (delisted retained when certified; IDENTITY_ONLY_UNVERIFIED fallback).
- T04: execution_cost_model — dated SEBON brokerage caps + CGT ref; regulatory/slippage/participation/circuit require verified overrides else incomplete→None (never zero-cost silently); T+2 settlement.
- T05: run_strategy_horizons wraps replay for t_plus_2/swing/positional/investment; zero-cost runs labelled zero_cost_research_only.
- T06: portfolio_risk_simulate — sizing, sector cap, max concurrent (real overlap via exit dates), stop-loss, cash buffer, blocked-signal reasons.
- T07: performance_analytics — full metric set incl Sharpe/Sortino/CAGR/hit rates/accuracy; insufficient_sample explicit (<30).
- T08: walk_forward_partitions chronological train/val/OOS, strict ordering.
- T09: evaluate_components via strategy lab; production weights untouched.
- T10: classify_signal_outcome early/late/immediate for immutable ledger.
- T11: 20 synthetic adversarial tests (leakage, dup signals, missing bars, caps, insufficient samples) — all labelled synthetic.
- STATUS: BACKTEST_BLOCKED_DATA for real NEPSE runs — no certified canonical manifests yet (rights/finality/availability unverified). Engine executable; no performance claims. admitted_records=0.

## P171 — Historical Identity Integration & Final Certification (Agent 3, 2026-12-02)

Branch `agent3/p171-identity-integration` @ `140eea51a8d01b1a696dca672f07dcbfef29792c`, draft PR #53 (base P170), CI pending at register time.

- T02 row-level scan of ALL 577,042 Agent-7 PR#50 records: G5 180,066 -> 153,611 identity-resolved / 26,455 still uncovered (exact accounting); VERIFIED_ELIGIBLE=0.
- Outcomes: EFFECTIVE_DATE_UNKNOWN 402,069; DELISTED_CANDIDATE 62,517; NON_EQUITY 78,323 rows separated; SUSPENDED 3,117; PRE_LISTING 4,561.
- T04: 65-symbol unresolved register — 21 predecessor (Agent-4), 42 unknown, 2 malformed.
- T06: 4 JPGs OCR'd (new cdsc_image_ocr.swift); 2 "malformed PDFs" = ASCII "Unable to load file" server errors — source exhausted.
- T07: 148 packages frozen w/ hashes + commit pins. T08: consumer tests 5/5 (invalid dates, NIMB reuse, non-equity, identity-only).
- Resolver hardened: real calendar-date validation. Tests: 705 discovery (1 p170 test updated for new error label). admitted_records=0.
- STATUS: BLOCKED_PENDING_DEPENDENCIES — remaining work needs Agent-4 corporate-action evidence + independent review; Agent 3 available for reassignment.

## P170 — Historical Identity Certification (Agent 3, 2026-12-02)

Branch `agent3/p170-identity-certification` @ `ca3ea601cb18c28f8a53e3558ce43fce2ab5e45e`, draft PR #52 (base P169), CI pending at register time.

- T01: 8-state certified resolver (IDENTITY_RESOLVED never authorizes price obs; VERIFIED requires verified effective dates — 0 in sample, honest).
- T02: Vision OCR @300dpi on 22/24 unreadable notice PDFs (2 malformed, 4 JPG out of scope); 0 confirmed lifecycle events, 10 unverified keyword hits; WOM-merger hint routed to Agent-4.
- T03: 21 predecessor dependencies spec'd for Agent-4 (security_id, ISIN, validity interval, linking corporate action).
- T04: final classification — unclassified 25→0 via NEPSE securityName (2 misspellings flagged); promoter 290, equity 490, debenture 90, fund 74, pref 8.
- T05: Agent-7 G5 reassessment — 736/801 reconstructed symbols now identity-covered (was 281-symbol master); 65 uncovered (predecessor/malformed, Agent-4).
- T06: 148 unique review packages (30 P165 + 118 deduped), all PENDING_INDEPENDENT_REVIEW.
- T07: Agent-8 canonical_release.verify_identity_approvals run on real engine — unsigned/forged/altered all BLOCKED_APPROVAL.
- Tests: 695 discovery OK (11 new). admitted_records=0; no self-approval/merges.

## Agent 3 — P169 lifecycle recovery & admission integration (2026-12-02)

- **Scope:** all 10 tasks on `agent3/p169-lifecycle-recovery` @ `5dd83d47f2a9e8eb03de9aedc8e17a8694950c9a`, draft PR [#51](https://github.com/jaljala044/Nepse-master-data/pull/51) (base `agent3/p168-identity-classification`, unmerged). CI run 46803351801 success on exact head.
- **T01:** missing-identity register recomputed from 6 P315 shards pinned by git blob SHA — 486 syms/11,911 pairs; **24 missing identities** (P168's "18" corrected; malformed `NIFRAUR85/` flagged).
- **T02:** all 24 absent from every acquired source; 21 floorsheet-traded predecessor candidates → Agent-4; 0 fabricated.
- **T03:** 30 notice PDFs per-page — 2 clean/10 garbled/12 scanned/2 unparseable/4 image; **0 confirmed lifecycle events**.
- **T04:** 146/171 unclassified resolved via NEPSE official securityName (promoter 265, preference 8); 25 remain.
- **T05:** 0 verified delisting/suspension dates — no dated evidence.
- **T06:** executable date-specific resolver — NIMB P137 boundary, pre-listing, ambiguity, sid-mismatch fail-closed.
- **T07:** 118 requests P165-schema — 118/118 integrity-valid, unsigned packages only.
- **T08:** Agent-8 producer bindings + 118/118 unsigned-approval rejections vs P166 HMAC contract.
- **T09/T10:** per-consumer universe export; 684 discovery tests OK (10 new). **Boundaries:** `admitted_records=0`; no self-approval/merges/activation.

## Agent 3 — P168 historical security identity & instrument classification (2026-12-02)

- **Scope:** all 12 tasks on `agent3/p168-identity-classification` @ `6ea551a289460552162a918f2b740c260204378b`, draft PR [#49](https://github.com/jaljala044/Nepse-master-data/pull/49) (base `agent3/p167-security-master-acquisition`, unmerged). CI run 46799793395 success on exact head.
- **Integrity:** all 66 captures re-verified vs manifests before extraction — 0 missing/mismatch/unmanifested; 3 secondary probes now declared in `fetch_manifest_secondary.json`.
- **T01 instruments:** 952 symbols classified from authoritative metadata only — 490 ordinary equity, 124 promoter, 3 preference, 90 debenture, 74 mutual fund, 171 unclassified/conflicting. No suffix-only classification.
- **T02 identity:** 941 stable `security_id` identities; competing identities preserved not merged; NIMB P137 boundary carried; HBL successor remains Agent-4's. "S01/S02" had no literal referent — handled as generic competing-identity cases.
- **T04/T05 lifecycle:** new NEPSE notice index (219) + 30 lifecycle PDFs hash-preserved; candidates: 281 eligible, 265 active-unconfirmed, 27 suspended, 365 delisted, 3 inactive, 11 unknown — never inferred from current status.
- **T06 Agent-1:** 11,716/11,911 unresolved P315 pairs covered; 195 pairs / 18 predecessor-renamed symbols (NIB et al.) lack identity records → Agent-4 corporate-action evidence needed.
- **T03 ISIN:** 420 gaps — permitted sources exhausted (CDSC export 404); 0 fabricated.
- **T09:** 118 admission requests `PENDING_INDEPENDENT_REVIEW`; Agent-6 handoff 941 identity refs.
- **Tests:** 674 discovery OK (9 new). **Boundaries:** `admitted_records=0`; no admission, promotion, signatures, merges.

## Agent 3 — P167 security-master coverage acquisition (2026-12-02)

- **Scope:** T06–T10 acquisition delivered on `agent3/p167-security-master-acquisition` @ `89b225577a74297f8308fb2fc8eecae00624ee28`, draft PR [#47](https://github.com/jaljala044/Nepse-master-data/pull/47) (base `agent3/p166-admission-integration`, unmerged). T01–T05 security fixes delivered earlier on PR #44 @ `3f0a0f58` (CI run 46748858335 success).
- **Acquisition:** 63 hash-preserved captures (raw bytes + URL + timestamp + SHA-256 in `evidence/p167_security_master_acquisition/raw/fetch_manifest.json`) from NEPSE security list/details/classification/company-list and CDSC ISIN/scrip + registered-company registries. Secondary providers (Merolagani, ShareHub, Chukul, NepseAlpha, ShareSansar) probed once each — no usable public identity endpoints, no auth bypass.
- **Coverage:** 952 unique symbols (A=546, D=365, S=27, I=3, unknown=11); **671 new vs the 281-record master**, 251 with ISINs; **0 ISIN/field conflicts vs master**. Recovers the delisted/suspended universe the master lacked (survivorship-bias gap).
- **Handoffs:** Agent-1 → 509 active equities with ISIN; Agent-6 → 509 identity refs; Agent-8 → 251 release candidates `PENDING_INDEPENDENT_REVIEW` with restrictions. Historical symbol continuity deferred to Agent-4 corporate-action evidence.
- **Limits:** no effective dates for acquired identities; symbol≠continuous identity; CDSC registry is a current snapshot.
- **Tests/CI:** 665 discovery tests OK (5 new); hosted CI run 46796283811 success on exact head.
- **Boundaries:** `admitted_records=0`; no canonical admission, lifecycle promotion, signatures, merges, or production activation.

## December 1, 2026 P166 admission integration & release readiness checkpoint

`agent3/p166-admission-integration` head `020bf3e23b445f1e0359cc49763d175140ea7a2a` (draft PR jaljala044/Nepse-master-data#44, stacked on P165 `25b0f6bc`; CI run 46743584362 **success** on exact head):

- **T01/T02 reconcile:** existing P156-P159 authenticated gate reused (no rebuild). 33 staged rows -> 29 REQUESTED; **4 EXCLUDED_NO_REQUEST** (BPCL/CBBL/MNBBL/SADBL listing candidates — classification metadata only); **1 REQUEST_WITHOUT_STAGED_ROW** (HBL successor_share_listing -> Agent-4 CA domain).
- **T03 eligibility:** REVIEW_READY 1 (ALICL listing_on_nepse, page+excerpt, verified conversion); EVIDENCE_INCOMPLETE 27 (ISINs — valid values, no effective dates); DEPENDENCY_BLOCKED 2 (ALICL share_trading_commencement conflict preserved; HBL successor); APPROVED 0; ADMITTED 0.
- **T04 approvals:** `identity_record_approval` contract binds request/evidence/record_key/proposed/original/methodology hashes + effective_dates + restrictions + source_hashes; `verify_identity_approval` rejects missing/stale/altered/incomplete/self approvals; PENDING_REVIEW templates can never verify.
- **T05 Agent-1:** all **1,352** p314 acceptance requests' `release_gate_binding.record_sha256` recompute correctly via `release_gate.record_sha256` — **0 mismatches**; `p150.approval.v1` + P159 `apply-records` path confirmed compatible; his values unmodified.
- **T06-T08:** 27 ISINs restricted (`no_retrospective_identity_assignment`, reference-only); ALICL listing-vs-commencement conflict preserved; `p166.manifest.v1` binds 6 source artifact SHA-256s, released=0, no signatures.
- **T09 handoffs:** `p166_agent_handoffs` — Agent-2 34 admission/feature states; Agent-6 27 ISIN refs (current-reference-only); scoping restricts only affected securities.
- **T10 register fix:** `tools/progress_register_update.py` — flock + tmp/fsync/os.replace atomic prepend, `--expect-sha256` concurrency pin, refuses empty/non-additive writes and any `## ` header loss; idempotent; **this entry was written through the tool**.
- **Tests:** 23 new (approvals, eligibility, reconcile, handoffs, manifest, register guard incl. 8-thread concurrency); full discovery **649 OK**; `py_compile` clean. `admitted_records=0`; unmerged.

## December 1, 2026 P165 identity recovery & admission readiness checkpoint

`agent3/p165-identity-recovery` head `25b0f6bc28b34fb2665f7bcde2cd1887c8f82be4` (draft PR jaljala044/Nepse-master-data#43, stacked on P164 `dec0762b`; CI run 46740268905 **success** on exact head):

- **T01/T02 recovered facts:** ALICL listing_on_nepse 2067/01/03 BS -> 2010-04-16 AD (**verified** vs NEPSE classification listingDate+tradingStartDate); ALICL share_trading_commencement 2067/01/29 -> 2010-05-12 (**unverified** — NEPSE shows 2010-04-16, discrepancy preserved); HBL successor_share_listing (erstwhile Civil Bank) 2079/11/25 -> 2023-03-09 (no independent corroboration; kept distinct from HBL listingDate 1988-07-04). BS->AD via `nepali-datetime==1.0.8.5` calendar tables + epoch anchor validation; no estimates; new CI dep added.
- **T03 unresolved listings:** BPCL/CBBL listing 2004-12-28, trading 2007-07-26; MNBBL 2015-09-22; SADBL 2017-07-26 — from pinned NEPSE classification capture, staged `candidate_requires_dedicated_circular`. Dedicated circulars still blocked (NEPSE OAuth / CDSC shallow).
- **T04 ISIN:** all 27 symbols' ISINs pass ISO 6166 format + Luhn check digit; master == classification byte-identical; **zero ISIN effective dates in any source** (`not_present_in_sources`); historical continuity unproven.
- **T05 OCR:** Vision OCR 200/300dpi on OHL x2 + EDBL originals — still garbled, `recovered_facts=0`.
- **T06/T07/T08:** 33 staged schema rows (existing master schema, canonical CSV untouched); **30 hash-bound admission requests** all PENDING_INDEPENDENT_REVIEW (`verify_request_integrity` fails closed on missing provenance/hash mismatch/bad check digit); readiness scopes unresolved identities to affected securities only; Agent-2 consumption note issued.
- **Tests:** 13 P165 regressions; full discovery **626 OK**; `py_compile` clean. `admitted_records=0`; unmerged.

## December 1, 2026 P164 listing & ISIN document review checkpoint

`p164/listing-isin-document-review` head `dec0762b8690bb4db75fa33a2e6e172fbd2b08b3` (draft PR jaljala044/Nepse-master-data#38, stacked on P162 `dd453164`; CI run 46733007124 **success**):

- **`tools/p164_listing_isin_review.py`** — deterministic read-only review of all 128 P162 `listing_commencement` (25) + `isin_identity` (103) targets; SHA-256+byte-size integrity gate and garbled-text gate before trusting extraction; page-level verbatim evidence; BS/AD dates verbatim, publication vs effective dates separate.
- **Results:** 7 DIRECT_PRIMARY_EVIDENCE (ALICL ×6: "listed on NEPSE 2067/01/03, trading started 2067/01/29" BS; HBL: Civil-Bank successor shares "listed on 2079/11/25" BS), 16 PARTIAL (MNBBL/CBBL listed-status boilerplate), 1 AMBIGUOUS (SADBL bonus listing "under process"), 101 NO_RELEVANT, 3 UNREADABLE (OHL×2, EDBL garbled font encoding). **Zero ISIN direct evidence** in the corpus — P162 isin labels were keyword noise.
- **Conflicts:** 0 (six ALICL filings agree on both dates). **Unresolved:** 31 facts / 29 symbols — listing dates for BPCL/CBBL/MNBBL/SADBL; ISIN values for 27 symbols.
- **Artifacts:** `evidence/p164_listing_isin_review{,_2026-12-01}.json`, `p164_listing_isin_evidence_index{,_2026-12-01}.csv`, `docs/P164_LISTING_ISIN_DOCUMENT_REVIEW.md`. Tests 12/12; discovery 613 OK. `admitted_records=0`; no lifecycle/identity changes; unmerged.

## December 1, 2026 P162 finalization vs closed P158 checkpoint

`agent3/p162-intake-readiness` head `dd453164e68547cee33cd63130bdb1ba7ffd265d` (PR jaljala044/Nepse-master-data#10, open/unmerged; CI run 46721955061 **success** on exact head):

- **Integrity fixes:** `access_manifest` now sets `blocked_raw_artifact_access=true` on missing payloads, SHA-256 mismatches **and** recorded byte-size mismatches; `build_queue` always requires presence + reproduced SHA-256 + matching byte size for `accessible=true` (corrupted payloads never PDF-verified, `pdf_basis="not_run"`); `all` verifies hashes by default and accepts `--no-pdf`/`--no-hash-verify`; access manifest reused to avoid double hashing.
- **Final reconciliation vs P158 commit `04bed77`:** 2,842/2,842 refs — downloaded 2,668 / duplicate 67 / skipped 45 / quarantined 61 / unavailable 1 (EDBL AGM 2021-09-08); 0 pending, 0 missing fragments/mismatches/payloads; 2,780 valid captures, 2,711 unique payloads.
- **Payload access:** all 2,711 payloads present on acquisition host, SHA-256 + byte-size verified, `blocked_raw_artifact_access=false`; no redownloads/overwrites.
- **Final queue:** 2,780 docs — `financial_report` 1,555 / `agm_dividend` 872 / `bonus_rights` 133 / `merger_acquisition` 92 / `isin_identity` 103 / `listing_commencement` 25; basis `pdf_verified` 667 / `metadata_only` 2,113. 62 refs never queued (61 quarantined + 1 unavailable).
- **Artifacts:** `-final` stamped JSONs added; canonical manifests + doc updated; earlier `2026-12-01` snapshots preserved. Tests 17/17 P162, full discovery 600 OK, `py_compile` clean. `admitted_records=0`; PR #10 unmerged.

## December 1, 2026 local archive recovery scan checkpoint (P267)

Master-data `p267/local-archive-recovery-scan` head `8c0f1a5` (draft PR jaljala044/Nepse-master-data#18; stacked on P266 `dd0dadf` / PR #9):

- **Targeted scan, 13 gap dates only** (7 FS_DATE_MISSING + 6 SESSION_NO_BARS): `tools/p267_local_archive_recovery_scan.py` searched `data/staging/` + repo mirrors — 45,046 files, filename tokens (ISO/underscore/compact) + content scan across four date spellings, `.gz` decompressed on the fly.
- **Per-candidate validation:** represented date, source lineage, symbol coverage, row counts, duplicate contract IDs, OHLC geometry, floorsheet quantity×rate≈amount arithmetic, streaming SHA-256; canonical `trading_calendar.csv` cross-check; floorsheet↔OHLCV symbol-overlap check (all staged OHLCV = one NEPSE-history-API lineage per AGENTS.md; floorsheet files are the independent check).
- **Result — 6 SESSION_NO_BARS dates RECOVERED** at archive tier (2015-02-18/02-26/05-25/07-26/12-06/12-27): bars present across staging archives, 96–100% symbol overlap vs same-date floorsheet files, all `verified_open` sessions.
- **Result — 7 FS_DATE_MISSING dates NOT_FOUND:** per-date floorsheet files exist only as header-only placeholders (0 transaction rows, sha `b2e6aa3a…` already VALIDATED in `floorsheet_file_validation.csv`); sessions `verified_open` via Chukul OHLCV corroboration. Floorsheet transaction rows for these dates exist in NO inspected local archive — needs external evidence.
- **Artifacts:** `P267_LOCAL_ARCHIVE_RECOVERY_REPORT.md`, `evidence/p267_local_archive_candidates_2026-12-01.{csv,json}` (5,762 candidate rows, all hashed), `docs/P267_LOCAL_ARCHIVE_RECOVERY.md`; `decide` subcommand recomputes decisions without rescan.
- **Tests:** 17 scan regressions; full discovery **606 tests OK**. `admitted_records=0`; no raw evidence modified; no promotion; draft for independent review.
- **Next unclaimed:** admission review of the 6 recovered OHLCV dates; external floorsheet evidence for the 7 NOT_FOUND dates; remaining P266 categories (1,352 OHLCV conflicts, 411 floorsheet presence gaps, 378 contract exceptions, 25 lifecycle).

## December 1, 2026 gap-inventory checkpoint (owner directive P256; repo P266)

Master-data `p256/gap-inventory-2015-2016` head `dd0dadf` (draft PR jaljala044/Nepse-master-data#9; base `4f95e4c`):

- **Exact record-level 2015-2016 inventory:** `tools/p266_gap_inventory_2015_2016.py` aggregates committed exception evidence into 2,187 unique gap rows — no recollection, no estimates, `admitted_records=0`.
- **Categories:** OHLCV_RECONCILIATION_CONFLICT 1,352; FLOORSHEET_PRESENCE_GAP 411; CONTRACT_ROW_EXCEPTION 378 (30 dates); LIFECYCLE_REVIEW 25; FS_DATE_MISSING 7; SESSION_NO_BARS 6; SESSION_CALENDAR_CONFLICT 2; CALENDAR_PHANTOM_DATE 3; SPECIAL_CASE_REFERENCE 3 (SKDBL 2016-04-05, Sept-3 label conflict, Sept-4 110-contract shortfall).
- **Dedup:** p198 session exceptions merged with p157 missing-bars coverage — no double counting.
- **Fields:** full directive schema per row (gap_id, date, symbol, identity, dataset, expected/actual, source file, validation status, reason, required evidence, recovery method, owner, status, evidence refs).
- **Tests:** 11 inventory regressions incl. independent recounts; full discovery 589 tests OK.
- Repo numbering: directive "P256" delivered as P266 (P256-P265 already committed by parallel sessions).
## December 1, 2026 P158 intake readiness & review queue checkpoint (master-admission assignment P162)

Separate unmerged branch `agent3/p162-intake-readiness` @ `5e7315b97cffc8c6863574f52be7e07f7e3de8ed` (base: research HEAD at the time):

- **`tools/p162_document_review_queue.py`** — three read-only passes: `reconcile` (2,842 inventory refs vs ledger vs fragments vs payloads), `access` (per-payload existence + full SHA-256 re-hash manifest), `queue` (deterministic review queue).
- **Snapshot results** (Agent-4 retry pass LIVE during work — ledger `generated_at=2026-12-01T11:51:57Z`, must re-run after acquisition completes): 1,859/2,842 refs recorded (1,722 downloaded / 48 dup / 45 skipped / 44 quarantined), 983 pending; **0 missing fragments, 0 fragment↔ledger mismatches, 0 missing payloads**; 1,765 unique payloads **all present + hash-verified** → `blocked_raw_artifact_access=false`.
- **Queue:** 1,815 accessible documents, deterministic priority order; `financial_report` 1,054 / `agm_dividend` 552 / `bonus_rights` 93 / `merger_acquisition` 50 / `isin_identity` 42 / `listing_commencement` 24; basis split `pdf_verified` 383 / `metadata_only` 1,432. PDF verification = pypdf first-3-pages keyword classification with page number + ≤200-char excerpt; metadata-only classification never labeled PDF-verified.
- **Fixed during dev:** `skipped_existing` ledger entries carry null `raw_path`/`byte_size` — payload path now resolved deterministically (`payloads/content-<sha[:24]>.bin`) and null ledger fields treated as unasserted, eliminating 45 false mismatch/missing reports.
- **Artifacts:** `evidence/p162_reconciliation_2026-12-01.json`, `p162_payload_accessibility_2026-12-01.json` + canonical `p162_payload_accessibility_manifest.json`, `p162_document_review_queue_2026-12-01.json` + canonical `p162_document_review_queue.json`; doc `docs/P162_P158_INTAKE_READINESS.md`.
- **Tests:** `tests/test_p162_document_review_queue.py` 11/11 (tests/ added as package — verified discoverable by CI pattern); full discovery **606 tests OK**; `py_compile` clean.
- **Boundaries:** no lifecycle inference, no admission decisions, `admitted_records=0`, P154–P161 untouched, Agent-4 pipeline unmodified, branch unmerged. Top-of-queue: 24 PDF-verified `listing_commencement` candidates awaiting human review — triage aid only, not evidence of listing dates.

## December 1, 2026 P158 acquisition evidence completion checkpoint

Master-data `1d902d531085c4a69f40f20b86ec527a5f07fdb9` on `research/v301-master-admission`:

- **Completed the unfinished P158 tail:** the bounded-parallel download had already resolved all 2,395 document references (940 downloaded / 27 duplicate_content / 45 skipped_existing / 31 quarantined / 1,352 unavailable; ~1.17 GB payloads) but fragments, ledger and intake manifest were uncommitted and `assemble` had never been run.
- **Assembled** `evidence/p158_intake_manifest.json` — p147.v1 manifest, 1,012 captures, via `tools/p150_public_source_capture.py assemble` (quarantined items excluded by validation_problems gate).
- **Integrity verified before commit:** all 1,012 fragments have `validation_problems=[]`, every `raw_path` payload present under `acquisition/payloads/`, 15-fragment random sample re-hashed byte-identical to fragment `sha256`.
- **Committed** 1,014 files: 1,012 `fragments/*.fetch.json` (4 MB, full provenance), `evidence/p158_acquisition_ledger.json`, `evidence/p158_intake_manifest.json`. Payloads remain gitignored per repo convention (regenerable; hashes preserved in ledger).
- **Tests:** `test_p158_official_document_acquisition.py` now 20/20 — `TestLedgerArtifact` (previously skipped locally) runs against the committed ledger; CI run 46640291788 **success** on exact head.
- **Handoff status:** manifest is the P147 intake handoff. Bulk `p147 import --apply` deliberately NOT run — it would duplicate ~1.1 GB of payloads into git-tracked `evidence/captures/<date>/<batch>/`; that is an owner decision (payload git policy for bulk filings). Fragments remain `DECLARED_UNATTESTED` pending operator P154 signing.
- `admitted_records=0`; no lifecycle inference, identity resolution or admissions. Agent-4 P221/P234 in-flight files untouched.

## December 1, 2026 audit/replay integrity hardening checkpoint (master-admission assignment P161)

Master-data `f99ebbe39106c9be47a7ec23dc94878e94651b23` + CI fix `b7d557840afc75297f2b2baec212cb2c8e20fe3f` on `research/v301-master-admission`:

- **CI repair (unblocked P161 acceptance):** runs on c84874c/92bd6bd/f99ebbe/af6ea41 all failed at the unittest step — root cause reproduced under Python 3.12: `tools/p158_official_document_acquisition.py _pdf_check` imports `pypdf` optionally and CI lacked it, so `test_p158` PDF-validation tests got `pdf_parse_error:ModuleNotFoundError`. Fixed by adding `pip install pypdf==7.1.0` (>7 days old) to `master-admission.yml`; no Agent-4 code modified. Verified: P158 suite 18/18 under py3.12+pypdf; CI run 46637449850 **success** on b7d5578.

- **P161.1 orphan fail-closed:** orphaned/malformed/unexpected-kind files in `evidence/record_approvals/` now force `global.status=INCONSISTENT`, nonzero CLI exit and `admitted_records=0` — in BOTH `audit` and `replay` (replay emits `orphaned_approval_artifact` diffs → DIVERGENT). Malformed non-dict report records are global INCONSISTENT, not merely record-level.
- **P161.2 stamp selection:** `replay --stamp S` now selects exactly `release_record_admission_<S>.json`; missing target → `UNVERIFIABLE` + `release_report_missing:stamp=<S>`, never substitutes the latest report.
- **P161.3 decision-log verification in replay:** replay runs `_check_decision_log` (JSONL parse, record-hash recompute, prev-hash chain, duplicates, RELEASED coverage) plus three-way state agreement log↔reconstructed↔report (`decision_log_state_mismatch`, `decision_log_report_state_mismatch`, `decision_log_unknown_record`). Missing log → INCOMPLETE; all other log defects → DIVERGENT; never RECONCILED.
- **Hardening:** duplicate report keys detected before dict construction (no silent collapse); wrong `kind`, non-list `records`, non-dict report/records all fail closed; `admitted_records` nonzero only when global OK AND all RELEASED verify; deterministic + read-only preserved.
- **Semantic finding (documented):** record approvals are evidence-scoped, not stamp-scoped — `evidence_sha256` binds rule version + request + tier-report + assignment hashes + evidence object. Replaying an older report after newer approvals exist legitimately yields DIVERGENT (older BLOCKED state no longer reproducible). Verified by test, not a bug.
- **Tests:** `test_p160_record_admission_audit.py` 35/35 (19 new adversarial: orphans×4, stamp×3, log×7, robustness×5); focused P154–P160 suites 110/110; full discovery **578 tests OK**; `py_compile` clean. Fixture outputs regenerated under `fixtures/p160_audit/`.
- Doc: `docs/P161_AUDIT_REPLAY_HARDENING.md`. P154–P159 behavior preserved; Agent-4 P158/P221 files untouched; no admissions, promotions or fabricated approvals. Exact-head CI: https://github.com/jaljala044/Nepse-master-data/actions/runs/46637449850 → success.

## December 1, 2026 independent record-admission audit & replay checkpoint (master-admission assignment P160)

Master-data `95bf7c3f5836f8b00690d4dfd6ba00610bd741b5` on `research/v301-master-admission`:

- **`tools/p160_record_admission_audit.py`** — read-only auditor + deterministic replay for P159 `release_record_admission_*.json` reports. Never trusts reported states: recomputes `record_sha256`, re-derives the tier-A record set from request-bound tier report + hash-verified assignment CSVs, reproduces `evidence_sha256` from the exact source evidence object, re-validates per-record approval artifacts via `release_gate.verify_record_approval`, and verifies decision-log JSONL `record_hash`/`prev_record_hash` chains, coverage of RELEASED records, duplicates, orphaned approvals and unexpected artifact kinds.
- **Verdicts:** `VERIFIED` / `INCONSISTENT` / `INCOMPLETE` / `UNVERIFIABLE` per record; global problems (request missing, tier-hash mismatch, broken chain) reported separately and fail closed. `admitted_records` in output = VERIFIED RELEASED count only.
- **Replay:** reconstructs each record's decision from preserved artifacts and diffs against the committed report (`RECONCILED`/`DIVERGENT`); identical inputs → identical output; no write path to gate artifacts.
- **Fixture results:** `fixtures/p159_mixed_batch/` → 1 VERIFIED / 1 INCOMPLETE (correctly BLOCKED_APPROVAL); replay RECONCILED, 0 diffs. Committed outputs under `fixtures/p160_audit/` — outside `evidence/` so the repo-level `admitted_records=0` invariant scan is unaffected (synthetic fixture releases legitimately report nonzero admissions).
- **Tests:** `test_p160_record_admission_audit.py` 16/16 — post-release evidence alteration, approval substitution, reviewer/timestamp edits, deleted/duplicated/chain-broken log entries, forged report states, missing/duplicate report entries, stale rule-version, orphaned approvals, valid-record-survives-blocked-record, corrupted shared trust config.
- Doc: `docs/P160_RECORD_ADMISSION_AUDIT_AND_REPLAY.md` (commands + verdict semantics). P154–P159 behavior preserved; Agent-4 P158/P221 files untouched. No actual release discrepancy found — the only committed record-level report is the synthetic P159 fixture.
- Full discovery: 559 tests, 2 invariant failures caused by audit outputs initially placed under `evidence/` claiming fixture `admitted_records=1` — relocated to `fixtures/p160_audit/`, invariant suites re-verified green.

## December 1, 2026 record-level admission isolation checkpoint (master-admission assignment P159)

Master-data `2ee8f29c2673088f19844aabe5cd267cc99be563` on `research/v301-master-admission`:

- **New path:** `release_gate.py apply-records` — every tier-A record gets an independent decision: `record_sha256` (canonical key) + `evidence_sha256` (rule version + request + tier-report + assignment hashes + full source evidence object) + per-record approval artifact `evidence/record_approvals/<record_sha>.json` binding all hashes + reviewer + timestamp + rationale.
- **Batch approval no longer sufficient:** `apply` unchanged (strict all-or-nothing); `apply-records` releases only records with valid per-record approvals — mixed batches produce deterministic partial reports.
- **Isolation vs global failure:** per-record approval defects → that record `BLOCKED_APPROVAL`; duplicate keys → `BLOCKED_PROVENANCE`; bad captures → per-capture blocked states in `capture_evidence` (cannot be cited, don't contaminate records); corrupt/missing keyring, tier-report tamper, bad batch approval → global `admitted=0`.
- **Real gap closed:** tier-report file is now re-hashed against the request-bound sha256 at apply time in BOTH paths (`tier_report_hash_changed_since_request`) — previously re-read without re-verification.
- **Stale-approval invalidation:** evidence/request/rule-version changes all break approval binding; approval replay across records fails `record_sha256_mismatch`.
- **Audit:** `release_record_admission_<stamp>.json` (schema v3, per-record decisions + counts + capture summary) + hash-chained `release_record_decisions_<stamp>.jsonl`.
- **Fixture:** `fixtures/p159_mixed_batch/` synthetic batch → committed report shows 1 RELEASED / 1 BLOCKED_APPROVAL / 1 non-candidate; `admitted_records=0` semantics preserved (fixture-only).
- **Tests:** `test_p159_record_level_admission.py` 15/15; focused 62/62; full discovery **523 tests OK**; `py_compile` clean.
- Doc: `docs/P159_RECORD_LEVEL_ADMISSION_ISOLATION.md`. Agent-4 P155/P158/P221 files untouched.

## December 1, 2026 release-gate enforcement checkpoint (master-admission assignment P157)

Master-data `e091e4b662b29afae1f7ef1fb11cb8b7f84c9286` on `research/v301-master-admission`:

- **P156 verifier now enforced at release time:** `release_gate.py apply_gate` runs `verify_capture_evidence` over `evidence/captures` after approval+tier-key checks, before emitting `release_admission_*.json`. New `verify_tree` helper shared with the batch CLI.
- **Fail-closed mapping:** attested capture + missing/unreadable keyring → KEY_UNAVAILABLE → `BLOCKED_AUTHENTICITY`; tampered/forged attestations → `BLOCKED_AUTHENTICITY`; unknown signer after rotation → same; spoofed/unapproved URLs → `BLOCKED_SOURCE_AUTHORITY`; payload/content mismatch, quarantine → `BLOCKED_PROVENANCE`. Legacy `DECLARED_UNATTESTED` (all 4 existing fragments) never blocks, never upgrades.
- **Report schema v2:** adds `release_state`, `state_transition` (ELIGIBLE_FOR_HUMAN_REVIEW→APPROVED_FOR_RELEASE→RELEASED), `evidence_verification` (rule_version, per-state counts, full per-capture decisions incl. signer_key_id — never key material). CLI: `apply --trusted-keys KEYRING.json [--captures-root DIR]`.
- **Route inventory + diagram:** `docs/P157_RELEASE_PATH_ENFORCEMENT.md` — 7 enforcement points; intake cannot admit (`admitted_records=0` hard-coded); `apply_gate` is the sole admission artifact path and now self-enforces evidence verification even when invoked directly (no CLI bypass).
- **Decision separation preserved:** authenticity ≠ source authority ≠ provenance ≠ identity/lifecycle/record correctness ≠ human approval ≠ admission.
- **Tests:** `test_p157_release_gate_integration.py` 14/14 (forged VERIFIED claims, post-sign edits, no-keyring, rotation, spoofed URLs, byte swaps, missing keyring, approval-missing, direct-call parity); release-gate + P156 suites green; full discovery **508 tests OK**.
- Real gate re-verified fail-closed (`request_sha256_mismatch` unchanged). `admitted_records=0`; Agent-4 P155/P206 files untouched.

## December 1, 2026 admission-verification checkpoint (master-admission assignment P156)

Master-data `76fcdd2c1398c2669574cfbf3565b5f936403042` on `research/v301-master-admission`:

- **Independent verifier:** `tools/p156_admission_verification.py` (`decide`/`batch`) recomputes all trust from retained bytes + operator keyring — self-reported `attestation_status=VERIFIED` recorded as claim only, never trusted.
- **Checks:** fragment parse → quarantine → attestation discovery (auto + explicit; duplicates rejected) → signer_key_id keyring resolution (UNKNOWN_SIGNER) → HMAC verify (INVALID_ATTESTATION) → payload-vs-fragment diff (PROVENANCE_MISMATCH) → official-allowlist URL/hop validation + response sanity (SOURCE_AUTHORITY_UNVERIFIED) → raw-byte hash/size (CONTENT_HASH_MISMATCH) → ELIGIBLE_FOR_REVIEW only for verified official captures. KEY_UNAVAILABLE/DECLARED_UNATTESTED/QUARANTINED/VERIFIED_AUTHENTIC complete the ten-state machine; no auto-transition to eligible.
- **P154 addition:** attestations now carry `signer_key_id` (sha256(key)[:16], public ID only); legacy attestations verify by keyring trial.
- **Key custody:** signing key (capture host) vs trusted keyring (admission host) documented; in-repo keyrings refused; symmetric-HMAC limits + Ed25519 future option documented; rotation = keyring removal → UNKNOWN_SIGNER (preserved).
- **Admission-route trace:** intake (admitted_records=0 hard-coded), manifest claims, release_gate (sole admission path, human-signed sha256-bound approval — currently fails closed), exception runner, lifecycle tools — no bypass exists because captures never reach admission.
- **Compatibility:** `evidence/p156_historical_compatibility_2026-12-01.json` — 4 legacy fragments (3 NEPSE + 1 CDSC) all DECLARED_UNATTESTED, retained, not upgraded. Hash-chained decision log `evidence/p156_decision_log_2026-12-01.jsonl` (tamper-evident, not claimed immutable).
- **Tests:** `test_p156_admission_verification.py` 25/25 adversarial; focused capture suites 135/135; full discovery **480 tests OK**; `admitted_records=0`.
- Doc: `docs/P156_ADMISSION_VERIFICATION_TRUST_BOUNDARIES.md`. Agent-4's untracked P155/P206 files untouched.

## December 1, 2026 fetch-time attestation checkpoint (master-admission assignment P154)

Master-data `cdacd40bba9864b4cc5b3e93a649a9a472638543` on `research/v301-master-admission`:

- **Gap closed:** P152 guaranteed official-URL provenance but a self-consistent hand-forged fragment could still pass assemble+intake — nothing bound a fragment to an actual fetch event.
- **Mechanism:** `tools/p154_capture_attestation.py` issues detached `.attest.json` per fragment — HMAC-SHA256 over canonical JSON of all capture fields + whole-fragment `fragment_sha256`; key from `--key-file` outside repo or env `NEPSE_CAPTURE_KEY` (in-repo key files refused, key never committed/logged).
- **Assemble integration:** sibling attestation verified fail-closed — present-but-invalid/unverifiable rejects the whole assemble; absent → `attestation_status=DECLARED_UNATTESTED` (Agent-4 pre-P154 captures stay compatible, never upgraded); valid → `VERIFIED` + `attestation_sha256` recorded in manifest.
- **Intake:** `attestation_status`/`attestation_sha256` accepted as informational provenance only (enum+hex validated) — VERIFIED never upgrades authority by itself.
- **Tamper coverage:** 20 tests — fragment edits (URL/timestamp/redirect chain/capture_id/metadata) detected even after attacker recomputes self-hashes; attest payload/signature tamper; wrong key; missing/short/in-repo keys refused.
- **Also fixed:** Agent-4 `test_official_nepse_source_probe` allowlist repaired for `COVERAGE_GAP_` class their P153 matrix emits (pre-existing HEAD failure, unrelated to P154).
- **Docs:** `docs/P154_FETCH_TIME_EVIDENCE_AUTHENTICITY.md` — threat model, key custody, residual risks (key compromise = trusted signer; stripping attest downgrades safely; append-only register alternative evaluated).
- Focused 135/135; full discovery **455 tests OK**; `admitted_records=0`; no promotions.

## December 1, 2026 official-provenance closure (master-admission assignment P152 — distinct from parallel `p152/evidence-integrity-hardening` PR #7 source-integrity work)

Master-data `2e3c0d8c58f3656cee7efbe37cc85877a7d2d8d8` on `research/v301-master-admission`:

- **Defect closed:** P147 intake accepted any well-formed `source_url_or_document_id` for `source_authority=official` — hand-edited fragments/manifests could claim official authority with third-party, malformed, http-downgraded, userinfo-bearing, invalid-port, suffix-spoofed or document-id provenance.
- **Intake layer:** `tools/p147_capture_intake.py` `_official_source_url()` requires official captures to carry an approved official https URL — exact hostname match against `OFFICIAL_HOSTS` (nepalstock.com.np, www.nepalstock.com.np, newweb.nepalstock.com, nepse.com.np, www.nepse.com.np, cdsc.com.np, www.cdsc.com.np), no userinfo, valid port, trailing-dot rejected; doc-id strings cannot be official.
- **Assemble layer:** `tools/p150_public_source_capture.py` `assemble()` re-validates every fragment provenance URL (`request_url`, `final_url`, `hops[].url`, `redirects[]`) against the same allowlist — redirect metadata treated as untrusted input; raw bytes hash/size re-verified, path-confined, dup IDs rejected.
- **Residual (documented):** URL provenance is validated, not byte authenticity — a fully self-consistent hand-forged fragment declaring official URLs could still pass; fetch-time signing flagged as future work.
- **Tests:** `test_p152_provenance_bypass.py` 18/18; intake suites 64/64; P150+P151 33/33; full discovery **426 tests OK**; `py_compile` clean.
- Doc: `docs/P152_OFFICIAL_PROVENANCE_BYPASS_CLOSURE.md`. `admitted_records=0`; no promotions, no lifecycle changes.

## December 1, 2026 redirect-security checkpoint (Devin assignment P151)

Master-data `de8710d389615aab29c615121e836ddc9a4d2f7b` on `research/v301-master-admission`:

- **Defect fixed:** P150 fetch auto-followed redirects while official authority was checked only on the initial host — official→unapproved redirect could mint official-classified evidence.
- **Fix:** manual redirect loop — every hop structurally validated (https-only, no userinfo, valid host/port), `allowed_hosts` allowlist enforced per-hop for official fetches, relative redirects resolved via urljoin, 5-hop cap; violations raise FetchError → no fragment written. Suffix spoofs, HTTPS downgrades, credential targets all rejected.
- **assemble() hardened:** raw_path confined to fragment root (no traversal/symlink escape), byte_size+SHA-256 re-verified per artifact, duplicate capture_id rejected, malformed/problem fragments excluded, no manifest overwrite.
- **Tests:** `test_p151_redirect_security.py` 18/18 (mocked opener); P150 suite 15/15 still green; full discovery 388 tests OK; py_compile clean; CI run 46585018586 success on exact head `de8710d3`.
- Doc: `docs/P151_OFFICIAL_SOURCE_REDIRECT_SECURITY.md`. `admitted_records=0`.
- Note: branch advanced via parallel P153–P181 commits (`6631c49`); p150 tool was unchanged — no dedup conflict.

## December 1, 2026 scanner-reference export hardening checkpoint (Devin assignment P150 Agent 1)

Master-data `p150/scanner-reference-export` head `535221c3e65a8e4f9e3edf31affdcddbf6e771d4` (draft PR jaljala044/Nepse-master-data#8; base `901c430`):

- **RB-01/RB-02 closed:** evidence classification is separated from production authorization; review-only records cannot independently authorize verified production valuations. Production verification flags are bound to authenticated record-level admission decisions only. Malformed nonempty lifecycle dates, duplicate/conflicting IDs, and unrestricted-interval fallbacks are rejected.
- **Authenticated manifests:** `tools/p150_authenticated_authorization.py` emits `authenticated_admission_manifest.v1` and `quarantine_resolution_manifest.v1` under policy `p150.authorization.v1`, binding security ID, lifecycle interval, evidence IDs, source artifact SHA-256, independent decision ID, authorized reviewer, approval timestamp, permitted use, and revocation/supersession semantics. Tier-A exception-ledger research approval cannot authorize security-master or corporate-action production admission.
- **Quarantine resolution:** resolutions bind each exclusion to its original exception, supporting evidence, independent approval, and source digest; disposition names alone are not authorization. Current real manifests contain zero authorized admissions/resolutions.
- **Corporate actions:** all 6,501 candidates preserved as review-only; identity resolution is effective-dated and ambiguous/unresolved identities remain explicitly unverified; no adjustment factors or Gregorian conversions fabricated.
- **Contract:** `docs/P150_SCANNER_REFERENCE_PRODUCER_CONSUMER_CONTRACT_2026-12-01.md` gives Agent 2 schemas, digests, authorization semantics, policy versions, rejection conditions, and synthetic fixture expectations without modifying scanner consumer code.
- **Tests:** focused P150 suites 14/14; full discovery **384 tests OK**; `lifecycle_baseline.py` valid with `admitted_records=0`; bundle validation true; exact-head CI check `142437974420` success.
- **Blockers unchanged:** official NEPSE primary captures still absent; 77-symbol evidence queue, pre-2012 archives, 2016-09-04 scope hypothesis, canonical sector/broker identity sources, source-rights approvals, and independent admissions remain external/review-gated. No merge, self-approval, canonical admission, or production activation.

## December 1, 2026 dynamic-readiness checkpoint (Devin assignment P151)

Master-data `p151/dynamic-evidence-readiness` head (draft PR jaljala044/Nepse-master-data#6; base `901c430`):

- **Run-time readiness:** `tools/p151_dynamic_evidence_readiness.py` recomputes per-symbol readiness each run from the P146 matrix + live fail-closed archive scan + latest P150 probe evidence — never a frozen snapshot.
- **Fail-closed states:** OFFICIAL_EVIDENCE_PRESENT_REVIEW / NON_OFFICIAL_EVIDENCE_ONLY / NO_EVIDENCE_CAPTURED (AWAITING_CAPTURE | ACQUISITION_BLOCKED_ALL_SOURCES_UNREACHABLE | ACQUISITION_STATUS_UNKNOWN_NO_PROBE) / READINESS_UNKNOWN_ARCHIVE_ERRORS. Missing probe evidence never assumed reachable; bool security-ids cannot match.
- **Current result:** archive CLEAN (1 synthetic import); all 4 probed official sources unreachable; 77/77 NO_EVIDENCE_CAPTURED + ACQUISITION_BLOCKED_ALL_SOURCES_UNREACHABLE. Emits `evidence/p151_dynamic_readiness_2026-12-01.{json,csv}`.
- **Tests:** 14 readiness regressions; full discovery 384 tests OK.
- `admitted_records=0` throughout; review-only, no promotion.

## December 1, 2026 public-source capture checkpoint (Devin assignment P150)

Master-data `901c430afb1ab800f5817ea6dfae3d7562a0a2c2` on `research/v301-master-admission` (on top of parallel finalize `060e583`):

- **Gate:** P146–P149 verified committed; no duplicate work. Parallel agent's P149 finalize commit `060e583` already on branch — built on it.
- **Capture adapter** `tools/p150_public_source_capture.py`: fetch (byte-preserving HTTPS GET, redirects/final-URL/status/content-type/tz timestamp/SHA-256, official-host allowlist, problem-gated) + assemble → p147.v1 manifest for hardened P149 intake.
- **Live probes — BLOCKED_NETWORK:** nepalstock.com.np TLS/HTTP stall (TCP connects, no response), nepse.com.np DNS NXDOMAIN, cdsc.com.np connect timeout. Per-source diagnostics + repro commands in `evidence/p150_public_source_capture_results_2026-12-01.json`. Network/build-env failure, not source absence (2026-11-28 classification capture proves endpoint works).
- **Match report** `evidence/p150_symbol_evidence_match_report_2026-12-01.csv`: all 77 symbols NO_MATCHING_IMPORT; missing artifacts carried forward.
- **Tests:** `test_p150_public_source_capture.py` 15/15; full discovery 370 tests OK; CI run 46577991027 success on exact head `901c430a`.
- **Operator path documented:** run fetch+assemble+import from GitHub Actions runner or unrestricted host; no credentials needed for public API.
- `admitted_records=0`; no promotions.

## December 1, 2026 source-integrity checkpoint (Devin assignment P152; renumbered from P150 after parallel-session label collision)

Master-data `p152/evidence-integrity-hardening` head (draft PR jaljala044/Nepse-master-data#7; base `901c430` = parallel P150 public-capture adapter; supersedes closed draft #5):

- **Source references:** empty/malformed/untrusted `source_url_or_document_id` rejected; `official` claims require trusted origins — exact match against the P150 adapter `OFFICIAL_HOSTS` (nepalstock.com.np, newweb.nepalstock.com, nepse.com.np, cdsc.com.np + www) or NEPSE/SEBON/CDSC document-issuer prefixes; allowlist fail-closed if adapter module unloadable; secondary sources exempt.
- **Declared vs authenticated provenance:** new `authority_basis` manifest field; `authenticated_*` requires official authority + trusted origin; index emits derived `provenance_status` (AUTHENTICATED_ENDPOINT/DOCUMENT, DECLARED_OFFICIAL_UNVERIFIED, SECONDARY_DECLARED, SYNTHETIC) — declared labels never upgraded.
- **Full manifest preservation:** P149 `**cap` index embedding retained; P152 adds explicit `authority_basis`/`provenance_status`/`security_id` fields.
- **Dates/identity:** real Gregorian `effective_date` (P149 `_valid_date`) + new PIT rule (not after `retrieved_at`); canonical `security_id` schema (bool/zero/negative/malformed/>9,999,999,999/non-canonical rejected); strict top-level schema (unknown fields rejected).
- **Streaming integrity:** whole-file hashing replaced by 1 MiB-chunk SHA-256 + byte-count verification in validate and post-copy verify.
- **Tests:** 24 adversarial regressions (malformed inputs, 64 MiB artifact, fabricated authority, provenance tampering); intake suites 103 OK; full discovery 394 tests OK.
- `admitted_records=0` throughout; no raw evidence modified; P147–P149 guarantees preserved.

## December 1, 2026 archive-integrity checkpoint (Devin assignment P149)

Master-data `40bfb7973f8a22de35eb05ad2b01abdfbb389877` on `research/v301-master-admission`:

- **Fail-closed index scan:** any unreadable/malformed/field-missing index, duplicate capture_id, escaping stored_path, or artifact SHA-256/size mismatch blocks ALL imports; nothing silently skipped.
- **No-clobber publish:** `os.rename` fallback removed — `os.link` only; collision or unsupported primitive rejects import. Failed batches preserved as `failed-<id>` + `failure_diagnostic.json` (bytes never destroyed).
- **Audit tool** `tools/p149_capture_archive_audit.py` + schema: read-only deterministic JSON; real archive audits CLEAN (0/0). Detects orphaned batches, unindexed artifacts, tmp residue, cross-index dup references.
- **Provenance:** index embeds manifest_sha256/byte_size/stored_path (manifest bytes preserved in batch); full per-capture provenance fields; readiness now matches actual imports by symbol/ISIN/security-id → OFFICIAL_CAPTURE_PRESENT_REVIEW / SECONDARY_OR_SYNTHETIC / NO_MATCHING_IMPORT.
- **Defect-review fixes** (parallel suite, 10 tests): regular-file raw_path, canonical security_id, real calendar dates, non-empty provenance strings, no future generated_at, parsed_path confinement.
- **Tests:** 15 archive-integrity + 10 defect + 18 P147 + 21 P148 = 64 intake tests; full discovery green; CI run 46576947674 success on exact head `40bfb797`.
- `admitted_records=0` throughout.

## December 1, 2026 capture-intake finalization checkpoint (Devin assignment P149)

Master-data `060e58327176d18e299670fb59dab7d094331d05` on `research/v301-master-admission` (PR #1 head; follows `40bfb797`):

- Final evidence commit regenerates `p147_capture_readiness` (`import_scan`: 1 synthetic import, 0 official captures, 77 symbols still unmatched) and adds clean `p149_archive_audit_2026-12-01.json` (0 errors / 0 warnings); `test_p149_capture_intake_defects.py` pins manifest-source-path provenance.
- Verification on this head: focused intake suites 64 OK; full discovery 355 OK; `lifecycle_baseline.py` valid=true with `admitted_records=0`; exact-head CI run 46577444532 success.
- Coordination unchanged: scanner #469 `e86b94de`, #471 `3cc95909`, #529 `1095f96d` open/mergeable; master-data PR #3 `70707c9d` open. No lifecycle duplication or promotion.
- Blockers unchanged: official NEPSE primary captures absent; the 77-symbol primary-evidence queue, pre-2012 archives, the 2016-09-04 110-contract scope hypothesis, calendar rulings and PR merges remain external/owner/independent-review gated. `admitted_records=0`.

## December 1, 2026 capture-intake hardening checkpoint (Devin assignment P148)

Master-data `e939eab80c1c7ef12c02b2f39353b079799db766` on `research/v301-master-admission`:

- **Hardened `tools/p147_capture_intake.py`:** raw_path confined to manifest dir (absolute/`..`/symlink-escape/file-type-allowlist rejected); capture_id charset+length limit; destinations proven inside `evidence/captures/<date>/batch-<uuid>/`; duplicate capture_ids rejected across ALL prior import indexes; flock-serialized transactional import — preflight, staged copy, post-copy SHA-256+size verify, atomic no-clobber `os.link` publish, unique per-batch index, full rollback on failure.
- **Provenance:** URL/doc-id syntax, tz-aware timestamps, symbol/ISIN/security-id formats (ISIN corrected to NPE+9), synthetic/secondary cannot claim official document_kind, nonzero admitted_records rejected, identity conflicts preserved never auto-resolved.
- **Adversarial suite:** `test_p148_capture_intake_security.py` 21 tests + `evidence/p148_adversarial_test_manifest.json`; all unsafe paths/collisions/partial imports/provenance tampering fail closed.
- **Fixes found by tests:** rollback left `.tmp-*` residue (fixed); ISIN regex was 8 chars (real=9); concurrent-import test isolation.
- **Evidence:** `docs/P148_CAPTURE_INTAKE_SECURITY_REVIEW.md`; blocker report updated; P146/P147 artifacts byte-identical (hashes unchanged).
- **Tests:** 330 discovery tests OK locally; CI run 46575164588 green on exact head `e939eab8`.
- P147 fixture capture_id bumped synth-001→synth-002 (global dup detection working as designed).

## December 1, 2026 primary-evidence capture & intake checkpoint (Devin assignment P147)

Master-data `72a1633892ade06eac84c92fbfe4adc7e37be7f8` on `research/v301-master-admission`:

- **P146 audit re-verified:** matrix regenerated from hash-pinned inputs; 77 rows, 62/15 disjoint cohorts, request queue aligned, all input SHA-256s match manifest.
- **Capture intake CLI** `tools/p147_capture_intake.py`: `validate` / `import` (dry-run default, `--apply` copies raw bytes to `evidence/captures/<date>/` with overwrite refusal) / `readiness`. Enforces schema `evidence/p147_capture_manifest_schema.json` (p147.v1): provenance fields, tz-aware timestamps, SHA-256+size verification, duplicate capture_id rejection, synthetic≠official-kind.
- **Readiness report** `evidence/p147_capture_readiness_2026-12-01.json`: all 77 symbols with per-symbol `missing_primary_artifacts`; 8 identity cases + 37 sparse/re-listed get extra required artifacts.
- **Synthetic fixture** imported end-to-end once (`evidence/captures/2026-12-01/`, `source_authority: synthetic`) — pipeline proof only, not evidence.
- **Blocker report** `evidence/p147_source_blocker_report.md`: NEPSE API still unreachable; owner-actionable paths documented (credentialed host capture, NEPSE publications archive, corporate-action records).
- **Runbook** `docs/P147_PRIMARY_EVIDENCE_CAPTURE_RUNBOOK.md`.
- **Tests:** `test_p147_capture_intake.py` 18/18 pass; full discovery 309 tests OK; CI run 46572696722 green on exact head `72a16338`.
- `admitted_records=0` invariant re-verified across all evidence JSONs.

## December 1, 2026 primary-evidence recovery checkpoint (Devin assignment P146)

Master-data `19486899aceffb8a6bd298a2e94da06a2ef04380` on `research/v301-master-admission`:

- **Evidence-readiness matrix:** `evidence/p146_primary_evidence_matrix_2026-12-01.json` — all 77 unverified symbols classified VERIFIED_PRIMARY=0 / PARTIAL_PRIMARY=50 / COVERAGE_GAP=27 / SECONDARY_ONLY=0 / NO_EVIDENCE=0. Machine-readable request queue: `evidence/p146_primary_evidence_request_matrix_2026-12-01.csv`. Hash manifest: `evidence/p146_source_manifest_2026-12-01.json`.
- **8 identity cases:** all PARTIAL_PRIMARY; ISIN/security-id continuity explicitly NOT proven (single 2026-11-28 snapshot, no ISIN change-history endpoint); listingDate==tradingStartDate + capitalGainBaseDate recorded as corroboration only. No dates changed.
- **COVERAGE_GAP=27** within the 77-set (P145's 36 counted the wider unverified pool incl. 9 scanner-verified). NABIL/NICL flagged `sparse_or_relisted_review` (listingDate 1985/analogous vs 2007 trading start; no interpolation).
- **Unavailable primary sources documented:** live NEPSE API unreachable from build env; no pre-2012 classification history, no first-executed-trade ledger, no ISIN change log. Acquisition requires owner/credentialed host or CI runner.
- **Tests:** `test_p146_evidence_matrix.py` 17/17 pass; full discovery 291 tests OK locally; CI run 46557567689 green on exact head `19486899acef`.
- Doc: `docs/P146_PRIMARY_LIFECYCLE_EVIDENCE_RECOVERY.md`. `admitted_records=0` invariant re-verified.

## December 1, 2026 lifecycle cohort reconciliation checkpoint (Devin assignment P145)

Master-data `b689de1` on `research/v301-master-admission`:

- **Denominator reconciled:** scanner-62 ⊂ master-data-77; 15 extra are stricter coverage holds (13 HISTORICAL_COVERAGE_INCOMPLETE + HEI/SWMF), not promotion blockers. Evidence: `evidence/p145_lifecycle_cohort_reconciliation_2026-12-01.json`.
- **8 identity cases cross-checked vs NEPSE classification capture (2026-11-28):** all have listingDate==tradingStartDate (corporate event) with capitalGainBaseDate 2001/2006 predating it — primary-source corroboration of entity continuity; still unverified pending first-trade evidence.
- **P141 classifier regression:** zero false boundary classifications on the 8 cases; NIMB control probes correct.
- **Pre-archive cohort is 36** (not 27): exchange starts 2007–2014 predate Chukul coverage — continuity untestable, genuinely blocked on pre-2012 sources; NABIL/NICL sparse-coverage flags noted.
- **17 lineage-collapse agreements** = genuine 4-source corroboration (chukul/menace/sharehub/srijan); 13 already scanner-verified.
- **Admission-invariant CI:** `test_admission_invariant.py` (3 tests) scans all evidence for nonzero `admitted_records` + asserts gate fail-closed; runs in existing master-admission workflow.
- **Synthetic backup drill:** create→verify→restore→audit all pass on main `e2e28960`; JSON at `evidence/p145_synthetic_backup_restore_2026-12-01.json`; synthetic only.
- **#471/#469 plan:** land #469 first, rebase #471 (additive NMLBBL/SMPDA rows), re-run lifecycle tests.
- Doc: `docs/P145_LIFECYCLE_COHORT_RECONCILIATION.md`.

## December 1, 2026 release-gate evidence reconciliation checkpoint (Devin assignment P144)

- **PR #528** still open @ `fc8710fa` (not merged); all five P143 docs verified present on `docs/p143-release-gate-blockers`; CI green.
- **Parallel P144 workspace detected:** `nepse-scanner-p141` worktree holds branch `fix/nimb-sail-identity-provenance-p141` — #529 head advanced to `1095f96d` (merge of `e86b94de` + "P144: review fixes"); all checks green. Devin did not duplicate that work.
- **Lifecycle evidence reduction (master-data `9b0532b`):** all 8 identity-boundary cases (CZBIL, GBIME, JBBL, KBL, MNBBL, PCBL, SADBL, SANIMA) show **continuous Chukul trading through exchange tradingStartDate** (≤10d gap, max close jump 2.0–3.7%) — entity-continuity pattern, NOT NIMB-style ticker reuse. None promoted; missing primary listing/continuity notices + pre-2012 coverage.
- **Disagreement drivers (77 unverified in master-data sweep):** coverage-boundary divergence 70, ShareSansar-lineage outlier 77 (universal — archive artifact, not independent), agreement-after-lineage-collapse 17. Dominant cause = coverage boundaries + source duplication, not contradictory trades.
- **Backup readiness:** main `e2e28960` — 25 `test_evidence_backup*` + 8 `test_evidence_recovery*` pass; off-host mount/quiescence/encryption remain owner/ops dependencies; no real backup claimed.
- **PR state:** #522 head `0c01b1dd` (new UI commits, all checks green); #523 `a4bed743`, #525 `f8913388`, #526 `78ff5f11`, #527 `10806c11` unchanged, all open, none merged.

## November 30, 2026 release-gate blocker reduction checkpoint (Devin assignment P143)

- **PR #528** `docs/p143-release-gate-blockers` @ `fc8710fa` → main: five review-ready docs under `docs/p143/` — blocker register + owner-decision matrix, independent-review packages (#526/#527/#522/#523/#525), reproduced 62-case lifecycle matrix, P01 calendar authorization matrix, real-backup operational readiness checklist. CI `unit-tests` green on exact head.
- **Live-state changes detected:** #522 head advanced `e009ad24`→`1a9627f8` (new transaction/holding-preference UI commit, CI green, now draft); #469 head advanced `0e8aaee0`→`e86b94de` (merge of main, all checks green); 62 unverified reproduced at new head.
- **Reviewer requests:** attempted via API for #526/#527/#522/#523/#525 — rejected ("cannot request review from pull request author"); sole collaborator `jaljala044` is also the author identity. Independent review requires a human reviewer; packages delivered instead.
- **Lifecycle matrix:** 62 cases classified — 27 pre-archive-boundary, 25 earlier-independent-positive-volume, 8 identity-boundary, 2 coverage-incomplete; 52/62 have zero five-archive agreement. All remain `HOLD_LIFECYCLE_UNVERIFIED`; `admitted=0`.
- **P01:** authorization matrix documents paired 2016-09-03/09-04 ruling requirement + per-date proposals; nothing applied.
- **Real backup:** readiness checklist confirms code paths verified synthetically only; off-host mount, quiescence, encryption, real restore drill remain owner/ops dependencies.

## November 30, 2026 deployment follow-up checkpoint (Devin assignment P142)

### PR #526 — independent-review ready (head `78ff5f11`, base main `e2e28960`)

- Diff is exactly 3 files / +56 −10: `docker-persistence.yml`, `P4_29_DOCKER_PERSISTENCE_TEST.md`, `verify_docker_persistence.py`. No unrelated changes.
- Checklist verified and posted on the PR (comment 7288224881): push-to-main + workflow_dispatch triggers, restart+force-recreate drill on the same named volume, triple row verification, step-summary + artifact evidence, `if: always()` teardown, fail-closed job, no secrets.
- Exact-head CI: `restart-persistence` success (run 46481018181, batch `0a02d0a4-48bd-485c-b706-d3d35f77326e`) + `unit-tests` success. Local: py_compile OK; 54/54 `test_evidence*` pass. Awaiting independent review; not merged.

### PR #83 → ported to PR #527 (head `10806c11`)

- Unique scope confirmed: 8 commits / 3 files (+519) — advisory-only `audit_backup_retention` (never deletes), hash-chained restore-drill log (flock, symlink-safe, fail-closed), 8 tests, ops doc with explicit non-claims.
- Ports cleanly onto main (imports compatible with main's hardened `evidence_backup.py`); 8/8 tests pass locally; exact-head CI all green including Docker drill (run 46486888050).
- **Recommendation:** land #527 after review; #83 then closable as superseded (owner decision). Real backups still need off-host mount, quiescence, encryption — ops dependencies.

### #79/#81/#82 reconciliation (comments posted; no closures)

| PR | Head | Unique vs main | Verdict |
|---|---|---|---|
| #78 (p4-26 audit, stack base) | `85fa042b`-lineage | evidence_recovery audit — superseded by main's hardened version | redundant |
| #79 | `d2ff40f6` | none — lacks `_validate_backup_source_destination`, `_resolve_within_root` guards | redundant, would regress |
| #81 | `ff0e0c19` | none — same staleness + missing `NEPSE_PORTFOLIO_DB` | redundant, would regress |
| #82 | `880a7352` | recreate drill + verify workflow — superseded by #526 | redundant after #526 |
| #83 | `45d5abc1` | retention/drill ops — ported to #527 | superseded by #527 |
| #84 | `0b0f45f8` | none — content identical on main via #392 | already integrated |

All deployment content on main arrived via merged #392 (`76f91c4b`) plus later hardening. Owner decisions required for closing the stale stack; Devin closed nothing.

### Run evidence re-verified

- #82 `880a7352` → run 46480486061 success (unchanged head).
- #526 `78ff5f11` → run 46481018181 success (unchanged head).
- #527 `10806c11` → run 46486888050 success (new).

## November 30, 2026 Docker persistence verification checkpoint (Devin assignment)

P0 deployment-verification blocker cleared using Docker-capable GitHub Actions runners; no local Docker required.

### Docker persistence drill — PASSED on runner

- **PR #82 branch** `feat/p4-29-docker-persistence-smoke-test` head `880a7352`: new workflow `docker-persistence-verify` ran the extended drill — run [46480486061](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/46480486061), job success. Drill JSON: `status: restart_and_recreate_persistence_passed`, batch `f4101968-0891-4023-8e17-072746bb6625`, synthetic row identical before restart, after restart and after `docker compose up -d --force-recreate`. Artifact `docker-persistence-drill-880a7352…` uploaded; stack torn down with `down -v`.
- **Main-line PR #526** `test/docker-persistence-recreate-ci` head `78ff5f11` (base main `e2e28960`): ports the same recreate extension plus `push: main`/`workflow_dispatch` triggers and artifact capture to the existing `docker-persistence.yml`. Exact-head checks: `restart-persistence` success (run [46481018181](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/46481018181), batch `0a02d0a4-48bd-485c-b706-d3d35f77326e`) and `unit-tests` success. Local regression: 54/54 `test_evidence*` pass at the PR head.
- The drill proves only single-container restart/recreate survival on the named volume `nepse-api-data`; it does not prove host loss, volume deletion, backup/restore or multi-replica durability. `production_eligible: false`.

### Deployment stack reconciliation (new finding)

- Main already contains the P4.26–P4.30 deployment content via merged PR #392 (`76f91c4b`): `compose.yaml`, `Dockerfile`, `scripts/verify_docker_persistence.py` (byte-identical to pre-change #82 head), `scripts/create_evidence_backup.py`, `backend/app/evidence_backup*.py`, `docs/P4_26`–`P4_30`, and `.github/workflows/docker-persistence.yml`.
- **PR #84 integration resolved:** its head `0b0f45f8` diff vs main is empty for all operator-runner files — content fully integrated via #392; no separate integration PR required. #84 was closed unmerged by the owner on 2026-11-28.
- **Still unique to open PRs:** #83's backup retention/restore-drill operations (`backend/app/evidence_backup_operations.py`, `test_evidence_backup_operations.py`, `docs/P4_29_BACKUP_RETENTION_OPERATIONS.md`) are NOT on main. #79/#81/#82 heads are largely redundant vs main; #82 now additionally carries the recreate extension + dedicated workflow (superseded by #526 for main).
- Recommended owner action: rebase or close the stale #79/#81/#82 stack against main; land #526 for the recreate+CI upgrade; decide #83's retention-operations landing path.

### Remaining blockers / ownership

- Docker persistence: **resolved** pending #526 merge (independent review required; not merged by Devin).
- P4.30 operator runner: integrated on main; real backup runs still require approved bronze/raw paths, mounted off-host destination, writer quiescence and encryption — owner/ops dependency.
- 62 unverified lifecycle starts: unchanged, fail-closed pending independent evidence/review.
- P01 calendar rulings: unchanged, pending authorized decision.

## November 30, 2026 execution checkpoint (Devin assignment)

Continuation under the evidence-acceptance policy: execute, test, fix and report; no broad new investigations; no merges without independent review.

### PR readiness

- **#522 owner-scoped portfolio web CRUD** (`feat/private-portfolio-web-crud`, head `e009ad24`): strengthened `frontend/portfolio.test.cjs` to cover duplicate-submit suppression, 401 session loss and PATCH HTTP-500 failure/recovery. Local run via Electron-bundled Node v24: PASS. Backend owner-isolation tests: 33 pass. Exact-head CI: `build` + `unit-tests` green on `e009ad24`. PR description updated with exact results. Open, not merged.
- **#523 HRL ledger regression fixture** (`fix/hrl-ledger-regression-fixture`, head `a4bed743`): verified the fixture FAILS on `main` (missing HRL `project_owner_context` + wrong quarantine assertion) and all 5 ledger tests pass on the branch. Exact-head CI: `build-and-validate` + `unit-tests` green on `a4bed743`. PR description updated. Open, not merged.

### P01 historical evidence

- Located staged archives for all five unresolved dates (2016-04-05, 2016-09-03, 2016-09-04, 2017-03-06, 2017-10-17) under `data/staging/`; mostly header-only or single-line captures plus hf_indices, sharehub_ltp_cache and kaggle floorsheets.
- Opened **PR #525** (`docs/p01-staged-archive-session-evidence`, head `f8913388`, CI `unit-tests` green) documenting per-date secondary evidence and the menace-archive 2016-09-04/09-03 phantom-lineage concern. Calendar rulings for 2016-09-03 remain blocked pending an authorized decision; no session was invented and no records filled.

### OHLCV quarantine and Issue #5 (Nepse-master-data)

- Reproduced the 196,784-candidate repeated-adjacent audit (input SHA-256 `9fd35b2a…f2d93`) and the 841 quarantined equity OHLCV rows (SKBBL 284, AHPC 195, API 122, MERO 102, SPDL 53, CHL 45, HIDCL 30 + 4 nonpositive-price rows). Confirmed 841 ⊆ ledger's 1,331 `invalid_ohlc` findings; ledger lines 1122 (AHPC) and 2735 (API 2016-09-03) are the two `INVALID_OHLC_BOUNDS` findings; validator exit 2 with `canonical_promotion_allowed=false`.
- Evidence committed on `research/v301-master-admission` as `8bbd77f` (doc + JSON manifest `a9050d95…` + row CSV `60eb2036…`); Issue #5 commented. No repair, deletion, forward-fill or canonical promotion.
- Additional master-data commits this session: P131–P138 exception-ledger sweeps (`202831b`…`bd880ef`) and `515345d` downgrading the 2016-09-04 110-contract shortfall to a scope-difference hypothesis (status remains missing pending authoritative evidence).

### Security lifecycle

- PR #469 head advanced to `39780efc`; unverified starts reduced from 237 (main) to 62 via verified-primary-notice, archive-match and secondary-notice cohorts. All 62 remaining symbols have 5-archive agreement=false.
- PR #471 (`3cc95909`, NMLBBL/SMPDA first-trade events) overlaps lifecycle CSVs and `test_security_lifecycle_event_ledger.py` with #469 — coordination required before either merges; listing date, trading-start reference, first positive-volume bar and first executed contract remain distinct events.
- Fixed `test_validate_equity_lifecycle_input.py` assumption that `rows[0]` was unverified (now selects dynamically); pushed `0e8aaee0` to `p4114/2024-post-boundary-lifecycle-cohort`; 31 focused tests pass; exact-head CI `backend-unit-tests` + `tests-and-inventory` green.

### Deployment readiness (PRs #79/#81/#82/#83)

- Dependency chain confirmed: #79 (P4.27 backup/restore, open, base main) → #81 (P4.28 deployment baseline, base `feat/p4-27-evidence-backup-restore`) → #82 and #83 (both base `feat/p4-28-deployment-durability-baseline`). #82/#83 are siblings, not stacked on each other.
- Exact-head CI: #81 `ff0e0c19` unit-tests green; #82 `ae4c3eef` unit-tests green; #83 `45d5abc1` unit-tests + backend-unit-tests green.
- Local evidence-module tests: #82 head 21/21 `test_evidence*` pass; #83 head 29/29 pass.
- **Gap found:** closed PR #84 (P4.30 backup operator runner) is NOT an ancestor of #82 or #83; `scripts/create_evidence_backup.py`, `test_evidence_backup_operator.py` and `docs/P4_30_EVIDENCE_BACKUP_OPERATIONS.md` are absent from both heads. Any doc claiming #84 content is in #82 is inaccurate.
- **Blocker:** Docker is not installed on this machine; `scripts/verify_docker_persistence.py` and the synthetic Docker volume smoke test cannot execute locally. Reproducible acceptance procedure remains the PR-documented drill; requires a Docker-capable runner.

## November 30, 2026 integration checkpoint (second pass)

Continuation of the morning checkpoint after dependency integration. All merges are squash merges on exact reviewed head SHAs with green required checks; no self-approval of own changes.

### Integrated to main

- **#488 P01 evidence readiness chain**: #488 merged as `ede9ca6a35` after #494, #495, #496, #497 and #510 merged into its branch. One semantic conflict (#494 scope-bound coverage vs #510 fail-closed unbound evidence) resolved conservatively: scope-bound computation retained for `unbound_subset_checks` diagnostics while all four training gates remain fail-closed pending authenticated scope inventory (`BLOCKED_AUTHENTICATED_SCOPE_INVENTORY_REQUIRED`). Two scope-bound positive tests updated to assert blocked-pending-authenticated-inventory. Local unittest 19/19; CI green on `11d0acf0`/`2064c0eb`.
- **#486** floorsheet-file validation (2,471 files): rebased onto main, merged.
- **#487** rolling 3–5 year historical scope policy: merged.
- **#485** 229 calendar candidates review: merged.
- **#479, #482, #484, #490, #491, #512, #513, #515**: merged (Issue #5 adjudication binding, shared-validation fix, Issue #20 listing triage, PIT feature-calendar gate, Ignore->NO_TRADE mapping, portfolio decimal idempotency, broker review validation, positive-volume eligibility).
- **#514** this register: merged.
- **#518** independent calendar review for 2016-09-03 (new work this session): merged. Verdict CONFIRM_PROPOSED_CLOSED with cross-source timestamp forensics (zeuton byte-identical 09-03/09-04 rows; chukul UTC->NPT mapping shows zero bars for trading 2016-09-03; srijan has bars for exactly one Saturday in 2016). Canonical calendar unchanged pending human approval.

### Retargeted but still draft (need author completion/rebase)

- P01 evidence drafts #498-#508 chain and #499-#502/#507: bases retargeted from merged evidence branches to `main`; now show conflicts and require author rebase. Left as drafts.
- #503-#506 (OHLCV turnover separation, P01 research summary, first-trade audit/candidates): drafts on p01 branch (now merged); need retarget+rebase.
- #511/#516 P0 historical integrity chain: draft on `research/p0-historical-integrity`.
- #320 portfolio Slice A2: dirty draft on `feature/issue-85-portfolio-foundation`.
- #471 lifecycle first-trade cohort, #474/#475/#477/#478/#480/#481/#483/#517: drafts to main.

### Next ten priority tasks (updated)

| Order | Work | Completion evidence |
| --- | --- | --- |
| 1 | Rebase and complete the P01 draft evidence chain (#498-#508, #499-#502, #503-#507) onto main | Green CI per head; independent review records |
| 2 | Human decision on 2016-09-03 calendar correction (independent review now on file via #518) | Signed calendar change or retained-open rationale |
| 3 | Recover April 5, 2016 primary trading activity and SKDBL/SAPDBL first-trade identity | Date-matched exchange summary or executed contract + stable security identity |
| 4 | Adjudicate September 4, 2016 floorsheet 110-contract shortfall (five securities) | Original missing rows or authoritative scope explanation |
| 5 | Recover March 6 and October 17, 2017 primary session controls | Authenticated daily activity + turnover reconciliation |
| 6 | Resolve pending lifecycle identities (44 secondary / 237 undated starts) | Dated primary records for listing, first trade, boundaries |
| 7 | Wire rolling 3–5y coverage (#487 policy) into historical eligibility runtime | Boundary tests + fail-closed integration evidence |
| 8 | Finish P0 OHLCV integrity chain (#511/#516) and Issue #5 repeated-row adjudication | Field-level decisions with source hashes |
| 9 | Broker ingestion/reconciliation under #90 and broker-context profiles under #106 | Effective-dated identity, rights, contract/share/NPR totals |
| 10 | Portfolio foundation under #85 (#462-#466, #472 chain + #320) | Dependency-ordered review, owner-isolation, ledger regressions |

Production recommendations and production backtesting remain gated.

## November 30, 2026 development checkpoint

Snapshot of `main` at `dbcd7d45619691383951ab2db2e00031d88be41b`. Reviewed the open inventory of 191 PRs and 10 standalone issues for overlap and dependencies.

- P01 integration order: #485 → #486 → #487 → #488. No submitted GitHub reviews were recorded on these four PRs. At `92e01a5f0ae6b5d4de4de70c1dd7d3dce28e9bd5`, #488 passed Docker persistence acceptance, backend-tests and Backend contract tests. Each successive head diverges from its stated predecessor in Git ancestry. Compare patch equivalence after each dependency merge, then run CI on the resulting head before integration.
- Four date dispositions remain pending. #495/#499/#507 provide secondary evidence for April 5, 2016 and SKDBL. #497/#500 document the September 3 date mismatch. #496/#501/#502 provide secondary comparisons for March 6 and October 17, 2017. The September 4 floorsheet completeness shortfall of 110 contracts is a separate reconciliation issue.
- #505/#506 provide first-trade research leads. Require primary evidence for effective-dated lifecycle facts. Listing notices, trading commencement notices and proof of the first executed trade establish different facts.
- #487 implements the rolling calendar audit. Runtime eligibility integration remains pending. #494/#498/#508/#510 cover readiness validation and approval binding.
- #511 reports an exact aggregate match after recovering the 33 November 18 contracts and narrows the separate 110-contract shortfall to five securities. These are pending review. #503 separates OHLCV matching from turnover reconciliation. #515 excludes zero-volume rows marked traded from lifecycle eligibility. Issue #5 and PR #198 remain the repeated-row workstream. Keep unadjudicated rows in review.
- Issue #90 tracks broker ingestion and reconciliation. #511 adds 50 SEBON roster observations without inferring effective dates. #513 validates broker review inputs. Effective dates, source authorization and full-session controls remain evidence gates.
- Issue #85 portfolio dashboard stack: #462 → #464 → #465 → #466 → #472. #320 also remains open on its portfolio foundation base. #512 fixes idempotent retries with equivalent decimal formatting.

### Next ten priority tasks

| Order | Work | Completion evidence |
| --- | --- | --- |
| 1 | Obtain independent review for #485, then integrate #485–#488 in order | Review records and CI at each final head |
| 2 | Recover April 5 primary trading activity and SKDBL first trade | Date-matched exchange summary or executed contract plus stable security identity |
| 3 | Adjudicate September 3 and September 4 separately | Independent signed decisions with immutable evidence references |
| 4 | Recover March 6 and October 17 primary session controls | Authenticated daily activity and turnover reconciliation |
| 5 | Resolve pending security lifecycle identities | Dated primary records for listing, first trade and later boundaries |
| 6 | Wire approved rolling coverage into historical eligibility | Three- and five-year boundary tests and fail-closed integration |
| 7 | Reconcile invalid OHLCV and turnover exceptions | Field-level decisions with original rows and source hashes |
| 8 | Resolve Issue #5 repeated rows | Endpoints joined to accepted session evidence, with unresolved rows retained |
| 9 | Verify broker evidence and controls | Effective-dated identity links, source rights and contract/share/NPR totals |
| 10 | Integrate the private portfolio foundation under #85 | Dependency-ordered review, owner-isolation and ledger regression tests |

Production recommendations and production backtesting remain gated.

## Latest whole-project live verification — 2026-11-28 (newest exact heads)

This section supersedes earlier PR-head and workflow statements below where they differ. All ten active issue records and the listed active/secondary PRs were re-fetched. No submitted GitHub review/approval was present on the PRs listed here.

### Priority 5 execution refresh
- **Issue #5 / PR #198:** current PR head `c3d50e050c6729766403737ce68e0ac98f1b7690`, open/draft/mergeable. Exact-head workflows all pass: candidate audit `46065706773`, session join `46065706796`, backend contract `46065706743`, backend tests `46065706872`. Latest artifact `15231005676` is present and not expired; ZIP SHA-256 `a6173b021416da7543ea58bed75bf0fd37f5d6dfe1d1bc5ffd47001b1f29f555`. Downloaded CSV: 196,784 rows / 22 columns; CSV SHA-256 unchanged at `a343c1a4c87fb305415b0ce2b62427753250152e74d69dcb0558b13153cbef1`; four partitions unchanged (194 adjacent project sessions; 176 omitted project-session rows; 15,559 closure-overlap pairs; 180,855 pairs with at least one unlisted date). The explicit-closure partition was endpoint-triaged in Issue #5 comment 7228311263 and all 17 endpoint dates were matched to official NEPSE 2026 holiday descriptions and the pinned API-response hash in comment 7228332923; the latest exact-head reproduction is recorded in comment 7228327545. All pairs remain review-only pending row-level evidence and independent review.
- **Issue #4 / PR #179:** current head `64c89570521f89b0f36d20ac13e1f66834541c6d`; ledger/backend/contract all pass (runs `46065613900`, `46065613854`, `46065613859`). Open/draft/mergeable; no submitted review. HRL 2026-11-19 remains quarantined unresolved; 1,331 invalid rows remain quarantined.
- **Issue #20 / PR #177:** current head `86ad9200aa1a427bab3d03b2e25ddb8381ee81ea`; backend and contract pass (`45985035911`, `45985036013`). Open/draft, mergeable=false, no submitted review. The primary 616-date calendar and per-instrument lifecycle/120-session evidence remain incomplete.
- **Issue #90 / PR #196:** current head `2c913c45835bada4b11f297d2e1dbc883ab78c31`; broker capture regression/backend/contract pass (`46040600783`, `46040600780`, `46040600691`). Open/draft/mergeable, no review. Written source rights and authorized capture remain hard gates.
- **Issue #106 / PR #216:** current head `c5f1be4b8241475cc35982051437a97666a7d3e1`; backend and contract pass (`46046656739`, `46046656786`). Open/draft, mergeable=false, no review. Research-only; rights, effective-dated sector mapping and verified session/price inputs remain open.

### Remaining project active/secondary items
- **Issue #134:** still open; candidate index graph/history routes documented, but no reproducible authorized first-party historical payload/schema or verified coverage.
- **Issue #146:** still open; official NEPSE classification PDF remains historical class evidence only, not an effective-dated sector-membership registry.
- **Issue #6:** still open; 281 active-equity current snapshot and coverage evidence remain the working basis; lifecycle and rights boundaries unchanged.
- **Issue #85:** PR #194 head `b086b87b7d672e318e55c915eed511dd0159e0b5` passes portfolio-slice/backend/contract (runs `46046696993`, `46046697027`, `46046697097`); PR #219 head `eb382425c52b96fe0138ab5ee5d225d73c5e47c8` has focused slice test pass but backend and contract fail (`46040258614`, `46040258676`). Both open/draft, no review.
- **Issue #86:** PR #203 head `755a5cee80ef8c0851be8d1a1882a93f2ed64838`; backend passes (`46004961230`); open/draft, no review. Web/mobile parity, security/legal and operations gates remain.
- **PR #143:** open, no longer draft, current head `e6313969e67201937df0720714bee70ce08a62bf`; backend and contract fail (`46005642706`, `46005642852`). Do not accept finality gate.
- **PR #190:** open/draft, current head `90d1239fc9d716eb8211302674b5e917060b439d`; holiday ledger/backend/contract pass (`46063683199`, `46063683201`, `46063683216`); primary circulars and independent review remain.
- **PR #233:** open/draft, current head `cca72bb96a33402b307451f6e4be112fc507c7b5`; backend passes (`46047709350`); 225/616 positive-activity overlap evidence remains corroborative only, 391 outside the rolling capture remain unknown.

No PR in this refresh has a submitted GitHub approval. Green CI means only code/tests passed at the exact recorded SHA; it is not independent acceptance or permission to promote data. No source OHLCV mutation, forward-fill, canonical/training admission, production broker signal, historical backtest promotion or AI recommendation enablement is authorized.

## Latest Issue #5 execution — explicit-closure endpoint triage (2026-11-28)

After the previous full-artifact verification, the 15,559 explicit-closure candidate-pair partition was re-opened and endpoint-classified:
- 15,559 unique pairs contain at least one explicit closure endpoint.
- 18,186 closure-endpoint incidences across 17 distinct dates (all pinned as `verified_closed`); 399 distinct symbols across the two source repositories.
- 2,627 pairs have both endpoints explicitly closed; 12,932 have exactly one closed endpoint.
- Previous-endpoint status cross-tab: 7,160 closed, 6,487 project-accepted-open, 1,912 unlisted. Current-endpoint status: 11,026 closed, 4,533 unlisted.
- Date incidence counts (not unique pair counts): 2026-01-11 632; 2026-01-15 1,232; 2026-01-19 646; 2026-01-30 1,224; 2026-02-15 646; 2026-02-18 1,360; 2026-02-19 1,360; 2026-03-04 1,268; 2026-03-05 1,268; 2026-03-06 1,268; 2026-03-08 634; 2026-03-18 651; 2026-03-27 1,314; 2026-04-14 657; 2026-05-01 1,310; 2026-05-28 1,358; 2026-05-29 1,358.
- Issue #5 comment [7228311263](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/5#issuecomment-7228311263) records the breakdown and boundaries.

This is triage only, not final disposition: closure on one endpoint does not prove carry-forward, and both-closed pairs remain unresolved as to exact source-row behavior. The 180,855 unlisted-calendar pairs remain unknown. No raw OHLCV edits, weekday inference, forward-fill or promotion. Next execution step is per-date/per-symbol source activity review for the 17 closure dates, then separate unlisted-date batches.

> **2026-11-26 owner decision — current-universe merger identity:** Use the 2026-11-25 current snapshot IDs for surviving successor equities; former merger/acquisition tickers are retired aliases and excluded from current scans. Seven successor mappings are recorded in [the current-universe successor ID policy](CURRENT_UNIVERSE_SUCCESSOR_ID_POLICY_2026-11-26.md): SLBSL/2804, NMLBBL/396, MATRI/694, SMATA/2761, SMPDA/2896, GBLBS/583 and PFL/236. Historical predecessor IDs and validity intervals are **not required for current-universe scanning**; they remain unresolved only for historical research. This does not authorize price-history splicing, cross-boundary indicators/backtests, or training. All other data-integrity, calendar, provenance, licensing and CI gates remain unchanged.

# NEPSE AI — Master Progress, Evidence and Roadmap Register
**Report date:** 2026-11-25  

## Latest execution refresh — 2026-11-28 (after Priority-5 recheck)

This refresh supersedes earlier status lines below where they conflict. All statuses were re-fetched from GitHub during this work session.

### Current ten active issues

| Priority | Issue | Verified state after this refresh |
|---:|---|---|
| 1 | [#5 repeated-OHLCV session join](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/5) | PR #198 head `fc4e7b1fd689769c2efd99b81251264807e4dc0f`; exact-head session join, backend and contract workflows pass. Full 196,784-row artifact `15230486904` is confirmed present and was downloaded/inspected. ZIP SHA-256 `85a0b5750ab1b772aab12f4e55861106106ca76f9c49263c8c45bb6cfd3d8157`; CSV SHA-256 `a343c1a4c87fb305415b0ce2b62427753250152e74d69cdbb0558b13153cbef1`. Mechanical integrity complete; independent row-level dispositions remain open. |
| 2 | [#4 OHLCV exception ledger](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/4) | PR #179 head `64c89570521f89b0f36d20ac13e1f66834541c6d`; ledger, backend and contract workflows pass (`46065613900`, `46065613854`, `46065613859`). Artifact `15230269033` independently inspected: 1,339 JSON/CSV rows, matching unique IDs, zero field mismatches; ZIP SHA-256 `c93ead6a5c6e605d7dbc0011e937e699a7bbae58ab692990076f09f207ef3685`. Five user-authoritative July keys + two field-scoped NEPSE keys are resolved within their stated scope; HRL 2026-11-19 remains unresolved with project 483.00/483.90 and observed 480.00 lows preserved side by side. No independent PR review. |
| 3 | [#20 historical continuity/eligibility](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/20) | PR #177 head `86ad9200aa1a427bab3d03b2e25ddb8381ee81ea`; backend and contract runs `45985035911` and `45985036013` pass. PR remains draft, mergeable=false and unreviewed. PR #175 current head `7023664296fa3e9fa920c6cd94452c0408ea3eee` has no exact-head workflow runs; earlier success cited in its body is on a different SHA. Primary 616-date calendar and per-instrument evidence remain incomplete. |
| 4 | [#90 broker ingestion](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/90) | PR #196 head `2c913c45835bada4b11f297d2e1dbc883ab78c31`; capture regression, backend and contract workflows pass (`46040600783`, `46040600780`, `46040600691`). Draft/unmerged/unreviewed. Written NEPSE source permission and authorized real capture remain blocking. |
| 5 | [#106 broker price-volume context](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/106) | PR #216 head `c5f1be4b8241475cc35982051437a97666a7d3e1`; backend and contract workflows pass (`46046656739`, `46046656786`). Draft/unmerged/unreviewed; descriptive research-only. Rights, complete session evidence, effective-dated sector mapping and independent replay remain open. |
| 6 | [#134 historical index endpoint](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/134) | Candidate routes and official datewise-index page schema documented; no reproducible authorized first-party historical response/schema or verified coverage. No index promotion. |
| 7 | [#146 sector membership](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/146) | New official NEPSE-hosted eight-page classification PDF found for end of Poush 2080 (2024-02-15): 271 listed-company class rows (A 31, B 35, G 70, Z 135). It is historical class evidence, not sector membership or a current/effective-dated registry. Original bytes/hash still need repository preservation; no sector promotion. |
| 8 | [#6 active equity universe](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/6) | Current 281-symbol snapshot and observed coverage audit remain the current basis. Historical identity/lifecycle, complete rights and per-security eligibility remain separate; supplementary mutual-fund/debenture count checks are not equity-scope blockers. |
| 9 | [#85 Portfolio Intelligence](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/85) | PR #194 head `b086b87b7d672e318e55c915eed511dd0159e0b5`: portfolio slice A, backend, contract all pass (3/3), draft/unreviewed. PR #219 head `eb382425c52b96fe0138ab5ee5d225d73c5e47c8`: focused slice test passes; backend and contract fail (2 failures), draft/unreviewed. |
| 10 | [#86 product roadmap/privacy](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/86) | PR #203 head `755a5cee80ef8c0851be8d1a1882a93f2ed64838`; backend workflow passes. Draft/unreviewed; web/mobile parity, full security/legal review and operational readiness remain. |

### Secondary open PR recheck

- PR #143 market-summary finality gate: current head `e6313969e67201937df0720714bee70ce08a62bf`; backend and contract workflows fail. Do not treat finality gate as accepted.
- PR #190 holiday closure-candidate ledger: current head `90d1239fc9d716eb8211302674b5e917060b439d`; ledger, backend and contract workflows pass. Still draft/unreviewed; original 2022/2026 schedule circulars and complete primary session evidence remain.
- PR #233 official positive-activity overlap: current head `cca72bb96a33402b307451f6e4be112fc507c7b5`; backend workflow passes. It supports 225/616 positive-activity matches in the rolling capture; 391 outside that capture remain unknown.
- PR #177/#179, #190, #198, #196, #216, #194, #219 and #203 have no submitted GitHub approvals in the live review queries. Passing CI is not independent acceptance.

### Next five active execution priorities (unchanged order)

1. **#5:** independently disposition 196,784 candidates; review explicit closure, unlisted-calendar, omitted-session and data-quality partitions. Do not equate identical candles with carry-forward.
2. **#4:** keep 1,331 invalid rows quarantined; retain HRL discrepancy; obtain independent review and dependency-safe integration of PR #179.
3. **#20:** verify first-party session dates and per-instrument lifecycle/120-traded-session evidence; complete costs, liquidity, T+2 and out-of-sample gates.
4. **#90:** obtain written source permission and an authorized real capture before any broker ingestion/admission.
5. **#106:** complete source-rights, effective-dated sector mapping, verified OHLCV/session inputs and independent replay before broker-price confluence or scanner use.

No raw OHLCV edits, forward-fills, canonical/training admissions, production broker signals, historical backtest promotions or AI recommendation enablement are authorized by this refresh.
 
## Latest live recheck — 2026-11-28

This section supersedes earlier status statements below where they conflict. It records a live GitHub recheck and the latest exact-head workflow evidence; historical audit facts below remain preserved.

### Current open issue register (10 active issues)

| Priority | Issue | Latest verified state |
|---:|---|---|
| 1 | [#5 repeated-OHLCV session join](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/5) | Full 196,784-row enriched candidate artifact generated and mechanically validated. PR #198 exact head `fc4e7b1fd689769c2efd99b81251264807e4dc0f`: archive extraction, session-join, backend and contract workflows all passed. Artifact/run details below. Row-level dispositions remain incomplete. |
| 2 | [#4 OHLCV exception ledger](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/4) | Ledger artifact integrity verified; 1,331 structurally invalid rows remain quarantined. Seven conflict keys verified within documented/user-approved scope; HRL 2026-11-19 low discrepancy retained as user-authoritative project value vs observed NPR 480.00 source value. Independent review of PR #179 still absent. |
| 3 | [#20 historical continuity/eligibility](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/20) | PR #177 exact head `86ad9200aa1a427bab3d03b2e25ddb8381ee81ea`; backend and contract workflows passed. The actual 616-date calendar, per-instrument lifecycle/session evidence and independent validation are not complete. |
| 4 | [#90 broker ingestion](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/90) | PR #196 exact head `2c913c45835bada4b11f297d2e1dbc883ab78c31`; backend, contract and broker raw-capture regression workflows passed. Written source rights, authorized live captures and production admission remain blocked. |
| 5 | [#106 broker price-volume context](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/106) | PR #216 exact head `c5f1be4b8241475cc35982051437a97666a7d3e1`; backend and contract workflows passed. Source rights, verified complete price/session context and effective-dated sector membership remain prerequisites. |
| 6 | [#134 historical index endpoint](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/134) | Candidate routes documented; official first-party historical payload/schema and reproducible capture remain missing. |
| 7 | [#146 sector membership](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/146) | Structural validator prerequisite complete in merged PR #139; official effective-dated membership evidence remains missing. |
| 8 | [#6 active equity universe](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/6) | Current snapshot and observed coverage audit support 281 active equity symbols; historical identity/lifecycle eligibility and full source rights remain separate. The 47 mutual-fund and historical alias work is supplementary, not an equity-scope blocker. |
| 9 | [#85 Portfolio Intelligence](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/85) | PR #194 Slice A exact head `b086b87b7d672e318e55c915eed511dd0159e0b5` passed 3/3 workflows. PR #219 Slice A2 focused test passed but broad backend and contract workflows failed on the shared evaluator dependency. |
| 10 | [#86 product roadmap/privacy](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/86) | PR #203 backend workflow passed; cross-platform UI/API parity, security/legal review and operational readiness remain. |

### Issue #5 — latest artifact verification

- Workflow [46064698147](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/46064698147), exact head `fc4e7b1fd689769c2efd99b81251264807e4dc0f`, completed successfully.
- Artifact ID `15230486904`, 4,903,465 bytes; ZIP SHA-256 `85a0b5750ab1b772aab12f4e55861106106ca76f9c49263c8c45bb6cfd3d8157`.
- CSV contains 196,784 rows and 22 columns; CSV SHA-256 `a343c1a4c87fb305415b0ce2b62427753250152e74d69cdbb0558b13153cbef1`. All candidate keys unique; zero duplicate keys.
- Source counts: SMC 94,543; History Starter 102,241. Baseline-comparable 196,542; 240 date-gap/unparseable; two invalid-OHLC-bound repeated signatures.
- Calendar: 3,671 rows (3,630 `project_accepted_open`, 40 `verified_closed`, one `verified_exceptional_closed`); SHA-256 `fd02700706be90524540bf06386376a5adecbe2c2f8e0e2db509a425944b93e5`.
- Pair classifications: 194 adjacent project sessions; 176 pairs with intervening project sessions omitted from source rows; 15,559 pairs containing an explicit closure endpoint; 180,855 pairs with one or both dates not listed in the project calendar.
- The 180,855 unlisted pairs are unresolved, not proof of valid/invalid sessions. The 15,559 closure-pair label means at least one endpoint is explicitly closed; it does not alone prove carry-forward. All 196,784 candidates remain review-only. No source OHLCV was changed or promoted.

### Other exact-head CI and merge recheck

- PR #190 holiday ledger: head `90d1239fc9d716eb8211302674b5e917060b439d`; dedicated ledger, backend and contract workflows passed (3/3).
- PR #179 exception ledger: head `6473dfbd54a07b285405298daa2694aca6cdc543`; ledger, backend and contract workflows passed (3/3); no submitted PR review.
- PR #182 broker dashboard adapter: backend and contract workflows passed; source rights/registry gates remain.
- PR #185 IDPAT-3: backend and contract workflows failed because shared historical evaluator dependency is absent from its stacked base.
- PR #202 shared evaluator dependency: open/draft; no workflow runs on checked head; reconcile its divergence with main before dependent integration.
- PR #203 privacy/threat model: backend workflow passed; frontend/security/legal gates remain.
- PR #214 point-in-time feature series and PR #215 IDPAT feature gates: backend and contract workflows passed on checked heads.
- PR #219 portfolio Slice A2: focused test passed; broad backend and contract workflows failed on shared evaluator import.
- PR #194 portfolio Slice A: all three workflows passed.
- PR #222 risk dashboard/walk-forward diagnostics: merged. PRs #220 and #221 are closed duplicates; do not repeat.
- No PR was merged during this recheck. Open/draft review boundaries remain.

### Next five active execution priorities

1. **#5:** independently disposition the 196,784 rows. Separate explicit closures, unlisted dates, duplicate-date/out-of-order/missing-row conditions and invalid OHLC. Do not infer a session or repair a candle from adjacency alone.
2. **#4:** preserve all 1,331 invalid rows in quarantine; retain the HRL user-authoritative-vs-source-observation conflict; obtain independent review of PR #179 and reconcile the row-level ledger with the resolution package.
3. **#20:** recover the actual 616-date calendar if possible; build per-instrument 120-session evidence, identity/lifecycle and corporate-action boundaries; validate warmup, costs, T+2, liquidity and out-of-sample rules.
4. **#90:** obtain explicit written source permission and authorized capture evidence; only then validate real capture identity, parser output and session completeness.
5. **#106:** resolve source rights, verified complete OHLCV/session inputs and effective-dated sector membership before any broker-price confluence or scanner admission.

**Preservation rules remain:** no merges without authorization; no raw OHLCV mutation, forward-fill, canonical/training promotion or production signal admission from provisional/quarantined evidence. Green CI validates code/tests at the stated head only; it does not establish missing market-data evidence or rights.

**Project:** NEPSE AI / broker-and-stock footprint intelligence  
**Maintained in:** `jaljala044/nepse-elite-ai-scanner-pro`  
**Status:** Active engineering and data-evidence preparation; canonical data promotion is blocked.

> This register is the durable project progress record. Update it after each substantive work session. A planned task is not complete until its evidence, artifact, tests and commit are recorded. Do not represent scheduled automation as continuous background execution.

## 1. Executive status

The project has progressed through foundational data-integrity audits, security improvements, repeat-row extraction, exception-ledger design and initial instrument-universe research. The latest full repeated-adjacent-OHLCV extraction succeeded on both pinned historical archives and its baseline-count discrepancy has been explained exactly.

**No historical OHLCV or floorsheet archive has been approved as canonical/training data.** Important blockers remain: primary-source exchange-session evidence, verified instrument membership, unresolved invalid OHLCV and cross-source conflicts, floorsheet source coverage/provenance, rights to use/redistribute source data, and point-in-time availability.

### Scope and priorities agreed with project owner

- Current project universe target: **281 equities + 47 mutual funds**.
- Exclude non-convertible debentures, suspended instruments and delisted instruments from the active universe output, while retaining historical lifecycle records for point-in-time research.
- Version 1 priority: **120 trading days**, with a one-year collection target where feasible.
- Later version: seek **2–3 years** of historical coverage.
- Required intelligence: market-wide and stock-level footprints, recurring participation/accumulation/distribution behaviour, broker activity, historical-episode matching, scenario estimates with evidence and calibrated confidence.
- Enforce strict point-in-time/no-lookahead rules, source provenance, timestamps, corporate-action awareness and explicit uncertainty.
- Never fabricate missing records, session dates, broker identity, instrument membership, or data rights.

## 2. Achievement register

### A. Session-weekday helper — completed, tested

Repository: `jaljala044/nepse-smc-data`

- Corrected historical weekday candidate regimes in `nepse_session_date.py`:
  - Through 2022-05-14: Sunday–Thursday candidates.
  - 2022-05-15 through 2022-06-14: Monday–Friday candidates.
  - 2022-06-15 through 2022-09-16: Sunday–Friday candidates.
  - 2022-09-17 through 2026-04-05: Sunday–Thursday candidates.
  - From 2026-04-06: Monday–Friday candidates.
- Helper documentation explicitly warns that weekday candidates do not prove a session occurred; exchange holidays, closures and exceptional sessions need separate evidence.
- Helper correction commit: [b73f8a5](https://github.com/jaljala044/nepse-smc-data/commit/b73f8a5e09821f4722dc83790e75dfc052f432eb).
- Added six unit tests and workflow. Corrected the boundary test after the first run exposed that 2022-09-16 was still a Friday candidate.
- Successful workflow: [run 45492038013](https://github.com/jaljala044/nepse-smc-data/actions/runs/45492038013).
- Work log: `NEPSE_SESSION_WEEKDAY_FIX_2026-11-25.md`, commit `a55a9097375782d0a982f1f94a881f0a4e036698`.

**Remaining:** build a date-level primary-evidence calendar; do not use this weekday helper as an authoritative calendar.

### B. Floorsheet fetcher transport security — code change complete; live production status unverified

Repository: `jaljala044/nepse-automation`

- Changed TLS verification from disabled to enabled in `fetch_floorsheet.py`. TLS failure should fail closed, not disable certificate checks.
- Changed date handling to Nepal local time (UTC+05:45) rather than the runner's local date.
- Security fix commit: [9dda76f](https://github.com/jaljala044/nepse-automation/commit/9dda76f46e9fd3dc199c7062af68a0029a23306a).
- Review record commit: `c42702731b460eb47746accee893648e7e4da761`.

**Not production-ready:** current script clears the existing worksheet before upload; no immutable raw API response/hash; actual exchange session date not verified from response metadata/primary source; no confirmed live NEPSE or Google Sheets execution; dependency pinning and full tests remain outstanding. Never claim a live successful fetch based on this code change.

### C. Floorsheet archive coverage and cross-source audit — analysis complete; canonical promotion blocked

Repository: `jaljala044/nepse-automation`

Reviewed:
- `data/reports/floorsheet-window-cross-source-comparison.json`
- `data/reports/socrateai-floorsheet-window-audit.json`
- `data/reports/urek-floorsheet-window-audit.json`
- `data/reports/socrateai-floorsheet-window.json`
- `data/reports/urek-floorsheet-window.json`
- `data/reference/nepse_observed_index_dates_2026-05-18_2026-11-24.csv`

Findings:
- SocrateAI: 120/120 observed-index candidate dates acquired; 373,773,838 bytes; zero download errors.
- Urek: 70/120 candidate dates acquired; 50 missing; 3,862,849 rows; quantity 755,991,047; amount NPR 315,580,133,330.96; no invalid-day or file errors.
- 70 shared dates; 3,862,849 shared contracts; zero shared-field mismatches; zero duplicate contracts in either source on shared dates; zero audit errors.
- Matching shared rows do not prove independent source lineage. Independent provenance is not established; no canonical promotion approved.
- SocrateAI audit companion file `data/reports/socrateai-floorsheet-window-audit.json` is zero bytes/empty despite another archive report marking acquisition complete.
- Both publishers declare MIT licenses, but upstream data lineage/rights are not independently verified.
- Urek missing dates are not proof of exchange holidays or closures.
- All 120 observed-index reference dates are marked `calendar_verified_status=not_verified_primary_exchange_evidence_missing`.
- Index anomalies quarantined for investigation: 2026-06-01 duplicate rows; 2026-07-03 high below OHLC; 2026-07-07 conflicting duplicate rows.

Issue: [nepse-automation #2](https://github.com/jaljala044/nepse-automation/issues/2) records the source coverage, missing dates, calendar and provenance acceptance gates.

### D. Historical OHLCV audit — completed; integrity gate FAIL

Repository: `jaljala044/nepse-elite-ai-scanner-pro`

Workflow evidence: [OHLCV audit run 45397942163](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45397942163).

Pinned source commits:
- `nepse-smc-data`: `937cfcf93d78dfcf28a9f09bb13291447988157b`; tree `5b4f7593523b92fe81b6cd3cb09584b256760314`.
- `nepse-history-starter`: `b60728d39f34e0f9e428675d817fd52ed2784da6`; tree `a0cff911b0eb3610b935f6c93b63ddeb971ea283`.

Each repository had 525 ticker OHLCV files audited (1,050 files total):
| Measure | SMC | History Starter |
|---|---:|---:|
| Rows | 314,712 | 301,632 |
| Unique symbol/date keys | 313,381 | 301,632 |
| Invalid OHLC rows | 1,331 | 0 |
| Duplicate dates within ticker | 0 | 0 |
| Out-of-order transitions | 0 | 0 |
| Baseline repeated adjacent calendar-row flags | 94,421 | 102,121 |
| Download errors | 0 | 0 |

Across sources:
- 293,863 overlapping symbol/date keys.
- Eight differing overlapping records: API 2026-11-19; BGWT 2025-07-28; HRL 2026-11-19; MEHL 2025-07-28; RAWA 2025-07-28; RHGCL 2025-07-28 and 2026-11-19; ULHC 2025-07-28.
- 1,331 invalid OHLC rows in SMC: 796 high-bound violations and 535 low-bound violations.
- 25 ticker file blobs differ between repositories; blob inequality is not automatically a row-level conflict.
- SocrateAI unadjusted EOD cross-check reviewed 1,339 candidates across 995 dates; one external date was not published. It is secondary corroboration, not exchange-origin truth.

The audit proves the downloaded pinned files were parsed and these row-level findings were found. It does not prove all NEPSE sessions/instruments are represented, nor resolve corporate actions, source lineage, licensing, point-in-time availability or broker/floorsheet relationships.

### E. OHLCV exception ledger — generated and validated locally; not yet committed as ledger data

- Downloaded actual audit artifact ID `14921283424`, workflow run `45397942163`.
- Artifact SHA-256: `e1e5e8ac84e1d2ad273b605725c69614693a831117f96a6b8d7f5af2b4c81cb8`.
- Generated local files:
  - `/mnt/data/ohlcv_exception_ledger_2026-11-25.json` (~1.98 MB)
  - `/mnt/data/ohlcv_exception_ledger_2026-11-25.csv` (~1.09 MB)
- 1,339 unique exceptions: 1,331 invalid OHLC rows + 8 cross-source conflicts.
- All 1,339 dispositions `quarantined_unresolved`.
- JSON/CSV IDs and counts agree. Invalid rows retain source commit, path, file hash, CSV line and raw row. Conflicts retain both source versions; unknown source CSV line numbers are left null rather than guessed.
- Added `scripts/validate_ohlcv_exception_ledger.py`, regression tests and audit documentation in GitHub. Validator checks counts, IDs, unresolved dispositions and evidence fields.
- **Important:** actual 1.98 MB JSON and 1.09 MB CSV remain local files; they have not been committed to GitHub as ledger data. Do not say otherwise.

### F. Repeated adjacent OHLCV extraction — full archive success; counts reconciled

Repository: `jaljala044/nepse-elite-ai-scanner-pro`

- Added read-only extractor `scripts/extract_repeated_adjacent_ohlcv.py`, pinned-source workflow `.github/workflows/repeated-adjacent-ohlcv-audit.yml`, and unit tests.
- Fixed workflow YAML/test step and hardened handling of incomplete rows.
- Extractor now emits calendar-day gap, OHLC bounds validity, baseline eligibility and reason; incomplete rows break adjacency.
- Full pinned-source run [45532881509](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45532881509) succeeded.
- Enriched full pinned-source run [45533449785](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45533449785) succeeded; both source checkouts, tests, extraction and artifact upload passed.
- Enriched artifact ID `14985599288`; ZIP SHA-256 `4b8b7c27c642fee768eb3b031928e785a5ef296dc346b4d5c3b8212ba09def67`.
- Broad extraction: 196,784 review candidates (SMC 94,543; History Starter 102,241).
- Exact reconciliation:
  - Baseline-comparable: 196,542 (94,421 + 102,121).
  - Date-gap candidates: 240 (120 per source).
  - Additional repeated signature with invalid OHLC bounds: 2 (SMC only).
  - Thus 196,784 = 196,542 + 240 + 2.
- Every candidate remains `calendar_status_unverified_review_flag`; baseline-comparable means consecutive calendar dates and valid OHLC bounds, not verified exchange sessions.
- New extractor commit: [72eed3d](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/72eed3d0306ff8cf711d7416b06373721cc30cb4).
- Regression test commit: [136d376](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/136d376cafed8ca36a1fbf061befe2383a775f0b).
- Reconciliation report commit: [bf88999](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/bf88999690932de3ded86850acec0c0f6b8e3138).
- Enriched rerun report commit: [e9d512a](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/e9d512a2c4808ce5537811bf3db1f3120998e0cd).
- Issue [#5](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/5) updated with run, artifact, reconciliation and remaining gates.

### G. Active universe research — evidence gathered; manifest not verified

Issue [#6](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/issues/6); report `docs/ACTIVE_UNIVERSE_SOURCE_RESEARCH_2026-11-25.md`.

- Official NEPSE stock list search snapshot: 2026-10-15; official catalogue snapshot: 2026-09-24. Both are primary exchange pages, but accessible snapshots do not provide a complete, dated 2026-11-25 instrument-type/lifecycle registry.
- Secondary directories disagree: some show 47 mutual-fund schemes; Punji search snapshot shows 11 funds and 2 delisted/suspended. NEPSE Alpha has shown 284 actively traded stock entries.
- These counts may have different definitions; no forced reconciliation or invented symbol list.
- Need official NEPSE/SEBON registry export or reproducible official endpoint response with instrument IDs, symbols, names, instrument type, listing/trading status and effective dates; retain raw response/hash.

### H. Project tracking and automation

- Three earlier scheduled audits existed: footprint audit, build audit and historical data monitoring.
- A daily continuation task was created: “Continue NEPSE AI project work”, daily 9:00 AM Asia/Dubai starting 2026-11-26, with a prompt to inspect state, continue scoped work, preserve evidence, and report. One manual run was invoked. A later lookup returned 404, so current task state has not been re-verified; do not claim it is definitely active now.
- Scheduled execution is not continuous background work. This assistant does not run indefinitely between user turns.

## 3. Current hard blockers

1. No primary-source, date-by-date NEPSE session calendar with preserved raw evidence, hash, publication/effective date and exceptional-session handling.
2. No official dated instrument membership/lifecycle registry proving the exact 281 equities + 47 mutual funds.
3. 1,331 invalid OHLC rows and eight source conflicts remain unresolved/quarantined.
4. Repeated-row candidates not classified against verified sessions.
5. Floorsheet archive has 50 Urek candidate dates missing; independent provenance not established; empty companion audit file requires correction.
6. No final evidence of third-party source data licensing/redistribution permission.
7. Floorsheet fetcher not yet safe for unattended production because worksheet clearing is destructive and immutable raw capture/idempotency/tests are incomplete.
8. No complete end-to-end evidence yet for broker summary, corporate action, index, adjusted/unadjusted OHLCV, point-in-time availability or cross-domain reconciliation.
9. The actual exception ledger files remain local, not committed.
10. The 120-day / one-year target coverage by verified current universe is not yet demonstrated.

## 4. Current next five priorities (execution order)

### Priority 1 — Establish an authoritative NEPSE session calendar
- Find official NEPSE notices, exchange circulars, trading schedule changes, holiday/closure announcements and any official date/session endpoint.
- Treat government/NRB holiday lists as corroboration only; bank holidays do not prove NEPSE closure.
- Build a source register with exact URL, published date, effective interval, retrieved timestamp, raw body/file, SHA-256, authority level and affected dates.
- Preserve known weekday regime changes as candidate rules, not proof.
- Output: versioned date-level calendar with statuses `confirmed_open`, `confirmed_closed`, `exceptional_session`, `unverified`; no silent inference.
- Gate: every status backed by evidence; unresolved dates remain unverified.

### Priority 2 — Reconcile all 196,784 repeated-row candidates
- Download enriched artifact ID `14985599288`; independently validate JSON/CSV totals and hashes.
- Join previous/current dates to the verified session calendar.
- Separate consecutive exchange sessions, date gaps containing confirmed closed days, confirmed non-session observations, and unresolved cases.
- Never infer a missing session from a gap alone; inspect raw source and independent evidence.
- Output: row-level disposition and calendar evidence pointer. Do not mutate raw source.

### Priority 3 — Resolve the 1,339 OHLCV exception ledger and source conflicts
- Commit immutable JSON/CSV ledger files (or a compact reproducible artifact pipeline if repository size policy requires) with hashes and validator run.
- Investigate the 1,331 invalid rows and eight source conflicts against independently authorized primary/licensed evidence.
- Preserve original values and source versions; only record correction overlays with evidence and reviewer rationale.
- Keep unresolved rows excluded from canonical/training data.

### Priority 4 — Build the official 281-equity + 47-mutual-fund universe manifest
- Identify official NEPSE/SEBON registry or documented official API response.
- Preserve unmodified payload, hash, retrieval time and effective date.
- Normalize instrument ID, symbol, name, type, listing status, trading status, suspension/resumption/delisting dates.
- Reconcile exactly 281 + 47 against the project owner's defined scope; explain every inclusion/exclusion and keep historical lifecycle entities.
- Do not infer missing entries from secondary directories.

### Priority 5 — Re-run coverage and quality audits against the verified universe
- Re-run 120-day, one-year and available 2–3-year OHLCV coverage per active equity/fund.
- Re-run floorsheet contract/stock/date coverage; reconcile 50 missing Urek candidate dates.
- Add corporate actions, indices, broker summaries, point-in-time timestamps, source lineage and data-rights status.
- Produce per-symbol/per-date coverage matrix, gaps, duplicates, stale rows, adjusted/unadjusted lineage and source confidence.
- Keep canonical promotion blocked until all required gates pass.

## 5. Following five priorities (next wave after the above)

6. **Make floorsheet ingestion production-safe:** immutable raw response capture, SHA-256, request/response metadata, idempotent append/upsert, no destructive sheet clear, retry/backoff, TLS enforcement, session-date verification, schema checks and test fixtures.
7. **Reconcile broker identity and footprint data:** stable broker IDs, name changes, buy/sell sides, contract IDs, duplicate handling, missing broker observations, broker-to-stock/date aggregation, and source provenance.
8. **Build point-in-time feature store:** as-of timestamps, publication/availability timestamps, corporate-action-aware prices, symbol lifecycle joins, no future leakage, immutable raw-to-normalized lineage.
9. **Build explainable footprint features and historical episode retrieval:** market breadth, turnover, concentration, broker accumulation/distribution, participation shifts, volume/price structure, regime context, per-stock and market-wide patterns.
10. **Backtest and validate scenario engine:** walk-forward splits, leakage tests, baseline comparisons, calibration, uncertainty intervals, costs/slippage, robustness across regimes and instruments; no trading claims until out-of-sample evidence supports them.

## 6. Data governance and acceptance policy

- Raw source archives are immutable; never edit upstream CSVs in place.
- Every derived record must retain source repository, commit/version, path, file hash, original row/line, extraction time and transformation version.
- Distinguish source observation date, exchange trade date, publication timestamp, retrieval timestamp and model decision timestamp.
- Never use future information in a historical decision replay.
- Calendar and instrument status must be point-in-time effective, not overwritten by today's status.
- Independent sources must have independently established lineage; matching values alone do not establish independence.
- Licenses declared by a downstream publisher do not automatically establish upstream rights.
- No automatic repair, forward-fill, deletion or source winner selection.
- Keep unresolved exceptions outside canonical datasets and training labels.
- Every report should state counts, scope, pinned versions, known gaps, confidence and next acceptance tests.

## 7. Report maintenance protocol

For each future work session, append a dated entry containing:
1. Objective and priority.
2. Repositories/files/URLs/artifacts examined.
3. Exact commands/workflows or tests and result.
4. New findings with row counts and hashes.
5. Commits/issues/artifacts created or updated.
6. What is complete versus partial/unverified.
7. Remaining blockers and next action.

When asked for “all progress”, retrieve this register plus latest GitHub commits, issues, workflows and artifacts; report any differences between this document and live repository state. Never imply work continued between turns unless an automation run actually executed.


## 8. Work-session update — 2026-11-25 (after master register creation)

### Permanent reporting record created
- Master register: [NEPSE_AI_MASTER_PROGRESS_REGISTER_2026-11-25.md](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/blob/main/docs/NEPSE_AI_MASTER_PROGRESS_REGISTER_2026-11-25.md)
- Commit: `bca84ab9b2feb52319fbb931ceff32d9537f515a`.
- It consolidates prior project scope, achievements, exact audit counts, pinned source commits, artifacts, hashes, issues, limitations, hard blockers, current five priorities and following five priorities.
- Future sessions must append evidence-based dated entries and reconcile the report against live repository state when asked.

### Priority 1 research advanced — primary calendar still not acquired
- Created [NEPSE_SESSION_CALENDAR_SOURCE_RESEARCH_2026-11-25.md](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/blob/main/docs/NEPSE_SESSION_CALENDAR_SOURCE_RESEARCH_2026-11-25.md), commit `0a22328e340d6ed7b763bf4e56cea9fcfec7a816`.
- Located official NEPSE catalogue and stock-list pages, but accessible snapshots are not a dated date-level session calendar.
- Located a 2026-04-08 ShareSansar report that attributes Monday-Friday trading (including Friday) to a NEPSE Board meeting on 22 Chaitra 2082. This is secondary reporting of the exchange decision, not the original NEPSE circular.
- Located official NRB 2083 holiday list effective 2026-04-14 through 2027-04-13. It explicitly describes NRB office hours as Sunday-Thursday and Friday half-day. This demonstrates why bank/NRB holidays cannot be substituted for NEPSE exchange sessions; the reported NEPSE weekday schedule differs.
- Conclusion: historical weekday regimes remain candidate rules only. No complete primary-source NEPSE session calendar was obtained. Do not classify any repeated-row candidate as a non-session solely from these sources.

### Current priorities — status refresh
1. **Calendar evidence acquisition:** research/documentation advanced; original NEPSE circular and complete official session dates still missing.
2. **196,784 candidate reconciliation:** extractor and enriched artifact complete; calendar join/classification blocked by Priority 1.
3. **1,339 OHLCV exception ledger:** validator and local ledger exist; actual JSON/CSV still not committed; source adjudication unresolved.
4. **281 + 47 instrument manifest:** source research documented; official dated registry still missing.
5. **Coverage reruns:** blocked pending verified manifest and calendar; do not run final canonical coverage conclusions on guessed membership.

### Following five priorities
6. Production-safe floorsheet ingestion and immutable raw capture.
7. Broker identity/footprint reconciliation and aggregation.
8. Point-in-time feature store with strict as-of lineage.
9. Explainable market-wide and stock-level footprint features and historical episode retrieval.
10. Walk-forward/backtest/calibration/leakage and robustness validation.

### Reporting rule
When the project owner asks for all progress, retrieve this register and current GitHub evidence. The report is a record of verified work, not a claim that work ran continuously between messages.


## 9. Work-session update — additional source and artifact verification (2026-11-25)

### Calendar schedule-transition evidence strengthened (still secondary)
- Located [Ratopati, 2026-04-06](https://english.ratopati.com/story/57517/stock-trading-closed-on-saturday-and-sunday-open-on-friday) and [The Himalayan Times, 2026-04-08](https://thehimalayantimes.com/business/nepse-shifts-to-mondayfriday-trading-week). Both report a NEPSE Board decision to move to Monday-Friday effective 2026-04-06, with Friday replacing Sunday.
- This corroborates the ShareSansar report from 2026-04-08. The original NEPSE signed notice/circular still has not been retrieved; the weekly regime is strongly secondarily corroborated, not primary-document verified.
- Expanded calendar source record: [NEPSE_SESSION_CALENDAR_SOURCE_RESEARCH_2026-11-25.md](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/blob/main/docs/NEPSE_SESSION_CALENDAR_SOURCE_RESEARCH_2026-11-25.md), latest commit `3f01d932d392bfc9021930c44a48078e8e477d07`.

### Enriched repeated-row artifact downloaded and independently revalidated
- Artifact ID `14985599288`; downloaded ZIP SHA-256 `4b8b7c27c642fee768eb3b031928e785a5ef296dc346b4d5c3b8212ba09def67`, matching the GitHub artifact digest.
- CSV row count: 196,784; unique (repository, path, current CSV line) identities: 196,784; required evidence fields present for all records.
- Exact split: 196,542 baseline-metric eligible (calendar-day adjacency + valid OHLC bounds); 240 date-gap/unparseable; two repeated signatures with invalid OHLC bounds.
- All 196,784 remain review-only; no session classifications were assigned.
- This completes artifact integrity verification for Priority 2 input. The exchange-calendar join itself remains blocked by the missing primary date-level calendar.

### Priority state
1. Calendar: weekly schedule transition supported by three secondary reports; primary NEPSE circular and date-level holiday/open/closure archive still outstanding.
2. Repeated rows: full enriched artifact independently verified; calendar classification remains pending.
3. Exception ledger: still need to commit local 1,339-row JSON/CSV ledger or a reproducible artifact pipeline and resolve cases against authorized sources.
4. Active universe: still need dated primary registry and exact 281 + 47 symbol/ID reconciliation.
5. Coverage: still waiting for verified calendar and manifest before final coverage conclusions.

### Following five priorities unchanged
6. Production-safe immutable floorsheet ingestion.
7. Broker identity/footprint reconciliation.
8. Point-in-time feature store.
9. Explainable footprint features and historical episode retrieval.
10. Walk-forward scenario validation, leakage tests and calibration.


## 10. Work-session update — active-universe and exception-evidence acquisition (2026-11-25)

### Active-universe search extended
- Additional search did not locate a reproducible official NEPSE/SEBON endpoint response or downloadable registry containing stable security IDs, symbol, instrument type and lifecycle effective dates together.
- A broad third-party symbol page mixes equities, funds and debt-like symbols; symbol-only scraping is not safe for membership classification.
- Research update: [ACTIVE_UNIVERSE_SOURCE_RESEARCH_2026-11-25.md](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/blob/main/docs/ACTIVE_UNIVERSE_SOURCE_RESEARCH_2026-11-25.md), commit `51f67e5a74449c55f0e7180796061fa904440e3a`.
- Outcome: no manifest created; exact 281 + 47 remains a project scope target pending authoritative instrument registry evidence.

### Exception artifact re-acquired
- Re-downloaded OHLCV audit artifact ID `14921283424` to continue ledger work. Its ZIP contains the aggregate audit JSON and SocrateAI cross-check JSON. The artifacts expose all 1,331 invalid-row candidate values and eight cross-source conflicts, but do not themselves expose every original CSV line number in a directly reusable field.
- Do not invent missing row numbers. Ledger recreation must either retrieve original pinned ticker CSVs to recover exact source lines or preserve the line number as explicitly unavailable.
- Existing committed validator remains a useful gate, but ledger data files still need a controlled commit or reproducible immutable artifact workflow.

### Priority execution update
- Priority 1: calendar research documented; primary official circular and full date-level calendar still missing.
- Priority 2: enriched 196,784-row artifact downloaded, hash verified and all CSV rows independently counted; calendar join blocked.
- Priority 3: source audit artifact re-acquired; ledger recreation/commit and adjudication still open.
- Priority 4: additional official registry search completed without finding sufficient source; no manifest.
- Priority 5: remains blocked until verified date calendar and universe manifest exist.


## 11. Work-session update — priorities 6–10 engineering contracts (2026-11-25)

- Retrieved the live master register (blob SHA `a8dafdcae6897b9f147420f25eeb9a64c6717199`) and latest repository commit history before editing.
- Added [NEPSE_AI_ENGINEERING_CONTRACTS_PRIORITIES_6_TO_10.md](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/blob/main/docs/NEPSE_AI_ENGINEERING_CONTRACTS_PRIORITIES_6_TO_10.md). It defines immutable floorsheet capture and safe ingestion invariants; broker identity and aggregation models; point-in-time temporal fields and leakage barriers; explainable market/security footprint features and episode retrieval; and walk-forward scenario validation, baselines, calibration, costs and negative tests.
- The new document explicitly distinguishes engineering contracts from implemented/live capabilities. It does not claim production ingestion, broker mapping, feature store, predictive performance or deployment.
- Implementation sequencing is dependency-aware: Priority 6 capture/idempotency primitives first; Priority 7 broker registry and reconciliation; Priority 8 as-of store; Priority 9 explainable feature/episode layer; Priority 10 validation engine. Parallel synthetic fixtures are allowed, but real-data model activation remains blocked by unresolved session calendar, universe, provenance, rights and coverage.
- Next coding slice: implement and test Priority 6 immutable raw-envelope, hash, append-only persistence and idempotency against synthetic fixtures. Then implement broker identity tables and reconciliation fixtures. No live exchange endpoint has been activated.


## 12. Work-session update — Priority 6 implementation slice (2026-11-25)

### Implemented in repository
- Added `backend/app/raw_capture.py` (commit `090d65cbf8e8ed8412d8fcd2231f28cb40ecf14b`): standard-library raw-response envelope builder, timezone-aware UTC normalization, exact-byte SHA-256 and byte count, explicit session-evidence status validation, and immutable content-addressed persistence using atomic no-clobber file creation. It refuses payload/hash mismatch, path traversal components, and conflicting metadata for the same content hash; identical payload+manifest repeats are idempotent.
- Added `backend/tests/test_raw_capture.py` (commit `37d0544a3c785003a2cc9d5419afb6d750203580`): seven test cases cover exact bytes/hash, UTC conversion, naive timestamp rejection, evidence requirements for confirmed session statuses, idempotent persistence, hash mismatch and conflict non-overwrite.
- The code does not perform network requests and cannot disable/enable TLS. Its contract explicitly requires callers to supply redacted metadata and use a TLS-verifying HTTP client. It does not infer session dates or promote source data.

### Verification status and limits
- The existing `.github/workflows/backend-tests.yml` is configured to run unittest discovery on pushes to `main`, pull requests and manual dispatch. The connector's commit-associated workflow lookup returned no run for the test commit; therefore the seven tests are **authored but not yet confirmed executed**. Do not call this a passing CI result.
- No live NEPSE endpoint was called, no Google Sheet was modified, and no live ingestion was activated.
- Priorities 7–10 remain engineering contracts, not implemented features. Broker mapping, point-in-time feature generation, footprint signals and predictive validation are not yet live.

### Next implementation actions
1. Obtain an actual successful backend-tests workflow result; fix any failures before proceeding.
2. Add source/session/fetch metadata validation and captured-fixture integration tests around raw capture.
3. Implement broker source-ID/name history and explicit ambiguous/unmapped identity states.
4. Continue only with synthetic fixtures until primary session calendar, instrument registry, source lineage and rights gates are met.


## 13. Work-session update — five implementation slices across priorities 6–10 (2026-11-25)

### Implemented and committed
1. **Priority 6 — raw capture foundation:** `backend/app/raw_capture.py` and seven tests. Exact bytes, SHA-256, timezone-aware UTC timestamps, evidence-gated session status, immutable content-addressed persistence and idempotency. Backend workflow run [45534399726](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45534399726) completed **success** on commit `c62c6dd880d9617634e8e48437625557d691b4ef`.
2. **Priority 7 — broker identity primitives:** `backend/app/broker_identity.py` and seven tests. Source-specific code mapping, verified/ambiguous/unmapped/rejected states, evidence requirement for verified links, and side-specific aggregation that keeps unknown identities separate. Workflow runs [45534500188](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45534500188) and [45534504253](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45534504253) completed **success**.
3. **Priority 8 — point-in-time primitives:** `backend/app/point_in_time.py` and four tests. UTC-aware `available_at` cutoffs; missing availability timestamps excluded; future/late records excluded from historical snapshots. Workflow runs [45534531947](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45534531947) and [45534537413](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45534537413) completed **success**.
4. **Priority 9 — explainable feature primitives:** `backend/app/footprint_features.py` and four tests. Market breadth with explicit denominator/coverage, prior-only volume baseline, and broker participation that uses only verified broker mappings while exposing unknown share. Workflow runs [45534568441](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45534568441) and [45534571534](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45534571534) completed **success**.
5. **Priority 10 — scenario validation primitives:** `backend/app/scenario_validation.py` and five tests. Brier score, log loss, constant-prevalence baseline and expanding chronological walk-forward folds. Workflow runs [45534593982](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45534593982) and [45534599502](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45534599502) were still **in progress** at the time of this update; do not report them as passed until completed.

### Scope and interpretation limits
- These are dependency-free research primitives, not a production data pipeline or a trained prediction system.
- No live exchange API or Google Sheets were accessed. No production ingestion or trade execution was activated.
- Broker IDs are not authoritatively mapped; only caller-supplied links marked verified with evidence are accepted by the helper. Effective-dated broker registry persistence and exchange broker master source still need implementation.
- Point-in-time helper enforces availability cutoffs but does not yet provide a persistent versioned feature store, corporate-action engine, or as-of security master.
- Footprint features are descriptive; they do not infer accumulation/distribution intent or produce trading recommendations. Their inputs must be verified and point-in-time filtered upstream.
- Validation metrics are helper functions; no real forecast dataset, trained model, calibrated confidence, fees/slippage backtest or final holdout has been run.
- Primary NEPSE session calendar, dated official 281-equity + 47-mutual-fund manifest, source lineage/rights and historical coverage gates remain unresolved. No feature or model output is approved for canonical training or live decisions.

### Next implementation slice
- Check completion of the two scenario-validation workflow runs.
- Add integration-level tests linking raw capture to broker ingestion, point-in-time snapshots and feature generation using synthetic fixtures.
- Add effective-date-aware broker identity mapping and corporate-action/security-master as-of joins.
- Build a reproducible dataset/label contract and fold-level evaluation report before any model training.


## 14. Work-session update — next five engineering priorities / integration layer (2026-11-25)

### Implemented in GitHub
1. **Broker identity effective dating:** extended `BrokerIdentityLink` with inclusive `valid_from` / `valid_to`; historical resolution now accepts an explicit `as_of` date, excludes dated mappings when no as-of date is supplied, rejects reversed date ranges and returns ambiguous when multiple effective mappings overlap. Regression tests cover historical mapping changes, missing as-of, overlap and invalid ranges. Commits: [7930b01](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/7930b018fc7c56f6c8036f566f7b703f6d869d51), [f3105c3](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/f3105c396fd4f2606d58c68f532513db255a5510).
2. **Temporal security master and corporate actions:** added `backend/app/temporal_registry.py` with effective-dated security lifecycle resolution, conflicting-overlap ambiguity, evidence IDs, and corporate-action as-of filtering by `available_at` (not merely ex-date). Five tests cover lifecycle changes, ambiguity, invalid ranges, late announcements and timezone enforcement. Commits: [59e9782](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/59e9782baa096fe4f9c9de675c285f82fb384121), [40e2725](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/40e2725b6b35acdfdaa7ed640609854be5f1b550).
3. **Point-in-time feature integration:** added `backend/app/feature_pipeline.py` to apply availability-time filtering before market breadth, per-security descriptive features and broker participation are computed. Synthetic test proves a future OHLCV row is excluded before feature calculation. Commits: [ec1844b](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/ec1844b0b9349342c6f9f7c74bec1aec235e5f28), [1f06c96](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/1f06c96a0145756f8ee15f5a6ab46725b84e7c97).
4. **Walk-forward evaluation report:** added `backend/app/walk_forward_report.py`; expanding chronological folds now compute a prevalence benchmark from training outcomes only, rather than using test-fold prevalence. Tests cover fold chronology, insufficient history and invalid probabilities. Commits: [6fa7a3d](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/6fa7a3db4b398f43171bca27399791adf4f694c2), [b7b1e05](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/b7b1e0557c7ae52f0e3558b9108f1ce92367e1e9).
5. **Raw-capture path hardening:** corrected capture-key validation to reject Windows backslash path separators as well as slash traversal. Commit: [372b1f2](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/372b1f22ac3e3dd295fc6431e1b26bed26af8387).

### Verification and limitations
- Backend test workflows for all five implementation slices completed **success**: [broker effective-date resolver run 45534892339](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45534892339), [broker regression tests run 45534909202](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45534909202), [temporal registry run 45534860415](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45534860415), [temporal registry tests run 45534876865](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45534876865), [feature pipeline run 45534924428](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45534924428), [feature pipeline tests run 45534936077](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45534936077), [walk-forward report run 45534955301](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45534955301), [walk-forward report tests run 45534968600](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45534968600), and [raw-capture hardening run 45534978362](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45534978362).
- The changes are tested through committed synthetic unit tests, but no local execution or real NEPSE source ingestion is claimed here.
- Security-master and corporate-action records are data structures/lookups only; no authoritative NEPSE/SEBON/CDSC corporate-action feed or verified registry has been loaded.
- Feature outputs remain descriptive and depend on correctly sourced, point-in-time input rows. No accumulation/distribution intent classifier, trained model, calibration, trading signal or live decision engine is claimed.
- Walk-forward report is an evaluation scaffold; no verified real dataset or forecast series has been evaluated, and no predictive edge is established.
- Raw capture still does not fetch the network, manage TLS, verify actual exchange session dates, or prove data rights. Caller must use TLS verification and provide redacted metadata.

### Next acceptance gates
- Confirm backend CI completion and fix failures before declaring these slices green.
- Add full synthetic end-to-end capture → normalization → as-of registry → feature → fold evaluation test.
- Add source lineage, raw fixture hashes, and documented field contracts for floorsheet and OHLCV.
- Keep real-data activation blocked until primary session evidence, official dated 281-equity + 47-mutual-fund manifest, broker source identity, source rights and coverage are verified.


## 15. Work-session update — next five priorities, step-by-step implementation (2026-11-25)

### Step 1 — synthetic end-to-end capture → normalization → features
- Added `backend/app/capture_pipeline.py`: persists exact response bytes and manifest before parsing; validates a deliberately narrow JSON-array fixture schema; overwrites any untrusted row-level `available_at` with the capture receipt timestamp; then applies the point-in-time feature pipeline.
- Added `backend/tests/test_capture_pipeline.py`: verifies raw-byte preservation, normalized record counts, market breadth, unknown broker retention, post-decision receipt exclusion, untrusted availability override and unsupported record rejection.
- Both implementation and test workflows passed: [45535181860](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45535181860), [45535210716](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45535210716).

### Step 2 — floorsheet contract records and duplicate reconciliation
- Added `backend/app/floorsheet_contract.py`: typed contract schema, Decimal monetary/quantity values, payload hash and source-row lineage, positive-value checks, gross amount reconciliation, and conservative classification of unique / exact duplicate / conflicting duplicate rows.
- All duplicate rows are retained; no silent de-duplication occurs. Amount exceptions are separately flagged.
- Both implementation and test workflows passed: [45535249235](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45535249235), [45535268903](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45535268903).

### Step 3 — broker-name history and source-code reconciliation
- Extended `backend/app/broker_identity.py` with dated source-name observations and effective-dated canonical broker-name records.
- Exact normalized name matches return `candidate_requires_evidence`, never an automatically verified broker link. Multi-entity matches remain ambiguous; source name history is preserved chronologically.
- Both implementation and test workflows passed: [45535313914](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45535313914), [45535329707](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45535329707).

### Step 4 — versioned point-in-time feature snapshot with corporate-action joins
- Added `backend/app/versioned_feature_store.py`: versioned content-addressed snapshot hash, effective-dated security-master join, corporate-action availability-time join, and immutable/idempotent snapshot persistence.
- Corporate actions are attached as evidence context only; historical OHLCV is not adjusted. Ambiguous security identities block the join.
- Both implementation and test workflows passed: [45535357162](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45535357162), [45535376771](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45535376771).

### Step 5 — evaluation coverage, missingness and leakage diagnostics
- Added `backend/app/evaluation_diagnostics.py`: expected-date coverage, missing decision dates, duplicate-date exclusion, missing-label reporting, future-input and premature-label leakage flags, and chronological fold metrics.
- Training labels are included only when their `label_available_at` is earlier than the first test decision time. Duplicate forecast dates are not arbitrarily selected or averaged.
- Commits: implementation [d84709c](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/d84709c9669b5f82b53dc69abcd0801101724170), tests [df5b55e](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/df5b55e62824de2088799b4b6ba3d10ee6b7c00a).
- Both implementation and test workflows subsequently completed **success**: [45535424520](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45535424520), [45535439412](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45535439412).

### Overall boundaries
- All new integration fixtures are synthetic. No live NEPSE fetch, Google Sheets write, or historical ZIP ingestion occurred.
- The JSON capture parser is a narrow fixture contract, not yet a parser for actual NEPSE floorsheet CSV/XLS exports.
- Floorsheet amount = quantity × rate is treated as a configurable-tolerance consistency check, not as a guarantee that every source's amount convention is identical.
- Broker-name matching remains review-only; no official broker master has been reconciled.
- Versioned feature snapshots do not yet prove the completeness or authority of security/corporate-action inputs.
- No forecast model, predictive edge, or live signal has been validated on verified historical data.

### Next acceptance gates
1. Confirm Step 5 CI and address any failures.
2. Add parser adapters only after a real source sample and field-level provenance are available.
3. Connect canonical floorsheet contract records to effective-dated broker identity resolution without dropping unknown parties.
4. Add primary-source security master, exchange calendar, corporate-action and data-rights evidence before historical training.


## 16. Work-session update — next ten priorities (2026-11-25)

### Priority 1 — connect normalized contracts to effective-dated broker identity
- Added `backend/app/floorsheet_broker_join.py` and `backend/tests/test_floorsheet_broker_join.py`.
- Each normalized contract emits separate buyer/buy and seller/sell party observations. Broker resolution is evaluated on the contract trade date using the existing effective-dated identity links.
- Source broker code, source payload SHA-256, source row number, contract ID, side and identity evidence IDs are retained. Unmapped and ambiguous parties remain explicit; no contract rows are dropped.
- Commits: implementation [7ca572a](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/7ca572a97426aa3ba4c4960eceef13aaa2669b38), tests [b3a9cee](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/b3a9ceeeadac5b3784ac01c58426f28a6facd56c).

### Priority 2 — add a real-source adapter boundary without guessing source columns
- Added `backend/app/floorsheet_csv_adapter.py` and `backend/tests/test_floorsheet_csv_adapter.py`.
- Adapter requires an explicit reviewed mapping from normalized fields to exact CSV headers; no column-name inference is performed. It preserves exact payload SHA-256 and physical source row numbers, reports malformed rows, and fails closed for missing/duplicate headers.
- The mapping is deliberately marked `source_specific_mapping_verified=false`. No real NEPSE/Mero Lagani/SocrateAI/other publisher field mapping is claimed because a representative source export has not yet been supplied or verified.
- Commits: implementation [9158124](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/9158124b25af03fd666b164a68c1bd95a00dec96), tests [8a97f10](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/8a97f102f4bcdad4bd7031d27d9e525cad664cbc).

### Backend test execution gate
- Added `.github/workflows/backend-contract-tests.yml`, running Python 3.12 `unittest` discovery over the complete `backend/tests` suite on backend changes: [23808b0](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/23808b0f2b9f1a79173580d9b6fae82d7188ccd8).
- At register-update time, the GitHub combined-status endpoint returned no status entries for the new commits. Therefore these two slices are **committed, but CI execution is not yet independently confirmed**. Do not report them as passing until an Actions run is visible and successful.
- Tests are synthetic fixtures. The CSV adapter is not a verified real-source parser, and no historical floorsheet archive was parsed by it in this session.

### Remaining priorities in this ten-step sequence
3. Add explicit broker aggregation from joined contract-party rows, with exact Decimal totals and coverage denominators.
4. Define source provenance and rights metadata for every capture and normalized batch.
5. Add a source-to-canonical OHLCV row adapter with explicit mappings and exception retention.
6. Build a dated instrument-manifest import/validation gate for the required 281 equities and 47 mutual funds; do not manufacture membership.
7. Add exchange-session evidence ingestion and a verified/unknown session-state gate.
8. Add corporate-action source ingestion and evidence-backed adjustment policy, keeping raw prices immutable.
9. Add cross-source coverage and reconciliation reports for the 120-day / one-year priority window.
10. Add a real-data readiness gate that blocks model training until lineage, calendar, universe, broker identity, rights and quality thresholds are satisfied.


## 17. Remaining eight priorities — implementation record (2026-11-25)

### Priority 3 — exact broker aggregation and coverage
- Added `backend/app/broker_aggregation.py` and tests.
- Uses `Decimal` totals at trade-date/security/broker/side/identity-status grain. Unknown and ambiguous identity rows remain separate buckets.
- Reports party-observation, gross-amount and quantity denominators and verified/unresolved coverage. Duplicate source-payload/row/side lineage is rejected.
- Commits: [1a7e5f7](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/1a7e5f7ddc140af270debe09ed107076de0c6e47), [65cf790](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/65cf79097cfd8ff1f6a6199ebec123f59c78517e).

### Priority 4 — source provenance and rights metadata
- Added `backend/app/source_provenance.py` and tests.
- Records publisher/source identity, provenance class, capture method/time, actor, exact payload hash/bytes, rights state, attribution/redistribution declarations and evidence references.
- Unknown/review-required rights block rights clearance. Redistribution requires an explicit permission state and evidence ID. These declarations are not legal advice or an independent legal opinion.
- Commits: [4ac39d9](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/4ac39d9d68e725bb5ad191a2b68980e97df008e3), [3936bea](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/3936beac96f140a5f5b6d2f4a36c6e55ae6e3a89).

### Priority 5 — explicit-mapping OHLCV source adapter
- Added `backend/app/ohlcv_csv_adapter.py` and tests.
- Requires explicit source-header mapping; records source payload SHA-256, physical CSV line, raw mapped values and numeric values. Invalid OHLC bounds are retained as quarantined exceptions; malformed rows are retained in a rejection ledger.
- Source-specific mapping remains unverified, and no source archive was parsed in this step. The adapter does not promote data.
- Commits: [9b90d62](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/9b90d62a401eb2746e82b412b4cfde5ada7c841c), [3f759db](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/3f759db130f253b8519c3f60cac20479618c711c), input-row count correction [8e51cdf](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/8e51cdf09cf2efb252bac9b1518cad791a1ea187).

### Priority 6 — dated active-universe manifest gate
- Added `backend/app/instrument_manifest.py` and tests.
- Validates effective dates, stable IDs, unique active symbols/IDs, target counts (281 equities and 47 mutual funds), primary-source tier and source-record evidence. Suspended/delisted instruments are not counted as active; lifecycle rows are retained.
- An empty or incomplete manifest fails closed. This is a validator, not an official 328-instrument manifest; exact official membership is still unverified.
- Commits: [81f6de4](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/81f6de4c30bf8cb19fade3ac1a20f27aa4a90ac0), [8d9001f](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/8d9001fe0be13fd440c36ef6aaaa9d858bdea8fb).

### Priority 7 — point-in-time exchange-session evidence
- Added `backend/app/session_evidence.py` and tests.
- Resolves confirmed trading sessions, confirmed exchange closures and exceptional sessions only from evidence visible at the decision time and, by default, exchange/regulator primary tiers. Conflicts remain unknown.
- Missing evidence never means closed. Weekday regimes and banking holidays are not silently converted into confirmed NEPSE sessions.
- Commits: [549ab07](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/549ab0715c6240c4abe30f0a775e052f617978e4), [c095f8b](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/c095f8ba54821cfdd273525a552434f491357cb0).

### Priority 8 — corporate-action evidence and adjustment policy
- Added `backend/app/corporate_action_policy.py` and tests.
- Validates event identity, type, announcement/availability timestamps, status and positive Decimal factors. As-known selection excludes events not yet available at decision time.
- Adjustment eligibility is only a separate review decision; no raw price series is modified and no adjusted series is emitted.
- Commits: [eb2f880](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/eb2f880aab411100b584afab3d17b58dd2d6c32e), [37b7241](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/37b724175aa3e5996ab980c6d08a8161c8fc2187).

### Priority 9 — expected-session coverage and cross-source reconciliation
- Added `backend/app/historical_coverage.py` and tests.
- Computes source-by-source coverage against caller-supplied verified session dates and symbols, flags duplicate keys and differing overlapping close values, and reports union gaps.
- It does not infer exchange sessions from weekdays or select a canonical source. No 120-day/one-year real archive run is claimed.
- Commits: [6545c4c](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/6545c4c84b028a79c32939f93ea4292f433a70ff), [df7d54d](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/df7d54d9d7b7c9f5349a9b53680d74119279d82c).

### Priority 10 — fail-closed training readiness gate
- Added `backend/app/training_readiness.py` and tests.
- Requires explicit boolean evidence for universe, calendar, rights, lineage, OHLCV integrity, broker identity, point-in-time leakage, corporate-action review, historical coverage and holdout protocol. Configurable OHLCV and broker-identity coverage thresholds are enforced.
- Missing/false evidence blocks model training. The gate reports no model performance and does not claim the current project is training-ready.
- Commits: [44871a8](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/44871a8fbe249fff60a4ff77f480ce48b8f58519), [2b93b5c](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/2b93b5c29e4f6d90dc53d9c1abf12583af3be4dd).

### Verification status and blockers
- Backend CI workflow `.github/workflows/backend-contract-tests.yml` is configured to run the complete `backend/tests` unittest suite for backend changes.
- The GitHub status endpoint did not expose check/status entries for the commits at this update. Therefore the eight priorities above are **committed implementations with synthetic tests authored, but test execution is not yet independently verified**. Do not mark them CI-passing until an actual successful Actions run is confirmed.
- No real floorsheet or OHLCV publisher export was parsed. No official 281+47 instrument manifest or complete primary NEPSE session calendar has been ingested. Rights clearance and corporate-action completeness remain unverified. Historical archive coverage has not been re-run using verified session dates.
- Training readiness remains blocked; the gate is implemented but not passed with real evidence.


### Follow-up correctness refinements after Priority 10
- OHLCV adapter now permits zero traded volume while requiring positive OHLC prices; a zero-volume row may occur on a valid session and must not be rejected solely for that reason. Commits: [45da0e0](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/45da0e0b9859d2204c2cdb831e0d4c7defe69d3b), regression test [c4f2aef](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/c4f2aef3f0f0d5d991efdb27af9ec5401c49ca01).
- Historical reconciliation now labels a close-price difference as a cross-source conflict only when multiple distinct sources disagree; same-source duplicate rows remain in the duplicate review ledger. Commits: [727beca](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/727beca084f1b7711b245e6ba0200e8ef9c3f947), regression test [58f9424](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/58f94245225e06640171be38a699c4277553e16c).
- GitHub combined-status queries returned empty status lists for the latest test commits. CI is still **unconfirmed**, not passed. No local test execution is represented as having occurred.


## 18. Next five integration priorities — implementation record (2026-11-25)

### Priority 1 — end-to-end floorsheet CSV to broker footprint aggregation
- Added `backend/app/floorsheet_pipeline.py` and `backend/tests/test_floorsheet_pipeline.py`.
- Integrates explicit CSV header mapping, typed floorsheet contracts, duplicate/amount reconciliation, effective-dated broker resolution and exact Decimal broker aggregation.
- Only unique contracts without amount-reconciliation exceptions enter aggregates. All duplicates, conflicts and parser rejections remain in the audit output; unresolved broker parties remain in coverage denominators.
- Commits: [6433da1](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/6433da116527510ce88bac0ce9cf88db6cc3a2e3), [1e6376a](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/1e6376aa2235bda028d90b57b803abde94a9c7f7).

### Priority 2 — OHLCV ingestion joined to dated universe, exchange-session and point-in-time evidence
- Added `backend/app/ohlcv_evidence_pipeline.py` and `backend/tests/test_ohlcv_evidence_pipeline.py`.
- Each parsed row is joined to an effective-dated security identity, primary-source session evidence and explicit source-availability timestamp. Missing, ambiguous, future or unverified evidence quarantines the row.
- The output remains review-only and cannot be promoted to canonical data. A CSV file's current capture time is not treated as proof of historical availability.
- Commits: [53622e8](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/53622e8482a2b556f4b2be9647e476ccc6126c7d), [58a7886](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/58a788673858d053f813d290ceb373ba19d2b74c).

### Priority 3 — deterministic content-addressed audit bundle
- Added `backend/app/audit_bundle.py` and `backend/tests/test_audit_bundle.py`.
- Canonical JSON serialization supports Decimal/date/dataclass structures, hashes every named artifact and a manifest, and rejects non-finite/unsupported values.
- This creates reproducible audit evidence but is not itself a data-quality approval or file-persistence operation.
- Commits: [c0626e0](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/c0626e061647a435a70c6652d1be520763d3f821), [dc68932](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/dc6893289c814b0320856e37cf517f87b26b37e9).

### Priority 4 — project-level evidence assembly for the training gate
- Added `backend/app/data_readiness_evidence.py` and `backend/tests/test_data_readiness_evidence.py`.
- Derives training-gate booleans only from explicit upstream reports: dated universe, session evidence, rights/provenance, OHLCV integrity, broker identity policy, point-in-time leakage, corporate-action review, coverage and holdout protocol.
- Missing inputs fail closed. Synthetic complete-evidence tests demonstrate the gate contract only; they are not evidence that this project is currently ready.
- Commits: [ab2a1c2](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/ab2a1c2c74ed759daa2a50b34d8716c506749cbf), [2b5753c](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/2b5753c7d70c0e9b1568877d0130a6f1dfd66a02).

### Priority 5 — evidence-backed source adapter profiles
- Added `backend/app/source_adapter_profile.py` and `backend/tests/test_source_adapter_profile.py`.
- A profile binds a named source, schema version and explicit column mapping to an exact sample payload hash, header fingerprint, reviewer, review timestamp and evidence ID. Verification fails when the sample or header differs.
- No NEPSE, Mero Lagani or archive profile has been approved: no representative publisher export was available in this session.
- Commits: [d37ee81](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/d37ee816e18c8c3e1cf5b42e4b00f6ac6a9c539d), [859cc20](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/859cc20823e18e755463af95c118e777d0db6358).

### Verification and real-data status
- Backend test workflow is configured for pushes affecting `backend/**`. Combined commit-status queries for the five latest test commits returned empty status arrays; no successful Actions run or local test execution is claimed.
- All five additions currently have authored synthetic regression tests, but CI execution remains unverified.
- No real floorsheet/market-data file was available to validate a publisher mapping or run these pipelines against the historical archive.
- Canonical promotion and model training remain blocked pending real-source mappings, official instrument/session evidence, rights review, historical point-in-time availability, and verified quality reports.


## 19. Next five priorities — pipeline hardening and row conservation (2026-11-25)

### Priority 1 — source adapter profile validation
- Hardened `backend/app/source_adapter_profile.py`: non-blank normalized/source-header mappings, distinct source headers, and exact reviewed-sample header presence are required before a mapping can be marked verified.
- Added regression tests for missing mapped headers and duplicate mapping targets.
- Commits: [673f476](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/673f47677d1b3637fbe073c4119e096b728c4dc1), [e0fdf2e](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/e0fdf2e207e9ce0d2145002bbe3eba7ff6981fdc).

### Priority 2 — canonical audit serialization hardening
- Hardened `backend/app/audit_bundle.py`: rejects dictionary-key collisions after string normalization and non-finite Decimal values; deterministically orders heterogeneous set members.
- Added regression tests for ambiguous keys, Decimal NaN and deterministic mixed-type set serialization.
- Commits: [fe7ef0a](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/fe7ef0a95dfa75b1c1756b54cdc7b75f499d6dc0), [e7a295b](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/e7a295bec8561ae61e6a6e1509fb929ba1f289b7).

### Priority 3 — stricter OHLCV security and availability evidence
- Hardened `backend/app/ohlcv_evidence_pipeline.py`: requires a nonblank stable security-master ID, rejects non-string availability timestamps and handles malformed lifecycle date types conservatively.
- Added regression tests for missing security-master ID and parser-rejected date rows.
- Commits: [a2a086a](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/a2a086a3325c7facffef8321817321bfbf7be7be), [31d599b](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/31d599b5425a3056cb3ded8af675604488ae5f58).

### Priority 4 — preserve rejected OHLCV input rows and enforce row conservation
- The OHLCV evidence pipeline now returns parser-rejected rows rather than silently omitting them and asserts `input_rows = parsed_rows + rejected_rows`.
- Output explicitly reports parser rejection count and row-conservation status. This is an ingestion audit guarantee, not a claim that parsed rows are exchange-valid.
- Commit: [0194593](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/01945936009c853617d58865ac2326a7cb2b0f14).

### Priority 5 — training-evidence finite coverage and lineage checks
- Hardened `backend/app/data_readiness_evidence.py`: historical coverage must be finite and within [0.98, 1.0]; source lineage requires a valid SHA-256 payload hash, source record ID and provenance hash.
- Added tests that NaN, infinity, values above one and negative coverage fail closed.
- Commits: [eb6c9ec](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/eb6c9ec400e0163ba6841dcac4912418a0ee6a01), [87853fc](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/87853fcdcf1df4c2f2e49e48cb29a59547a0b3ba).

### Verification and limitations
- The backend contract workflow remains configured to run on pushes affecting `backend/**`; the latest four test commits were queried for combined status and returned empty status arrays. No green CI result is claimed.
- Tests are committed but have not been executed in this session. No real publisher CSV has been supplied, so source mappings and historical rows remain unverified.
- The OHLCV evidence pipeline remains review-only; canonical promotion and training remain blocked until official session/universe evidence, rights, source availability and full real-data integrity checks pass.

- Test-fixture correction: the OHLCV parser-rejection regression fixture now uses actual newline delimiters (rather than literal backslash-n bytes), commit [2db8436](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/2db84363a3fa4136e2843083e7e974fa332406b2). This correction is committed; CI execution remains unverified.


## 2026-11-25 continuation update — evidence and CI repair

### Completed in this work session

1. **Priority 1 calendar evidence advanced:** located and reviewed an official NEPSE-hosted market-session notice (NEPSE file API PDF: `https://www.nepalstock.com.np/api/nots/security/fetchFiles?fileLocation=santosh_thapa%2F2022-06-16%2Fmarket+session+notice_1655356331971.PDF`). It records the Board decision dated 2079/02/25 and the schedule effective Asar 1 (2022-06-16): Sunday–Thursday 11:00–15:00 and Friday 11:00–13:00. This supports the 2022 weekday candidate regime and Friday half-day sessions. It does not verify individual dates or holidays. Exact PDF bytes could not be downloaded into the working environment in this run; SHA-256 and immutable raw-copy capture remain outstanding. Research record updated in `docs/NEPSE_SESSION_CALENDAR_SOURCE_RESEARCH_2026-11-25.md`, commit `b4eb383ba7c249eac8df47bd0087f3008ad9ebc0`.
2. **Backend unit-test regression fixed:** latest backend CI had 278 tests with one failure because the positive training-readiness fixture omitted the required `provenance_sha256` evidence field. Added a valid 64-character fixture hash in `backend/tests/test_data_readiness_evidence.py`, commit `b04b3a66419666898b14b855bb5d76c41f68b34f`. The backend-tests workflow on that commit passed.
3. **Contract-test workflow dependency defect fixed:** the separate `.github/workflows/backend-contract-tests.yml` ran the full backend suite without installing `backend/requirements.txt`, causing import errors for `httpx` and `duckdb` (and related dependencies). Added the dependency-install step, commit `d287cd3fd36a726e292bc86dd198e1f6ed5e881d`. CI reruns `45538843851` and `45538843708` were in progress at the time of this entry; do not call them passed until results are checked.

### Current evidence state / blockers

- Calendar remains incomplete: the 2022 regime now has an official schedule notice; date-level closures and exceptional sessions still need evidence. The April 2026 Monday–Friday change is still supported by secondary reports in the captured research, not an original NEPSE circular.
- Repeated-row candidates remain review-only; no verified session calendar exists yet to classify the 196,784 candidates.
- 1,331 invalid OHLC rows and eight source conflicts remain quarantined; the 1,339-row JSON/CSV exception ledger remains local and not committed as data.
- The 281-equity + 47-fund manifest remains unverified; historical coverage and source rights are not cleared.
- No canonical/training data promotion and no production signals are authorized.

### Next execution order (carry forward)

1. Capture/hash official session notices and locate the primary NEPSE notice for the April 2026 Monday–Friday change.
2. Build the date-level evidence calendar with explicit `confirmed_open`, `confirmed_closed`, `exceptional_session`, and `unverified` states.
3. Validate and classify repeated-row candidates only where the calendar and source evidence support a disposition.
4. Commit or reproducibly regenerate the immutable 1,339-row exception ledger; investigate conflicts without altering raw values.
5. Continue official 281-equity + 47-fund registry acquisition and then rerun per-instrument coverage.


### CI confirmation — 2026-11-25

The dependency-install correction is verified: both GitHub Actions workflows passed on commit `d287cd3fd36a726e292bc86dd198e1f6ed5e881d`:
- [backend-tests run 45538843851](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45538843851) — success.
- [Backend contract tests run 45538843708](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45538843708) — success.

A later documentation-only progress-register commit `969d27b85b98ea94622368518461b01ab1f2ed32` triggered another backend-tests run `45538872570`; it was still in progress at the time of this update. The verified green result therefore applies to `d287cd3`, not yet to the later documentation commit.

## 2026-11-25 continuation — priorities 6–10 pipeline hardening

### Priority 6 — floorsheet ingestion row conservation and raw rejected-row retention
- Hardened `backend/app/floorsheet_csv_adapter.py` so parser-rejected rows and rows with extra unmapped columns retain the original raw CSV row plus physical source line number. The exact input payload SHA-256 remains attached to successfully parsed contracts.
- Hardened `backend/app/floorsheet_contract.py` to reject non-finite Decimal values (NaN and infinities), in addition to non-positive quantities/rates/amounts.
- Added regression coverage for raw-row preservation and non-finite contract values.
- Commits: `21fdb44c4595c2f71ef7f45dd38b7f30fcbdee1f`, `296c34285f4eaf7cc2d092d82eb8cd747f294fff`, `0009264d858b51fd5bdaf6b73dbdea2b4f8e4d98`, `922271f3445984864801b9046406c600f785170f`.

### Priority 7 — broker identity and aggregation safety
- Reviewed existing effective-dated broker identity resolution: only explicit verified links with evidence can resolve; overlapping mappings remain ambiguous; historical source names are retained.
- Hardened `backend/app/footprint_features.py` broker participation summary to use exact Decimal arithmetic, reject non-finite/negative amounts, reject unsupported statuses and reject unresolved rows carrying a canonical broker ID.
- Added exact-decimal and fail-closed identity tests. Existing broker aggregation continues to preserve unresolved observations and include them in coverage denominators.
- Commits: `a3a354a92186d5af40ca29fd5d705368703f3abb`, `81b031121679999629097d8f88eb92e82bda1a94`.

### Priority 8 — point-in-time feature store
- Re-inspected the as-of feature path. `build_feature_snapshot` filters records by timezone-aware `available_at` before deriving breadth, security and broker features; versioned snapshots include as-of security/corporate-action joins and content-addressed immutable persistence.
- No new feature store promotion or data ingestion is claimed. Inputs still require real-source lineage and the historical session calendar.

### Priority 9 — explainable market/security/broker footprints
- Re-inspected descriptive features: market breadth reports observed/eligible coverage; security footprints compare current volume against prior-only history; broker summaries report verified flow separately from unresolved observations.
- The broker summary now emits exact Decimal strings instead of binary floating-point totals. These remain descriptive features, not inferred intent or buy/sell signals.

### Priority 10 — chronological scenario validation
- Re-inspected expanding walk-forward splits and Brier/log-loss reporting. The fold baseline is derived from training-only outcomes; test dates remain chronological and are not used to calculate the baseline.
- Forecast validation still requires real point-in-time observations, a frozen prediction target/horizon and sufficient untouched chronological samples before any predictive claim.

### CI status and unresolved data gates
- Backend unit and contract workflows passed on commit `0009264d858b51fd5bdaf6b73dbdea2b4f8e4d98` (runs `45540805486`, `45540805517`).
- The parser row-retention change and regression test at `296c34285f4eaf7cc2d092d82eb8cd747f294fff` are verified green: backend run `45540886522` and contract run `45540886542` both completed successfully.
- The OHLCV archive workflow's exception-ledger build step succeeded, but the overall audit gate remains failed because the source audit still reports 8 cross-source conflicts and invalid OHLC rows. The workflow's separate latest-index coverage cross-check also failed. Neither issue is repaired by this pipeline work.
- No verified live floorsheet sample, official 281-equity/47-fund manifest, complete official session calendar, source-rights clearance or one-year instrument coverage has been established here. Canonical data promotion, training and production signals remain blocked.

### Next execution order
1. Confirm CI on `296c342` and fix any regression before further feature changes.
2. Download and inspect the newly generated exception-ledger artifact; verify row counts, source hashes and artifact integrity against the audit report.
3. Investigate the failed latest-index coverage cross-check and distinguish missing dates from session-calendar uncertainty.
4. Continue primary-source acquisition for the 281-equity + 47-fund universe and official session calendar.
5. Obtain a real, authorized floorsheet sample and complete source-specific mapping plus cross-publisher reconciliation before broker history aggregation.

### Artifact-level verification — OHLCV exception ledger and recent index dates

- Downloaded workflow artifact `nepse-ohlcv-row-audit` (run `45539332700`, artifact `14987713978`) and independently inspected the ZIP. ZIP SHA-256: `c4a6da683f97d97011605ec38e1eeb462ee89be06d83b747a743e8f713bdb0d2`.
- The generated JSON and CSV ledgers each contain 1,339 records: 1,331 invalid OHLC rows plus 8 cross-source conflict keys. All IDs are unique; every exception remains `quarantined_unresolved`.
- Verified the ledger's `source_audit_report_sha256` against the included audit report. All 1,331 invalid rows have source commit, path, file SHA-256, physical CSV line and raw row. All eight conflicts preserve both source versions with pinned commit/path/file hash and row. JSON and CSV record counts match.
- Ledger SHA-256 values: JSON `880b569bdd99bb6d37bd7b17a8646f36bb133815a9c12ff3d1d45b7e974b663c`; CSV `d3e2e0c8fc6dc0e003d68f6a7943081cdf643417dd9cd36548a942777d4bb3b8`.
- Third-source SocrateAI cross-check gives a candidate match to `nepse-history-starter` for the 2025-07-28 closes on MEHL, RAWA, RHGCL and ULHC, and the 2026-11-19 RHGCL close; it also supports the history-starter close on API and HRL for 2026-11-19 but shows small volume/low differences. These are third-party mirror matches, not NEPSE-primary confirmation, so all eight conflicts stay quarantined.
- Recent index cross-check is not a missing-file/transport failure: all 120 selected index files downloaded, 117 contain one valid row and 3 have anomalies (2026-06-01 exact duplicate rows; 2026-07-03 index high below OHLC; 2026-07-07 conflicting duplicate rows). The workflow step exits nonzero on those quality anomalies. No date-level exchange calendar is thereby verified.
- YONEPSE comparison is also a third-party mirror comparison. Its 120 dates classify as 116 numeric-difference cases, 3 SocrateAI row anomalies and 1 provisional latest date; numeric precision/turnover differences require separate field-level review, not automatic source selection.


### Latest 120-date OHLCV coverage drill-down

- The 120-date comparison spans 2026-05-18 through 2026-11-24. Across the two OHLCV archives, 117 dates have records in both; one date (2026-07-24) has records in only `nepse-smc-data`; two dates (2026-11-23 and 2026-11-24) have no records in either archive.
- On 2026-07-24, `nepse-smc-data` contains only 25 symbols (AHPC, API, BGWT, CHL, HDHPC, HIDCL, HLI, HRL, KDBY, KEF, MEHL, MEL, MERO, NIFRA, NRIC, RADHI, RAWA, RHGCL, SKBBL, SMJC, SOHL, SPDL, UAIL, ULHC and UNHPL); `nepse-history-starter` contains zero.
- Across the 120 index-date candidates, the two OHLCV archives each have median daily symbol counts around 347 (SMC 346.5; history-starter 347), with max 378. These are raw archive symbol counts, not coverage against the agreed 281 equities + 47 funds; mixed instrument types and lifecycle statuses remain unresolved.
- This separates two issues previously conflated by the failed workflow step: (a) the index-source quality gate fails on three malformed/duplicate index rows; and (b) the OHLCV archives have real date-level gaps/partial coverage on 2026-07-24 and no coverage for the latest two index dates. No missing date is assumed to be a holiday or closed session.


## 2026-11-25 continuation — floorsheet contract fail-closed validation

- `FloorsheetContract.from_mapping` now rejects missing/blank required text fields and invalid ISO trade dates before constructing a contract. This closes a gap where `str(None)` could otherwise turn a missing contract ID or broker code into the nonblank literal `None`.
- `reconcile_floorsheet_rows` now rejects negative or non-finite amount tolerances rather than silently marking every row as an amount exception.
- Added tests for missing contract identifiers, invalid dates, NaN/infinite values and invalid tolerances. Parser errors retain the raw source row and physical CSV line.
- Commits: `08a00211efa3bdd288059fac2cab0d5075f847bf`, `2d369e0aaf1e9345231a6d086a364b4f95749da6`, `5357ce24ece55d9bee2e137dff0d95f8191bf364`, `8bc236f40f87879b5a91e7a2ef79c1f62749bf26`.
- CI: both backend and contract workflows passed for `08a0021` (runs `45541272760`, `45541272833`), `2d369e0` (runs `45541281785`, `45541281784`), `5357ce2` (runs `45541289459`, `45541289472`) and `8bc236f` (runs `45541297422`, `45541297432`).

### Next five acceptance tasks
1. Finish CI verification for the latest floorsheet validation commits; fix any failures before further ingestion changes.
2. Obtain and hash a real, authorized floorsheet CSV sample; validate source headers, date format, row counts, control totals and duplicate/amount exceptions without guessing mappings.
3. Capture a primary NEPSE/SEBON instrument registry response with stable security IDs and instrument/lifecycle fields; reconcile the 281-equity + 47-fund target without inferring membership.
4. Capture primary NEPSE session notices and build a date-level `confirmed_open` / `confirmed_closed` / `exceptional_session` / `unverified` register.
5. Use the verified calendar and universe to classify the 196,784 repeated-row candidates and calculate per-instrument coverage; preserve all unresolved rows.


## 2026-11-25 continuation — next five acceptance tasks and additional pipeline hardening

### Five acceptance tasks: disposition
1. **CI verification:** passed for exceptional-session calendar changes at `da139aa3d1` (backend `45541490011`, contract `45541489993`) and `5cc262cf78` (backend `45541499282`, contract `45541499204`). Documentation-only follow-up commits `1c5f37a82e` and `4a876f682c` also passed backend tests (`45541523995`, `45541538847`).
2. **Authorized real floorsheet sample:** not completed. Existing acquisition tools require explicit rights confirmation; source MIT declarations do not independently verify original upstream rights. The user's Drive ZIP is not connected in this execution. No real sample is claimed acquired or audited.
3. **Primary instrument registry:** partially advanced. Official NEPSE stock-list and asset-list pages were located and the dated stock-list snapshot (2026-10-15) was documented. It is not a lifecycle registry and does not establish the exact 281 + 47 membership. No manifest is promoted.
4. **Session calendar:** implementation now supports `verified_exceptional_open` and `verified_exceptional_closed`; exceptional open rows can pass OHLCV calendar gating only with source ID, URI and timezone-aware UTC verification timestamp. Tests reject unsupported statuses and timestamps without UTC timezone. The official 2022 NEPSE schedule notice remains captured as a source lead; exact PDF byte hash and a complete date-level primary calendar remain outstanding. April 2026 Monday-Friday notice is still only secondary-source corroborated.
5. **Repeated-row and per-instrument coverage reconciliation:** blocked on the complete date-level session calendar and verified 281 + 47 instrument registry. All 196,784 repeat candidates remain review-only; no deletion or promotion.

### Additional engineering work beyond the five acceptance tasks
- Hardened `aggregate_broker_side` to use exact Decimal arithmetic, require integer non-negative quantities, reject non-finite/negative amounts, validate identity statuses, require entity IDs for verified rows and prohibit entity IDs on unresolved rows. Amounts serialize as exact decimal strings.
- Added tests for 0.1 + 0.2 exact aggregation, NaN rejection and unresolved identity/entity inconsistency. Commit `d113dd8454f0258f6773a0177b52877117f9afdc`; backend and contract CI were running when this entry was written.
- Calendar exceptional-session implementation and tests: `da139aa3d1f3886e871b044091bd8f63f9d01fca`, `5cc262cf786bc40d4752064a4b0422686a7b6db5`.
- Documentation commits: calendar status semantics `1c5f37a82efaa5f4e8b03d637aade2d259421094`; official stock-list evidence limitations `4a876f682c0768d4f44113cdc2f5ba5ffdcf33e9`.

### Next five engineering priorities (11–15)
11. Make broker aggregation fully source-lineage preserving at contract/party observation grain, with stable input-order-independent output and exact decimal totals.
12. Add security-master snapshot validation for stable IDs, duplicate symbols, instrument classes and lifecycle intervals; fail closed on unknown classes.
13. Add date-level session evidence ingestion that stores raw notice hash, publication time, retrieval time, scope and exceptional-session state; do not infer closure from missing files.
14. Build a reproducible coverage report that joins the approved universe, verified sessions and source manifests, reporting per-security expected/observed dates and explicit unknowns.
15. Add an end-to-end readiness gate that prevents canonical/training promotion unless source rights, registry, calendar, raw-file hashes, row reconciliation and point-in-time provenance all pass.

### Outstanding blocker
The project can continue engineering, but data acquisition and production-readiness cannot be marked complete until an authorized floorsheet sample and primary instrument/session evidence are actually captured and verified. The latest OHLCV archive audit still fails on known source anomalies; its failed status is not replaced by the passing unit tests.

## 2026-11-25 continuation — engineering priorities 11–20

### Priorities 11–15
11. Broker aggregation now validates ISO trade dates, uppercase symbols, 64-hex payload hashes, positive physical row numbers and identity evidence IDs; exact Decimal totals and unresolved identity buckets are preserved. Commits `2fa164e`, `06efce5`.
12. Security-master validator restricts instrument classes/statuses, validates lifecycle dates, and rejects overlapping conflicting lifecycle rows or symbol assignments. This is a validator, not an acquired official registry. Commits `827edac`, `7c22411`.
13. Calendar evidence schema requires raw evidence SHA-256, source ID/URI, retrieval and verification UTC timestamps, and scope; supports exceptional open/closed sessions. Commits `0d13d81`, `f868b38`, `ed87f4f`, `dbb6fdf`.
14. Added `backend/build_security_coverage_report.py` and tests. It calculates per-security expected/observed sessions using only explicitly verified open dates, reports gaps, duplicates, closure conflicts and unknown-calendar observations. Diagnostic only; promotion disabled. Commits `bde20e0`, `a1e60e8`, `b481f24`; docs `5053819`.
15. Training readiness rejects non-finite/out-of-range coverage and malformed provenance hashes. Commits `e08c1aa`, `9b9fa40`, `7e749a4`, `dddc1be`.

### Priorities 16–20
16. Corporate-action records require timezone-aware announcement/availability times, availability cannot precede announcement, and factors must be finite/positive. Commits `b26473b`, `71305c0`, `1f616f7`.
17. Versioned feature snapshots include per-record source ID, record ID, payload hash, physical row number and availability timestamp; incomplete lineage is explicitly labeled and included in snapshot hash. Commits `500a18b`, `29e25ec`.
18. Calendar coverage matrix carries raw hash, publication/retrieval/verification times and scope; exceptional closures flag files as anomalies. Commits `d04f7b4`, `f1951a8`, `d21ba8e`.
19. Readiness-gate edge cases reject NaN, infinity, negative/over-100% coverage and malformed provenance hashes; covered by the tests above.
20. Broker party-observation aggregation validates source hashes, ISO dates, symbol normalization, row number and identity evidence before aggregation. Commits `2fa164e`, `06efce5`.

### CI
- Full backend and contract test suites passed at `1f616f7`: backend run `45542179290`; contract run `45542179277`.
- Calendar evidence/coverage tests passed at `d21ba8e`: runs `45542037741`, `45542037664`.
- Broker observation lineage tests passed at `06efce5`: runs `45541998525`, `45541998592`.
- Intermediate red runs during the edits were corrected; the full suite passed at `1f616f7`.

### External evidence blockers remain
- No authorized real floorsheet sample acquired; the user's Drive archive is not connected in this run, and a dataset's MIT license does not independently prove upstream data rights.
- No primary NEPSE instrument lifecycle registry acquired; official stock-list discovery does not prove the 281-equity + 47-fund membership.
- Session calendar CSV remains header-only; no date-level open/closed rows have been promoted without captured and hashed primary evidence.
- Per-security coverage tool awaits verified universe, calendar and normalized source rows.
- OHLCV invalid rows, cross-source conflicts and index anomalies remain unresolved. Canonical/training promotion and production signals remain blocked.

### Next execution batch (21–25)
21. Build a raw official-notice capture utility recording URL, publication/retrieval timestamps, bytes, SHA-256 and source ID without auto-populating the calendar.
22. Add immutable universe-snapshot provenance validation and exact 281 + 47 checks when an explicit target snapshot is supplied.
23. Add source-specific per-security coverage so publishers are measured separately and never double-counted.
24. Add broker aggregation determinism and source control-total reconciliation tests.
25. Add a read-only readiness CLI that assembles evidence reports and prints blockers without mutating canonical or training data.

## 2026-11-25 continuation — engineering priorities 21–25

21. **Official notice capture:** added `backend/capture_official_notice.py`. It permits HTTPS NEPSE/SEBON hosts and approved redirects only, stores raw response bytes by SHA-256, records source URL, publication/retrieval timestamps, response metadata and byte count, and never auto-populates the session calendar. Tests cover hash integrity, off-domain rejection, redirects and timestamp validation. Commits `ebbd416`, `3e3b45a`, `0565b44`.
22. **Universe snapshot validation:** added `app.universe_snapshot.validate_universe_snapshot`. It requires primary NEPSE/SEBON HTTPS provenance, raw payload SHA-256, snapshot date, UTC retrieval time, stable security IDs, explicit instrument types/statuses, effective dates and target membership. Default validation requires exactly 281 active equities + 47 active mutual funds; no symbol/type inference. It still awaits a real official registry response. Commits `01b61ec`, `cc3bf97`.
23. **Source-specific per-security coverage:** coverage CSV now requires `source_id,symbol,date`; every publisher receives its own per-security report. Combined coverage is deliberately null when multiple sources are supplied, preventing false union coverage. Commits `c7d7281`, `95c57fe`, `a9c7d0e`; documentation `c36d9fd`.
24. **Broker control totals:** added exact Decimal reconciliation of buyer/seller party observations against source-date controls. A contract contributes gross amount/quantity once only when one buy and one sell row agree; missing sides and mismatches are explicit anomalies. Added input-order determinism tests. Commits `ff253f7`, `893868d`.
25. **Read-only training readiness CLI:** added `backend/evaluate_training_readiness.py`; it loads evidence reports, prints blockers and can write a readiness JSON, but never mutates canonical data or starts training. Missing evidence returns nonzero. Commits `8b5e470`, `aa67d3b`, `68c1608`.

### CI verification for priorities 21–25
- Full backend unit and contract test suites passed at `68c1608c3a4d17e8cc1508f165956e178599000f`: backend `45542491712`, contract `45542491720`.
- Notice capture / readiness CLI tests passed at `aa67d3b1a3e5a870f21b02ca6d9074336df307d8`: backend `45542480866`, contract `45542480904`.
- Broker control-total and deterministic aggregation tests passed at `893868dafb4f0812ec56c129c4ec14b09264e0e1`: backend `45542455502`, contract `45542455293`.
- Universe snapshot tests passed at `cc3bf97d74fc8298aa3d1ca86f8f7cd94ddc2cce`: backend `45542359540`, contract `45542359492`.
- Source-specific coverage tests passed at `a9c7d0e050bd5e4d5e4191026dbda0b0d4a54edc`: backend `45542407297`, contract `45542407213`.
- Intermediate red runs during source-specific refactoring were corrected; the subsequent complete suite passed at `68c1608`.

### External-data blockers unchanged
The new utilities and validators are ready, but no official notice bytes, full date-level NEPSE calendar, verified 281 + 47 registry snapshot, or authorized raw floorsheet sample have been acquired in this session. The user's large Drive ZIP is not available through a connected Drive integration here. No raw floorsheet sample, per-security historical coverage result, canonical dataset or production signal is claimed. Existing OHLCV invalid rows, cross-source conflicts and index anomalies remain quarantined.

### Next execution batch (26–30)
26. Add a testable official registry API capture adapter, but keep endpoint contract and response fields untrusted until an actual official response is captured.
27. Add an evidence manifest that links each calendar date to one or more raw notice capture IDs and detects conflicting overlapping scopes.
28. Add source-specific OHLCV daily control totals and duplicate/conflict reconciliation before coverage can be considered complete.
29. Add broker reconciliation output with per-source/date contract count, gross amount, quantity and party-row exceptions persisted as immutable artifacts.
30. Run the read-only readiness CLI against the current actual evidence and archive the blocker report, demonstrating that the current dataset remains not training-ready.

## 2026-11-25 continuation — engineering priorities 26–30

26. **Official registry capture adapter:** added `backend/capture_official_registry.py`. It captures JSON responses only from official NEPSE/SEBON HTTPS hosts, stores raw bytes by SHA-256 and records retrieval metadata. It explicitly labels schema `unreviewed` and `manifest_verified=false`; the candidate security endpoint is not presumed valid until an actual response is captured and reviewed. Commits `2d78b58`, `b650491`, `faec6e6`.
27. **Calendar evidence manifest:** added `app.calendar_evidence_manifest`. It links date/status/scope claims to captured notice IDs, validates official URLs, raw hashes, raw paths and UTC retrieval timestamps, and detects contradictory open/closed claims with overlapping scopes. It does not populate the calendar. Commits `5156ee0`, `6e5163a`, `99529d3`, `4849bd9`.
28. **OHLCV daily control reconciliation:** added `backend/reconcile_ohlcv_source_daily.py`. It reports source/date row counts and total volume, within-source duplicate symbol/date rows, cross-source exact matches/conflicts, and comparisons to source control totals—including controls for dates with no source rows. Commits `0414589`, `f3a13a5`, `7b15fea`, `599291b`, `ddbc3dd`.
29. **Immutable broker reconciliation artifact:** added `backend/reconcile_broker_control_totals.py`; it hashes every party input and control file, reconciles contract parties and writes a content-addressed report that cannot overwrite different existing content. Commits `17bf7b0`, `425c885`, `f20661f`.
30. **Current readiness run and archived blockers:** executed the read-only readiness workflow `45542756700`; artifact `14989249027` (`nepse-training-readiness-blockers`) was downloaded and inspected. ZIP SHA-256 `66a1553e3c8f8897714e320b5b53974487b882e792bd91c3a6baec01d0c105d7`; JSON SHA-256 `4423702fe5b93626324bedc67a97f17585e5235336fd1617a72669ddb9591a47`. The report explicitly says `training_ready=false`, `model_training_allowed=false`, and lists all 12 readiness blockers: universe, session calendar, rights, lineage, OHLCV integrity, broker identity, point-in-time leakage, corporate-action review, historical coverage, holdout protocol, OHLCV coverage threshold and broker identity coverage threshold. No model performance is claimed. This run had no committed evidence report inputs, so it demonstrates the fail-closed empty-evidence state—not an audit of unmounted Drive files.

### CI verification for priorities 26–30
- Full backend and contract tests passed at `ddbc3dd5c731db8b038d2ed27e0ecd614de6a7c0`: backend `45542820966`, contract `45542821029`.
- Broker immutable report tests passed at `f20661fd0122c65cf491f9f01908759b3be5394a`: backend `45542731187`, contract `45542731113`.
- OHLCV daily reconciliation tests passed at `7b15fea816f746e29c2e55fa1963fa223d216137`: backend `45542694225`, contract `45542694177`.
- Calendar evidence manifest tests passed after fixture provenance fields were added at `4849bd9d5186c9903f4549ca762625dfb79fed92`: backend `45542797749`, contract `45542797833`.
- Official registry capture tests passed at `faec6e66cf575dcb318b199ad44a65da9aeefc19` and were included in the later full passing suite.

### Still not acquired
The new adapters and reports are engineering tools, not source data. No actual official registry API response has been captured; the date-level session calendar remains header-only; no verified 281 + 47 instrument manifest exists; no authorized raw floorsheet sample is staged; and the OHLCV archive quality exceptions remain unresolved. The user's Google Drive archive remains inaccessible in this run. Training and canonical promotion remain blocked.

### Next execution batch (31–35)
31. Add a source-evidence inventory report that cross-checks every manifest path/hash against downloaded raw bytes and flags missing raw objects.
32. Add a verified exchange-session calendar reconciliation against source daily index and floorsheet dates, while retaining all dates as unverified until official evidence is linked.
33. Add source-specific corporate-action adjustment audit and detect adjusted/unadjusted OHLCV mixing before features.
34. Add a broker identity coverage report per date/security/side with both observation-count and gross-amount denominators.
35. Add an integration workflow that runs registry, calendar, OHLCV, floorsheet, broker and readiness audits in sequence and uploads all artifacts without promoting data.

## 2026-11-25 continuation — engineering priorities 31–35

31. **Raw source evidence inventory:** added `backend/audit_source_evidence_inventory.py` to check manifest paths against raw objects under a confined root, verifying file existence and SHA-256 and flagging missing/mismatched files, duplicate manifest keys and path traversal. Commits `7d26ca3`, `05c4272`, `838b87e`.
32. **Calendar versus observed source dates:** extended the calendar coverage matrix to flag (a) source files on verified closed dates, (b) source files on dates with no calendar evidence, and (c) verified open dates with no source files. No file-presence or weekday inference is promoted to a session. Commits `f2a7010`, `fcaa969`.
33. **Adjusted/unadjusted OHLCV mixing:** added `backend/audit_ohlcv_adjustment_basis.py`, requiring explicit adjusted/unadjusted/unknown basis and flagging within-source mixed series and cross-source basis differences. No adjustment is applied. Commits `2a4f277`, `0936fac`, `e0a226e`.
34. **Broker identity coverage:** added `backend/report_broker_identity_coverage.py`, reporting verified/unresolved observation counts and gross amounts by date/security/side, with source-file SHA-256. Commits `66ff6b9`, `8036eac`, `c024993`.
35. **Integrated evidence audit:** added `.github/workflows/integrated-evidence-audit.yml`. It runs the regression suite and then executes registry, calendar evidence, raw inventory, calendar date matrix, OHLCV daily totals, adjustment basis, per-security coverage, floorsheet window, broker identity and readiness audits when inputs exist. Missing inputs produce explicit skipped statuses; no canonical promotion or model training is possible. Commits `beb3df8`, `a8156ef`, `80ff8f9`, `d3b78b4`, `6676b29`, `e13f2c0`; acquisition manifest now records explicit source schema at `26c7b89`.

### CI and artifact verification
- Backend regression suite passed on final workflow commit `e13f2c06aaf73a97b764903daf4c7d9357fd8b03`: run `45543406700`.
- Integrated evidence audit workflow passed on the same commit: run `45543406762`.
- The integrated workflow artifact `nepse-integrated-evidence-audit` (artifact `14990182086`) was downloaded and inspected. ZIP SHA-256: `b4069f7a077c0b58d1fe892140fdfb2f470c41911a98d8d72074fd6906e079a6`. All seven artifact files parse as valid JSON.
- Input inventory confirms the official session calendar CSV is header-only; observed index date-list exists; registry snapshot, source object manifest/raw root, calendar evidence manifest, source-date manifest, normalized OHLCV, security universe CSV, floorsheet acquisition manifest and broker observations are absent from the repository checkout. Corresponding audits are explicitly marked skipped, not passed.
- Readiness report remains `training_ready=false`, `model_training_allowed=false`, with 12 blockers. The workflow is green because the audit ran correctly and archived the fail-closed result—not because data readiness passed.

### Next execution batch (36–40)
36. Capture and review the actual official NEPSE registry response using the new adapter; verify response schema and stable security IDs before creating any target manifest.
37. Acquire the user's raw floorsheet ZIP through an explicitly connected Drive/file path or obtain a separately rights-cleared official/public sample; hash it and run row-level audit.
38. Capture official daily session/holiday/exceptional-session notices as raw bytes and build date-level claims linked through the calendar evidence manifest.
39. Stage source-specific normalized OHLCV files and source controls; run daily totals, adjustment basis, per-security coverage and cross-source comparisons.
40. Re-run the integrated workflow with real inputs and only advance readiness gates when all required evidence is present and verified.

## 2026-11-25 continuation — execution of priorities 36–40

36. **Official registry response capture — blocked by endpoint access.** Re-attempted the candidate official NEPSE security endpoint and official stock-list URL; the research connector returned inaccessible/internal error, and the GitHub fetch connector only supports GitHub URLs. The capture adapter is tested and ready, but no official raw JSON response or schema is claimed captured.
37. **User floorsheet ZIP — blocked by Drive access.** The Google Drive connector search returned `DISABLED_BY_ADMIN` / `NOT_AVAILABLE` in this environment. No connected Drive tool could read the user's >1 GB ZIP. No raw sample is claimed inspected. A smaller directly attached CSV/sample or an enabled Drive integration is still required.
38. **Official date-level session notices — partially advanced, raw capture blocked.** The official NEPSE June 2022 schedule notice URL and its contents were already documented as a primary-source lead, but direct raw PDF download was retried and failed. Therefore no raw PDF SHA-256 or date-level holiday/closure rows were added. The current session calendar remains header-only.
39. **Source-specific OHLCV staging — blocked by missing verified inputs.** The main repository has no normalized OHLCV source directory or verified security-master CSV. Existing public archive audits and artifacts remain secondary source material; no new source-specific per-security coverage is calculated or promoted.
40. **Integrated workflow — executed with current checkout.** The final integration run `45543406762` passed and its artifact was inspected. It explicitly marks registry, raw source objects, calendar evidence manifest, source-date manifest, normalized OHLCV, universe CSV, floorsheet acquisition manifest and broker observations as missing/skipped. Session calendar header and observed-index date list are present. Readiness remains blocked with 12 gates false. This is an accurate empty-input result, not a real-data pass.

The current environment does not provide access to the user's Drive archive or the official registry endpoint. Engineering can continue, but the next data-dependent milestones cannot be truthfully completed without those source bytes. The project remains fail-closed: no canonical/training promotion and no production signals.

## 2026-11-25 continuation — priorities 41–50

41. **Universe-safe OHLCV coverage:** unknown symbols are now retained as explicit `unknown_symbol_observations` rather than silently disappearing from per-security coverage. Commits `d478b37`, `c2d0c54`.
42. **Corporate actions as-known:** point-in-time reports now distinguish all visible actions from confirmed actions, listing visible provisional/cancelled/disputed items and their evidence. Commits `f731a0b`, `38e1f65`.
43. **Corporate-action provenance:** source tier is now mandatory along with action, security, source and evidence IDs. Commits `5695db6`, `35a3397`.
44. **Historical coverage integrity:** reject non-finite/non-positive closes and expose rows outside the supplied verified session/security grid without allowing them to increase coverage. Commits `2668822`, `0b69bd4`.
45. **Broker aggregation input integrity:** reject whitespace-only broker entity IDs and grouping/lineage fields. Commits `d34c9b3`, `c28d4b3`.
46. **Reference universe lifecycle:** allow excluded instrument classes (including non-convertible debentures) to remain in the reference universe while fail-closing if any is marked in target scope. Commits `890ef83`, `a68d2df`.
47. **Target count assertion:** per-security coverage report now explicitly compares its target against the required 281 equities and 47 mutual funds; mismatch is visible and does not promote data. Commits `a2b00ac`, `95a7187`.
48. **Coverage source provenance:** each source CSV's path, byte count and SHA-256 are pinned in the coverage report. Commits `cf6d6b8`, `bad090e`.
49. **Raw evidence manifest digest validation:** source-object inventory now requires a 64-character hexadecimal SHA-256, not merely a 64-character string. Commits `0652e57`, `2847966`.
50. **Calendar claim references:** calendar evidence claims now reject duplicate/blank source IDs and missing scope values. Commits `725db58`, `ce4e685`.

## 2026-11-25 continuation — priorities 51–60

51. **Calendar evidence chronology:** enforce publication no later than retrieval and verification no earlier than retrieval. Commits `641eb6d`, `b5be7f9`.
52. **Point-in-time exclusion accounting:** snapshots now separately count records missing `available_at` and records excluded because they were published after the decision cutoff. Commits `c56ba03`, `9318044`.
53. **Floorsheet mapping contract:** require exactly the supported normalized fields and nonblank string source headers; reject extra normalized mapping keys. Commits `1062dc3`, `572523f`.
54. **OHLCV CSV schema:** reject duplicate headers and unsupported extra columns instead of silently ignoring them. Commits `525444b`, `f29a94e`, `20e3e23`, `6f86f30`, `2454a7e`.
55. **Corporate-action type safety:** validate `ex_date`, timestamp string types, nonblank identifiers and safely parse finite positive Decimal factors. Commits `68f5bc4`, `4e2abdd`.
56. **Walk-forward evaluation inputs:** validate ISO observation dates, exact binary labels (no fractional-to-integer truncation), and finite probabilities in [0,1] before splitting. Commits `c4e4315`, `701f59c`.
57. **OHLC range integrity:** daily source reconciliation now rejects impossible high/low bounds. Commits `d7a935c`, `6be39e8`.
58. **Daily control totals:** validate date, non-negative integer row count, finite non-negative volume, duplicate headers and extra cells. Commits `d8e49d5`, `07f3dde`.
59. **Footprint numeric/session integrity:** validate finite positive prices, finite non-negative volume, unique session dates and unique expected symbols. Commits `dd679e8`, `e0198e0`.
60. **Market breadth universe boundary:** exclude out-of-universe symbols from the breadth numerator and report them separately; this prevents coverage exceeding 100% or debt/fund extras inflating breadth. Commits `e311294`, `c9fb99f`, `8e8dc36`.

### CI verification and correction record
- Latest full backend suite passed: 401 tests, run `45545160738` at commit `8e8dc361de1ae9a66f632f48c208718e71f2058d`.
- Backend contract tests passed at the same commit: run `45545160526`.
- Integrated evidence audit passed at the same commit: run `45545160687`.
- Intermediate failures were not hidden: CI caught a literal-newline test fixture issue, an outdated error-message assertion, an unsupported-header test mismatch, and an expected-universe normalization ordering bug. These were corrected before the final passing run.
- These changes improve fail-closed validation only. No new primary NEPSE registry, official date-level calendar, rights-cleared floorsheet sample or verified 281+47 manifest was acquired. No training or canonical promotion is authorized.


## 2026-11-25 continuation — priorities 61–63

61. **Official registry capture redirect security:** registry capture now validates the initial URL and every redirect target against the approved NEPSE/SEBON HTTPS host allowlist before following the redirect. Rejects HTTP, off-domain targets, nonstandard ports and URL credentials. Raw response capture remains bounded, SHA-256 pinned and explicitly unreviewed until schema review. Commits: `38c1006`, `45e2190`.

62. **Large floorsheet ZIP preflight inventory:** added `backend/inspect_floorsheet_archive.py`. It streams the outer ZIP SHA-256 and reads central-directory metadata only; it does not extract or decompress members. It inventories file names, compressed/uncompressed sizes, CRC32, compression, timestamps, extensions and CSV count. It flags path traversal, absolute/backslash paths, duplicate and case-insensitive collisions, symlink/encrypted entries, suspicious compression ratios and configured size/count-limit violations. Commits: `6afc1ec`, `eb32d98`, `380eefe`, `0cd4ed4`.

63. **Archive inventory regression coverage and operating guide:** added tests for hash pinning, no extraction, unsafe paths, duplicate/case-insensitive names, symlinks, entry/member/total-size bounds and non-finite ratio limits. Added `docs/FLOORSHEET_ARCHIVE_INVENTORY_GUIDE_2026-11-25.md` with command, defaults and interpretation. Test and guide commits: `331aa89`, `4c57236`, `a4a0d67`, `fa5d683`.

### CI verification for priorities 61–63
- Backend unit suite passed: **414 tests**, run [45546031228](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45546031228), code commit `a4a0d6780940ec87fdaee91a123af5925af8d3b3`.
- Backend contract tests passed: run [45546031175](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45546031175).
- Integrated evidence audit passed: run [45546031178](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45546031178).
- An early intermediate backend run failed because the test fixture still patched the removed `urlopen` symbol after the implementation moved to a guarded opener. The fixture was corrected; subsequent backend, contract and integrated runs passed.
- The archive inventory is only a safe preflight. No user's >1 GB Drive ZIP was accessed or inspected in this run; no raw floorsheet sample, data rights, official registry manifest, verified calendar or 281+47 universe was acquired. No canonical/training promotion is authorized.

## Next execution wave — priorities 64–70

64. Validate the official NEPSE security-list and company-list payload schemas against a newly captured, dated primary response; keep source fields and unknown instrument types intact.
65. Add a reviewed instrument-type/lifecycle mapping for equity and mutual fund membership, retaining suspended/delisted history without allowing them into the active target set.
66. Build a small, user-supplied floorsheet CSV sample acceptance report: header mapping, encoding, date parsing, row counts, duplicate contracts, broker-code coverage and raw-row quarantine.
67. Add a ZIP member-selection and controlled extraction stage that requires a reviewed inventory and records per-member SHA-256, archive hash, CRC outcome and physical source path.
68. Inspect and reconcile the user's archive against the available Hugging Face/SocrateAI/Urek datasets without treating shared rows as independent provenance.
69. Reconcile broker code/name histories and source date coverage from a real sample, preserving unknown identities and as-known dates.
70. Re-run the 120-day and one-year coverage matrix against verified 281-equity + 47-mutual-fund membership and the date-level session evidence; keep unresolved dates/symbols visible.



## 2026-11-25 continuation — priorities 64–70

64. **Instrument manifest schema hardening:** malformed non-object rows, non-string identifiers/status/type fields, non-uppercase symbols and non-ISO effective dates now fail closed instead of crashing or being interpreted loosely. Primary-source and source-record evidence requirements remain mandatory for active target rows. Commits: `ed9bd82`, `9854ae3`.

65. **Universe snapshot provenance hardening:** snapshot inputs now require strict source types, exact ISO dates, approved official HTTPS hosts without credentials/nonstandard ports, valid SHA-256, and typed instrument/status/scope fields. Unknown/malformed rows are rejected rather than coerced. Commits: `67a7c49`, `b6f9d38`.

66. **Floorsheet sample acceptance report:** added `backend/app/floorsheet_sample_audit.py` to report sample date range, calendar-unverified dates, symbol and broker-code coverage, duplicates, amount exceptions, reject ratio, quantity and amount totals. A clean sample can pass only to rights review; it never authorizes canonical or training promotion. Commits: `8e55e5c`, `8d74af3`, `22cb457`.

67. **Reviewed CSV extraction:** added `backend/extract_reviewed_floorsheet_members.py` and CLI. Extraction requires a safe inventory, exact reviewed archive SHA-256 and explicit CSV member allowlist; it records member SHA-256 and ZIP CRC verification, applies byte limits and refuses overwrites. Follow-up hardening ensures pre-existing partial files are not deleted and target paths are not overwritten. Documentation: `docs/FLOORSHEET_SAMPLE_REVIEW_WORKFLOW_2026-11-25.md`. Commits include `64339ad`, `f1e6b57`, `1e5a9bb`, `f6714f5`, `a4f7ec9`, `7245b18`, `ca06105`, `66c3dde`, `dbb0210`.

68. **User archive reconciliation — blocked by source access:** Google Drive integration discovery reports that the Drive connector is disabled by the administrator in this environment. The user's >1 GB Drive archive has not been opened, downloaded, inventoried or compared. Do not imply that it was read. The safe intake and sample-review code is ready; actual source comparison still requires the archive bytes or a representative uploaded CSV sample.

69. **Broker identity input hardening:** effective-dated broker name observations, identity links and resolver inputs now reject malformed identifiers, invalid date types and non-ISO string as-of dates. Broker-side aggregation requires explicit session/security keys and keeps unresolved identities separate. Commits: `1b3b213`, `0cf1c5a`, `2473931`.

70. **Broker aggregate/control-total hardening:** party aggregation now requires typed grouping/lineage values, strict ISO trade dates, valid source hashes and nonblank evidence IDs. Source control counts are parsed as exact finite non-negative integers (fractional values are rejected, not truncated), including CSV string values. Commits: `9b9520e`, `96fdf02`, `2de751b`, `83aa5b0`, `24e8a65`, `f8aaeb6`.

### CI verification and remaining evidence boundary
- At commit `dbb0210fe5dd92875ddc0be366e139c4be81868c`, the backend suite passed **447 tests** (run [45546781957](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45546781957)).
- Backend contract tests passed (run [45546781843](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45546781843)).
- Integrated evidence audit passed (run [45546781889](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45546781889)).
- Drive archive contents, source licensing, a primary date-level NEPSE session calendar, a dated official 281+47 membership manifest and one-year/120-day verified data coverage remain outstanding. No canonical data promotion or model training is authorized.



## 2026-11-25 continuation — priorities 71–80

71. **Floorsheet contract field typing:** identifiers, source hashes, physical row numbers, Decimal values and symbols now require their exact expected types; booleans cannot masquerade as row numbers. Commit: `e15942d`.
72. **Canonical floorsheet dates and identity:** contract dates require a real `YYYY-MM-DD` calendar date and symbols must be uppercase/trimmed. Mapping construction validates source ID, payload digest and row number before constructing a contract. Commits: `2a03d93`, `9554949`.
73. **Sample-audit recomputation:** sample acceptance no longer trusts caller-supplied reconciliation output; it recomputes reconciliation from parsed contract rows and rejects mismatches. Commit: `d52305e`.
74. **Rejected-row provenance and session evidence uniqueness:** rejected rows must retain physical CSV line numbers, error text and raw source row; supplied verified session dates must be unique. Commit: `0e517f3`.
75. **Point-in-time timestamp strictness:** malformed timestamp types/strings and non-object records fail closed; missing availability is distinct from malformed availability. Commit: `cbe124e`.
76. **UTC chronological ordering:** selected point-in-time records are ordered by normalized UTC timestamps, not lexical local-offset strings. Commits: `aa70e85`, `4a6df78`.
77. **Floorsheet CSV adapter input safety:** parser requires bytes, a typed mapping, a nonblank source ID, valid delimiter/encoding and nonblank unique source headers. Commits: `a9bb36a`, `e661e3b`, `a293aa1`.
78. **CSV edge-case regression tests:** added checks for newline delimiters, blank headers, malformed payloads and mapping types; one initially incorrect test fixture was corrected after CI exposed it. Commits: `2063c64`, `e53411c`.
79. **Archive identity stability and report immutability:** ZIP inventory now checks the archive file identity and SHA-256 before and after inspection, rejecting a changed archive; CLI report creation uses exclusive mode and cannot overwrite existing evidence. Commits: `fea1fcb`, `1362e40`, `1933e96`.
80. **ZIP path ambiguity checks:** ZIP member names containing NUL bytes, empty path components, dot components or traversal are flagged; regression coverage includes these cases. Commits: `31eced4`, `af9edff`.

### Verification status for priorities 71–80
- Final code commit `1f09326dba1ad1e94c8120cc3ebb5d40f2936871`: backend suite **464 tests passed** (run [45549268913](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45549268913)); backend contract tests passed (run [45549268889](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45549268889)); integrated evidence audit passed (run [45549268906](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45549268906)).
- The NUL-byte path test is implemented against the validator directly because ZIP-writing libraries normalize/truncate NUL bytes in member names; the validator itself rejects the NUL byte.
- These changes improve validation and source handling only. They do not establish Drive archive access, source-data rights, official session dates, verified 281+47 membership, one-year history coverage, or model predictive performance. No canonical data promotion or training is authorized.


## 10. Work-session update — next data-pipeline priorities 81–90 (2026-11-25)

### Priority 81 — acquire and stage a bounded floorsheet sample

- The repository already has a one-session public-source smoke path for the Urek dataset. The documented 2024-01-02 run normalized **85,435 floorsheet rows** with zero parser rejects; this is a one-day parser/sample result, not full-history validation.
- The separate pinned acquisition workflow selects Urek revision \`11ef83a9c3cdbe78112f0245451cdc52bdb1a8f0\`, sample date \`2026-08-26\`, enforces per-file byte ceilings and acquires same-date index/SocrateAI comparison data.
- In this work session, the sample archive bytes were not downloaded or rehashed locally; raw sample SHA-256 and physical header review remain open. Do not represent the sample as reverified in this session.
- Dataset page checked on 2026-11-25: its preview displays the 11 source fields and rows dated 2024-01-02; its card declares MIT and states the source is compiled from public NEPSE data. It does not identify a primary endpoint or reproducible source chain.

### Priority 82 — verify sample source and provenance

Created [FLOORSHEET_SOURCE_PROVENANCE_REVIEW_2026-11-25.md](FLOORSHEET_SOURCE_PROVENANCE_REVIEW_2026-11-25.md).

- Urek: public publisher claim and MIT declaration located; exact upstream collection method/endpoint not documented in reviewed card.
- SocrateAI: public README and MIT licence file inspected; reviewed README does not document the original acquisition endpoint. Earlier matching overlap with Urek does not prove independent lineage.
- SamirWagle: inspected the scraper code. It explicitly requests \`https://merolagani.com/Floorsheet.aspx\`, paginates its table, and stamps each row with \`date.today()\`. This is a Merolagani-derived daily capture path, not evidence of historical trade dates for a backfill.
- YONEPSE source credits identify NEPSE's official API for live floorsheets and trailing-year index history, and SocrateAI for older index series. This is third-party source documentation, not an exchange API contract.
- Result: the candidate source chain is better documented, but independent lineage and upstream data rights remain unresolved.

### Priority 83 — map real source headers to the canonical contract

Added:
- \`backend/app/floorsheet_source_profiles.py\`
- \`backend/tests/test_floorsheet_source_profiles.py\`
- \`docs/FLOORSHEET_SOURCE_PROFILE_UREK_2026-11-25.md\`

Explicit Urek mapping: \`calculation_date\` → trade date; \`contract_no\` → contract ID; \`stock_symbol\` → symbol; \`buyer\` and \`seller\` → broker codes; and quantity/rate/amount → corresponding canonical values. The source-only fields \`time\`, \`sector\` and \`id\` are not fabricated into canonical fields; the immutable raw CSV retains them. Contract numbers are kept as strings. Five unit tests were added, including schema mismatch and synthetic adapter round-trip checks.

**Important limitation:** the mapping is marked \`publisher_schema_declared_raw_header_not_yet_reviewed\`. The tests use a synthetic fixture. A physical sample CSV header and hash must be checked before setting the source mapping to reviewed.

### Current execution state for priorities 81–90

| Priority | Status at this update |
|---|---|
| 81. Acquire bounded sample | Earlier one-day parser smoke exists; pinned sample bytes/hash not reverified in this session |
| 82. Verify source/provenance | Source-level review documented; independent lineage/rights unresolved |
| 83. Map source headers | Explicit profile and tests added; physical header verification pending |
| 84. Reconcile contracts/control totals | Not started in this sequence; reuse existing audit code after raw sample verification |
| 85. Verify broker-code coverage | Not started in this sequence |
| 86. Compare overlapping dates/sources | Prior 70-date archive comparison exists; rerun one-day row-level evidence after sample bytes are available |
| 87. Identify missing trading dates | Needs primary date-level NEPSE calendar; existing candidate dates remain unverified |
| 88. Verify active universe | Official dated 281 + 47 registry still missing |
| 89. Assess one-year / six-month coverage | Blocked on verified universe and session dates |
| 90. Produce source-backed readiness report | Final readiness remains blocked until priorities 84–89 are evidenced |

Commits for the new Urek source profile, tests and profile documentation:
- \`5b3a895b01a6e671f1d08808e55bd89bffdecedb\`
- \`3f1fc33a068d7194e0c75e7be33d4d03109a9216\`
- \`e7b80947ee8cbc8616b27845e51962270eb12155\`

The added unit-test commit has not yet exposed a GitHub status check through the current connector (combined status returned no check records). Do not claim CI passed until an actual workflow run is inspected.


### Priority 84 — contract reconciliation and independent control totals (engineering path implemented)

- Confirmed existing modules \`floorsheet_contract.reconcile_floorsheet_rows\`, \`floorsheet_sample_audit.build_floorsheet_sample_acceptance_report\`, and \`broker_aggregation.reconcile_source_control_totals\`.
- Extended \`backend/app/floorsheet_pipeline.py\` with optional independently sourced daily control totals.
- Controls are reconciled against **all parseable source contracts**, including duplicate and amount-exception contracts. This avoids comparing an independent daily total against the filtered subset used for broker-feature aggregation.
- With no independent controls, pipeline output is explicitly \`not_run\`; it does not claim a pass. With controls, contract count, gross amount and party-observation count are checked. Differences are reported without source repair.
- Integration tests added for an exact two-contract sample and a deliberate gross-amount control mismatch.

### Priority 85 — broker-code coverage and identity aggregation (engineering path improved)

- Confirmed existing \`floorsheet_broker_join.resolve_contract_brokers\` uses effective-dated identity links as of each contract's trade date, and existing \`broker_aggregation.aggregate_broker_observations\` retains unresolved observations.
- Found a grouping defect: distinct unresolved broker codes could be merged into a single null-entity bucket. Corrected the group key to retain unresolved \`source_id\` + \`source_broker_code\` separately.
- Verified canonical broker entities now aggregate across multiple source-specific broker codes, while their source codes remain listed in \`source_broker_codes\`. The source IDs and evidence IDs remain preserved.
- Added regression coverage for separate unresolved broker codes, merged verified canonical identities, and a Urek-style 11-column CSV fixture through the existing end-to-end pipeline.
- A separate duplicate adapter created during implementation was removed; the existing \`floorsheet_broker_join\` remains the single broker-party bridge.

Commits:
- Broker aggregation correction: \`b47d1bda71fa6a46f361eee13ad5485ce72156b3\`
- Broker aggregation regression tests: \`a8c93ed9f2b8a16e79946fbe6ff1b3381c8d443c\`
- Independent-control pipeline extension: \`444780b2e32d0aaf851791cf19531f77a04e8841\`
- Urek-schema integration and control-total tests: \`0a3d8b4c31e3fc7a3209ef131fb387f9b7c48352\`

### Updated priority state (work session 2026-11-25)

| Priority | Status |
|---|---|
| 81. Acquire bounded sample | Prior 2024-01-02 sample smoke evidence exists; no new physical sample bytes/hash verified in this work session |
| 82. Verify source/provenance | Source-level research recorded; independent upstream lineage and rights unresolved |
| 83. Map source headers | Urek profile and synthetic tests added; physical raw header/hash verification pending |
| 84. Reconcile contracts/control totals | Existing row reconciliation integrated with independent daily controls in the end-to-end pipeline; tests added; live sample control result still pending |
| 85. Verify broker-code coverage | Source-specific unresolved broker codes retained distinctly; verified cross-code broker aggregation and tests added; actual sample identity coverage remains unmeasured |
| 86. Compare overlapping dates/sources | Earlier 70-date comparison exists; new raw-sample comparison not rerun in this session |
| 87. Identify missing trading dates | Still blocked by a date-level primary NEPSE session calendar |
| 88. Verify active universe | Official dated 281-equity + 47-mutual-fund registry still missing |
| 89. Assess one-year / six-month coverage | Still blocked by verified universe and session calendar |
| 90. Produce source-backed readiness report | Engineering parts advanced; final coverage readiness report remains blocked by priorities 81, 86–89 evidence |

### Verification caveat

The repository connector returned no CI status records for the new test commits at the time of this update. The code and tests are committed to \`main\`, but **the new tests have not been confirmed as passing in GitHub Actions**. Do not count them as passed until an actual workflow run/job result is retrieved. No sample bytes, canonical data or model-training data were promoted by this work session.


## 11. Data acquisition and reconciliation pipeline — priorities 81–90 (2026-11-25)

### Priority 81 — bounded floorsheet sample acquisition

Acquired and fully inspected two pinned, same-date source CSVs for **2026-11-24**.

**SamirWagle / MeroLagani-derived file**
- Repository commit: \`e6160adc6bdf3d19562167388e3d9d4f645c455a\`
- Path: \`data/floorsheet/floorsheet_2026-11-24.csv\`
- Git blob SHA-1: \`22eaa891b30aac2fe4cf197053efa014953351c0\`
- Size: 3,538,179 bytes; SHA-256: \`2687b7ed6bc5ebd737fa459ca8dd620941bb3ec1da6613fbd620550495018f55\`
- 52,369 unique contracts; 347 symbols; quantity 14,662,346; gross amount NPR 5,551,668,556.66.
- 0 malformed rows, duplicate contract IDs, blank cells or quantity × rate vs amount exceptions. The scraper writes \`date.today()\` to the \`date\` field; the field is therefore capture-date evidence, not an exchange-supplied trade timestamp.

**SocrateAI same-date file**
- Repository commit: \`cfa92493e93211c7019a5cd0b2cbe7d400d9c4e3\`
- Path: \`floorsheet/floorsheet_2026-11-24.csv\`
- Git blob SHA-1: \`e7150873219d66a21345df2dfbd78f6c5a4b1152\`
- Size: 3,058,892 bytes; 52,387 unique contracts; quantity 14,670,177; gross amount NPR 5,553,019,249.46.
- The complete raw CSV payloads were retrieved and analyzed in memory; neither raw source was copied into the project repository because upstream lineage and rights remain unresolved.

Acceptance: **one-day sample acquired and pinned**. Historical completeness and licensing still require separate acceptance.

### Priority 82 — source provenance and rights

- Added \`docs/FLOORSHEET_SOURCE_PROVENANCE_REVIEW_2026-11-25.md\`.
- The pinned Samir scraper requests \`https://merolagani.com/Floorsheet.aspx\`, paginates the rendered source table and stamps \`date.today()\`. Its source route is traceable to MeroLagani, but its own README uses an “Educational” label and the pinned tree has no explicit LICENSE/COPYING file.
- SocrateAI's same-day copy is row-consistent with Samir plus 18 additional contracts; its original acquisition route has not yet been proven independent or primary.
- Neither repository's public licence label alone proves rights to every upstream record.
- Acceptance: **publisher and code provenance substantially traced; upstream independence and intended-use rights open**.

### Priority 83 — source header mapping

- Added the Urek 11-column profile and Samir 9-column observed profile in \`backend/app/floorsheet_source_profiles.py\`.
- Added profile tests and profile-specific documents. The raw \`time\`, \`sector\`, \`id\` and \`sn\` fields remain source-only and are not fabricated into canonical fields.
- Contract IDs are preserved as strings. The Samir \`date\` field remains provisional because it is scraper-generated. Urek mapping remains publisher-schema-declared until its physical sample header is checked.
- Acceptance: **mapping code added; Samir header observed; Urek physical header review open**.

### Priority 84 — independent daily contract/control reconciliation

- Extended \`backend/app/floorsheet_pipeline.py\` and \`backend/app/broker_aggregation.py\` to accept independent daily controls for contract count, party observations, quantity and gross amount.
- A control result is \`not_run\` when controls are absent. It does not silently pass. Available controls are compared exactly with Decimal values; mismatches are reported, not repaired.
- The one-day source comparison shows SocrateAI's quantity and gross amount match MeroLagani's indexed daily summary exactly. Samir's file does not.
- Acceptance: **single-day source-control comparison performed; repeated historical per-date controls still open**.

### Priority 85 — broker-code coverage and identity history

- The two 2026-11-24 files contain 91 distinct numeric broker codes across buyer and seller columns. All 91 match a number in the current CDSC List of Clearing Members (the CDSC directory also contains code 55, not used in this sample).
- Added \`data/reference/broker_code_crosswalk_candidates_2026-11-25.csv\` with 91 unique code rows, current CDSC names and explicit candidate-only identity status.
- Added \`docs/BROKER_CODE_COVERAGE_AND_IDENTITY_REVIEW_2026-11-25.md\` and artifact tests.
- Code 91 is Citizens Share Broker Limited, formerly CBIL Securities. Company financial statements record the name-change resolution on 2025-01-21 and registrar recording on 2025-04-01.
- Code 8 is listed as Brilliant Securities in the current directory; MeroLagani also shows a separate \`8_RWS\` Ashutosh branch listing. The records are not collapsed without effective-dated branch/legal-identity proof.
- The aggregation grouping defect fixed earlier in this batch keeps distinct unresolved source codes apart; evidence-backed canonical IDs can still combine multiple source codes.
- Acceptance: **91/91 number coverage for this date; no code is auto-promoted to a verified historical legal-entity link**.

### Priority 86 — contract-level overlapping-source comparison

For 2026-11-24:
- Samir: 52,369 contract IDs.
- SocrateAI: 52,387 contract IDs.
- Shared contracts: 52,369; exact shared-row matches: 52,369; shared field conflicts: 0.
- Samir-only contracts: 0; SocrateAI-only contracts: 18.
- The 18 extra SocrateAI contracts contribute exactly 7,831 shares and NPR 1,350,692.80, closing the difference to the MeroLagani page's published quantity and amount.
- Added a reusable contract-level comparator: \`backend/compare_floorsheet_source_csvs.py\`, its tests and a pinned-source workflow.
- Full evidence: \`docs/MEROLAGANI_FLOORSHEET_CAPTURE_AUDIT_2026-11-24.md\`.
- Acceptance: **one-day contract comparison complete; the same comparison has not yet been run over every shared date**.

### Priority 87 — missing trading dates and session calendar

- Added further primary/secondary source notes in \`docs/NEPSE_SESSION_CALENDAR_SOURCE_RESEARCH_2026-11-25.md\`.
- The 2022 NEPSE notice supports a weekly session regime, and secondary sources report an April 2026 weekday change, but a primary date-level exchange calendar with each open/closed date was not obtained.
- A missing archive file is not assumed to be a holiday; a present date file is not assumed to be a complete session.
- Acceptance: **blocked on primary NEPSE date-level calendar evidence**.

### Priority 88 — target security universe

- Added regulator-side catalogue evidence and limitations in \`docs/ACTIVE_UNIVERSE_SOURCE_RESEARCH_2026-11-25.md\`.
- SEBON MFS Approved, MFS Pipeline and Securities Registered catalogues were reviewed. These do not provide a single dated NEPSE trading list crosswalked to security ID, instrument type and lifecycle status.
- Project target remains 281 equities + 47 mutual funds, but is not independently verified as a dated exchange universe.
- Acceptance: **blocked on official dated NEPSE instrument/lifecycle register**.

### Priority 89 — one-year and six-month archive date-file assessment

Pinned repository tree counts:
| Date-file window | SocrateAI | SamirWagle | Shared | SocrateAI only | Samir only |
|---|---:|---:|---:|---:|---:|
| 2025-11-25 to 2026-11-25 | 228 | 179 | 157 | 71 | 22 |
| 2026-05-25 to 2026-11-25 | 115 | 119 | 107 | 8 | 12 |

These are file-date manifest counts, not verified trading-session counts and not per-security coverage. Neither date set is a superset of the other. The 2026-11-24 completeness difference demonstrates why filename/date inventory alone is insufficient.

- Assessment: \`docs/FLOORSHEET_ARCHIVE_DATE_COVERAGE_ASSESSMENT_2026-11-25.md\`.
- Acceptance: **date-file availability established; one-year/six-month session and security completeness not established**.

### Priority 90 — source-backed data readiness report

Created \`docs/NEPSE_DATA_PIPELINE_READINESS_2026-11-25.md\`.

**Readiness decision: REVIEW_REQUIRED.** The 2026-11-24 SocrateAI copy is the best current completeness candidate for that single date, and broker-code-number coverage is 91/91. Do not promote it to canonical or model-training data until upstream lineage/rights, official session calendar, dated target universe and repeated per-session/per-security controls are accepted.

### Verification caveat

New unit tests and workflows were added for the source profiles, independent controls, source comparison and 91-code crosswalk. The GitHub connector did not expose workflow run/status records for the new commits during this session. **The new tests are not claimed as passing** until an actual GitHub Actions run or a local reproducible test run is recorded. Earlier backend suite result of 464 passed tests predates this batch.

No raw floorsheet file was committed to the project repository, no source was selected as a canonical dataset for all dates, and no training data was promoted.


### Final CI verification — priorities 81–90

After correcting one case-sensitive assertion in \`test_broker_code_crosswalk_artifact.py\` (the official CDSC directory stores "CITIZENS" uppercase), the final code commit is:

\`4ae7d5d04e261f2a392840dfd61506bc98f4aa7f\`

Verified GitHub Actions:
- Backend suite: **497 tests passed** — [run 45553280566](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45553280566).
- Backend contract tests: **passed** — [run 45553280557](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45553280557).
- Integrated evidence audit: **passed** — [run 45553280453](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45553280453).
- Pinned-source comparison workflow: **passed** — [run 45553060979](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45553060979).
- Pinned Samir/MeroLagani sample-audit workflow: **passed** — [run 45551652712](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45551652712).

The earlier failures on commits before \`4ae7d5d\` were due to the case-sensitive test assertion and are superseded by the successful final runs above. No test or audit result changes the source-rights, official-calendar or official-universe blockers. The final data readiness status remains \`REVIEW_REQUIRED\`.


## 12. Multi-date floorsheet comparison — priorities 91–100 (2026-11-25)

The next batch moved the pipeline from a one-day contract comparison to a bounded, reproducible multi-date comparison.

### Completed in this work session

| Priority | Work | Result |
|---|---|---|
| 91 | Add manifest-driven multi-date contract comparison | Implemented in `backend/compare_floorsheet_manifest.py`; emits per-date comparisons and aggregate status |
| 92 | Acquire pinned overlapping archive files | Added `backend/acquire_floorsheet_overlap.py`; selects bounded date overlap from pinned repository trees |
| 93 | Verify source payload identity | Recomputes Git blob SHA-1 before parsing and records payload SHA-256 in manifest; path traversal, hash mismatch, duplicate dates and invalid dates fail closed |
| 94 | Enforce manifest date consistency | Both source row-date fields must match the manifest date; mismatches are retained as review failures |
| 95 | Execute ten-date source comparison | Latest 10 common dates in the one-year candidate window acquired and compared |
| 96 | Quantify repeated source asymmetry | 571,619 shared contracts matched exactly; SocrateAI had 262 additional contracts; zero Samir-only contracts; zero shared-row field conflicts |

### Ten-date execution evidence

Dates: 2026-10-28, 2026-10-29, 2026-10-30, 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-19, 2026-11-20 and 2026-11-24.

- Samir: 571,619 contracts.
- SocrateAI: 571,881 contracts.
- Shared IDs and exact shared-row matches: 571,619.
- SocrateAI-only: 262; Samir-only: 0; shared conflicts: 0.
- SocrateAI quantity surplus: 187,674 shares.
- SocrateAI gross-turnover surplus: NPR 19,958,116.86.
- Both sources: zero malformed rows, duplicate contract IDs and quantity-rate-amount formula exceptions in this sample; all row dates match the manifest dates.
- These are source-to-source differences, not independently verified missing-trade counts. No independent daily controls were supplied for these ten dates.

Detailed report: `docs/FLOORSHEET_MULTI_DATE_OVERLAP_AUDIT_2026-11-25.md`.

Workflow and artifact:
- Multi-date workflow [run 45596074299](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45596074299) passed.
- Backend suite [run 45596074194](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45596074194): **506 tests passed**.
- Artifact ID `15013057991`; ZIP SHA-256 `c0c0153df5534876fa3346ddbf3e66ec94f42ad36e3a3181bfde0a449d301c6a`.
- Report SHA-256 `5c743bec5e0535817304e142e88fa8942d4f2b411cea42e17da3ed10eebab15e`.
- Manifest SHA-256 `14fe0a9cf4c0298a6b1c7b93f53bef1f7f5f27731357571c23e0f3d76563df81`.

### Remaining priorities in this batch

| Priority | Next action | Acceptance requirement |
|---|---|---|
| 97 | Build a per-date exception ledger for the 262 source-only contracts | **Complete:** 262 hash-linked SocrateAI-only rows; all unresolved and no auto-resolution |
| 98 | Compare broker-code distributions and code presence across the ten dates | **Complete:** same 91-code union across both archives; each date's code set matches; no legal-identity inference |
| 99 | Compare observed symbols against a dated official target register | **Partial:** NEPSE stock-list and SEBON approved/pipeline evidence refreshed; dated 281 + 47 exchange register still unavailable |
| 100 | Extend the bounded sample to all shared one-year dates and issue an updated readiness decision | **Partial:** 100 of 157 shared date files compared in four batches; one published daily control passes SocrateAI and fails Samir; 57 dates remain |

**Readiness remains REVIEW_REQUIRED.** The multi-date result improves source-comparison evidence but does not resolve source rights/lineage, the primary NEPSE session calendar, the dated 281-equity + 47-mutual-fund registry, or independent daily control totals. No canonical data or model-training data was promoted.


### Priority 97 — hash-linked exception ledger

- Added `backend/build_floorsheet_source_exception_ledger.py` and regression tests.
- The bounded overlap workflow now creates JSON and CSV ledgers for source-only rows and shared-field conflicts, linked to both source revisions and both file hashes.
- For this ten-date run: **262** exceptions, all `right_source_only` / SocrateAI-only; zero conflict entries; all remain unresolved.
- Artifact [15012988544](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45596489553) contains the report, manifest and exception ledger. ZIP SHA-256: `2433f2b88396f5461efefb60096a766d15c39a0943f28e6d8f42655476fc0056`.
- Backend suite: **509 tests passed** [run 45596489636](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45596489636); contract tests and integrated evidence audit also passed [run 45596451411](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45596451411) and [run 45596451157](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45596451157).

Priorities 98–100 remain open: cross-date broker-code distribution, dated official instrument-universe reconciliation, and expanding from the 10-date pilot to all shared one-year dates with independent controls.


### Priority 98 — broker-code coverage across the ten-date sample

- Added `backend/analyze_floorsheet_broker_code_coverage.py` and tests.
- The ten-date run found the same **91 distinct raw broker codes** in both archives; no code appears in only one publisher's files.
- Each date has identical buyer/seller code presence across sources. Six dates contain 91 codes; four dates (2026-11-02 to 2026-11-05) contain 90.
- Activity counts are retained per date, source, side and raw broker code. No legal identity is inferred.
- Artifact [15013881435](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45596771362) contains the code-coverage JSON and activity CSV. ZIP SHA-256: `dfd2d18a5266421e10394affe77619551da2afbaed79a20e385471c623214fc9`.
- Backend suite: **512 tests passed** [run 45596771034](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45596771034).

Priority 99 remains focused on the official dated target-security register; priority 100 remains the bounded expansion to the complete one-year shared-date set with independent controls.


### Priority 99 — official target-universe evidence refresh (partial)

- Refreshed NEPSE's official stock-list evidence: the indexed snapshot is dated 2026-10-15 and reports 349 scrips traded in that session. This is a mixed-market daily trading count, not a 281-equity + 47-fund register.
- Retrieved the official SEBON MFS Approved PDF dated 2026-10-28 and MFS Scheme Pipeline PDF dated 2026-10-30. These show approval/registration and pipeline events, including open-end and closed-end schemes, but do not prove current NEPSE listing/trading status.
- Secondary sources disagree on listed-fund counts (45 trading in one 2026-11-08 report vs 43 in a 2026-11-24 directory); neither is authoritative.
- The 2026-11-24 floorsheet sample has 347 distinct symbols, 19 above the arithmetic 328-symbol target. No symbol is discarded or relabeled from that difference.
- Updated source research: `docs/ACTIVE_UNIVERSE_SOURCE_RESEARCH_2026-11-25.md`.

Priority 99 remains partial until a dated NEPSE security-ID / instrument-type / lifecycle export is captured and reconciled. Priority 100 remains the bounded expansion to all shared one-year dates with independent controls.


### Priority 100 — 30-date expansion and cumulative 40-date audit (partial)

- Added deterministic `--skip-latest` batching to avoid repeating the same dates.
- Compared the 30 shared dates immediately preceding the first ten-date pilot (2026-09-02 through 2026-10-27).
- Results: 1,489,600 shared contract rows matched exactly; SocrateAI had 1,203 additional contracts; zero Samir-only rows and zero shared-row conflicts.
- Combined latest 40 shared dates: 2,061,219 Samir rows; 2,062,684 SocrateAI rows; 1,465 SocrateAI-only rows; zero Samir-only rows; zero shared-row conflicts; quantity surplus 1,391,155 and gross-turnover surplus NPR 95,442,892.48.
- Broker-code coverage remained identical: same 91-code union across both archives, with identical per-date code sets.
- Workflow [45597195384](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45597195384) passed; backend suite [45597195251](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45597195251) passed with **513 tests**.
- Artifact [15014345535](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45597195384) includes the 30-date comparison, manifest, 1,203-row exception ledger and broker-code activity evidence.

The full one-year candidate overlap contains 157 common date files. **40/157 have now been compared**; 117 remain. Independent daily controls, official session calendar and official 281 + 47 instrument register remain open. No canonical data or training data has been promoted.


### Priority 100 — third 30-date batch; 70/157 shared dates compared

- Compared the next 30 older shared date files: 2026-07-17 through 2026-09-01.
- Samir: 1,649,223 physical rows but 1,648,223 unique contract IDs; SocrateAI: 1,650,258 rows/unique IDs.
- Shared exact contracts: 1,648,223; SocrateAI-only: 2,035; Samir-only: 0; shared conflicts: 0.
- Raw quantity and turnover surplus: 1,994,322 shares and NPR 1,756,482,535.19.
- A duplicate physical-row ledger isolated **1,000 duplicated contract IDs** in Samir's 2026-07-17 file. Each appears twice; all 1,000 pairs have identical transaction fields excluding source sequence `sn`. The duplicate extra rows represent 182,280 shares and NPR 89,427,317.60 in raw Samir totals. Both rows remain preserved and unresolved; no auto-deduplication.
- Broker-code coverage remains the same 91-code union with no source-only codes and identical per-date sets.
- Workflow [45598359940](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45598359940) passed; backend suite [45598359945](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45598359945) passed with **516 tests**; contract tests and integrated evidence audit passed.
- Artifact [15014282629](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45598359940) contains the 30-date comparison, source exception ledger, broker activity report and physical-row duplicate ledger.

Cumulative latest 70 common dates: 3,709,442 shared exact contract rows, 3,500 SocrateAI-only contracts, zero Samir-only contracts, zero shared conflicts, and 1,000 Samir duplicate extra physical rows. Raw totals show 3,385,477-share and NPR 1,851,925,427.67 SocrateAI surplus, with the Samir duplicate rows still included.

**87 of the 157 shared date files remain unprocessed.** The complete 157-date set is still not equivalent to verified exchange sessions, and independent daily control totals plus the official dated 281 + 47 security register remain blockers.


### Priority 100 — fourth 30-date batch; 100/157 shared dates compared

- Fourth batch: 2026-06-05 through 2026-07-16.
- Samir 1,619,124 rows; SocrateAI 1,668,638 rows; 1,619,124 shared exact contracts; 49,514 SocrateAI-only contracts; zero Samir-only and zero shared conflicts.
- 48,917 of the 49,514 source-only contracts occur on 2026-06-24, where Samir has exactly 24,000 rows and SocrateAI has 72,917.
- Added a sourced independent control for 2026-06-24: quantity 10,777,582, transaction count 72,917, gross amount NPR 4,418,607,486.62. SocrateAI passes all three exact checks; Samir fails all three.
- Source evidence is documented in `docs/INDEPENDENT_DAILY_CONTROL_CROSSCHECK_2026-06-24.md` and pinned in `data/independent_controls/floorsheet_daily_controls_2026-11-25.json`.
- Overall readiness remains REVIEW_REQUIRED because one source fails the daily control, other dates lack controls, and source lineage/rights and official session/universe records remain open.
- Workflow [45599320707](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45599320707) passed; backend suite [45599320697](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45599320697) passed with **517 tests**.

Cumulative latest 100 shared dates: 5,328,566 shared exact contract rows, 53,014 SocrateAI-only contracts, zero Samir-only contracts, zero shared conflicts and 1,000 Samir duplicate extra physical rows. Raw totals show a SocrateAI surplus of 11,182,588 shares and NPR 7,159,881,183.48.

**57 of 157 common date files remain.** Only one date has a published daily control attached; no canonical data or model-training data has been promoted.


### H. Priority 92 follow-up — Yonepse 2026-11-24 payload retrieved; independence unresolved

- Retrieved and parsed `Shubhamnpk/yonepse/data/floor_sheet/daily/2026-11-24.json` through GitHub Contents API.
- 52,387 unique contracts; recomputed quantity 14,670,177 and turnover NPR 5,553,019,249.459984 match the payload summary.
- Exact comparison against SocrateAI pinned commit `cfa92493e93211c7019a5cd0b2cbe7d400d9c4e3`: 52,387/52,387 contract IDs and buyer/seller/quantity/rate/amount fields match; no row conflicts.
- Comparison against Samir pinned commit `e6160adc6bdf3d19562167388e3d9d4f645c455a`: all 52,369 Samir contracts match; Yonepse has 18 additional contracts; no shared-field conflicts.
- This is not independent confirmation because the exact Yonepse–SocrateAI match may reflect shared upstream data or copying/derivation. Stock-ID-to-symbol mapping was not validated.
- Payload content was retrieved in-session but not stored as a pinned raw artifact and no independent SHA-256 was computed. Google Drive remains disabled by workspace admin; Hugging Face candidate remains metadata-only.
- Updated report: [Priority 92 acquisition status](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/blob/main/docs/PRIORITY_92_THIRD_SOURCE_ACQUISITION_STATUS_2026-11-25.md), commit `1ed3f610255da3bff9dd72b63b4cad8c2f277bd6`.

**Priority 92 state: partially complete for one-day retrieval and reconciliation; not complete for durable byte pinning, independent source lineage, historical coverage or rights. No canonical promotion.**

- Yonepse file is now pinned to file commit `1bfa798e84c7170f826e473e7e1ec3957c81966c`, tree `33e7fc54f0b225e92d148f0ef362fbb67045abcd`, Git blob SHA-1 `2a758194c470048e3b22aefc8954365397d9c48d`, size 3,037,252 bytes. Re-fetch at the pinned commit reproduces the 52,387-row summary. Independent SHA-256 and local raw-byte retention remain open. Priority 92 report updated again at commit `32dbea91e8fae817f4419a954cd928fcdf1e1e5d`.

### I. Priority 93 — Yonepse reference mapping audit

- On the pinned 2026-11-24 Yonepse payload, 350 distinct stock IDs were observed; 346 mapped through the same-commit community securities registry, four remained unmapped (`8111`, `469`, `700`, `661`).
- Mapped traded instruments comprised 279 Equities, 43 Mutual Funds and 24 Non-Convertible Debentures. The debentures are retained for raw audit only and excluded from the active target scanner universe. These are traded IDs on one date, not proof of full target-universe membership.
- 91/91 observed buyer/seller broker codes mapped to `brokers.json.memberCode`; all matched directory entries were marked active in that snapshot. This is a current directory candidate, not historical legal-identity proof.
- Report: [Priority 93 Yonepse reference mapping audit](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/blob/main/docs/PRIORITY_93_YONEPSE_REFERENCE_MAPPING_AUDIT_2026-11-25.md), commit `7275800d84e26b09ae978a61d372e53f33941d3d`.
- Official dated instrument registry, four unresolved stock IDs, and effective-dated broker identity remain open. No canonical promotion.


## Work-session update — 2026-11-26 (connected GitHub review)

### Verified corrections and actions

1. **SocrateAI floorsheet audit report — existing artifact verified, prior empty-file claim corrected.**
   - Historical-data-vault workflow run: `45419878883`, completed successfully.
   - SocrateAI audit step: 120 expected / 120 acquired / 120 audited dates; 6,407,328 rows; zero invalid days; zero file errors; status `complete_row_validated_window`.
   - The committed `data/reports/socrateai-floorsheet-window-audit.json` blob is 1,126,238 bytes. A content-fetch response was empty because the file exceeds the connector's retrieval limit; the Git tree confirms the non-zero blob size.
   - Corrected automation issue #2 with this evidence. Its first acceptance criterion (non-empty machine-generated audit report) is satisfied. Calendar, missing-date, index-anomaly, provenance-independence and rights gates remain open.

2. **Daily floorsheet collector — dependency root cause isolated; repair proposed, not yet production-verified.**
   - Latest scheduled run `45607824763` failed before network access with `ModuleNotFoundError: No module named 'nepse'`.
   - Workflow installed PyPI `nepse-scraper`, which is not the upstream package that exports `from nepse import AsyncNepse`; it also used Python 3.10 although the upstream NepseUnofficialApi project requires Python >=3.11.
   - Open PR: https://github.com/jaljala044/nepse-automation/pull/3. It switches to Python 3.11, pins the upstream client to commit `180a550c60f1959983b854659e650a4c189a3c0f`, and adds an import smoke-test workflow.
   - The PR has not yet been executed in CI or merged. No live NEPSE fetch or Google Sheets write is claimed. TLS verification remains enabled. Staged worksheet replacement, raw-response hashing and session-date verification remain required before production approval.

3. **Active-equity universe — third discrepancy identified and documented.**
   - The 2026-11-26 company-list CSV has 281 rows but 278 unique active-equity symbols: USLB is repeated once and SYPNL twice.
   - The 278 unique symbols exactly match the 278-symbol equity candidate list.
   - The separate 281-symbol provisional OHLCV coverage set differs by NESDO, ULBSL and YMHL.
   - The 2026-11-25 security snapshot records status A and IDs NESDO/8041, ULBSL/8063 and YMHL/9342. That snapshot does not independently prove their instrument type or lifecycle dates.
   - Documentation correction merged in main via PR #16, merge commit `ca33e16ce84bcb393ba760d7f46eff1fbcaa6be7`. These three remain candidates, not canonical universe promotions.

### Data-safety statement

No raw OHLCV or floorsheet records were changed in this work session. The owner-finalized 2025-07-28 records for BGWT, MEHL, RAWA, RHGCL and ULHC remain authoritative and unchanged. No canonical data promotion or P2 model-training approval is made.

### Next execution priorities

1. Verify instrument type and effective lifecycle evidence for NESDO, ULBSL and YMHL; obtain a complete row-level official instrument register rather than relying on the duplicated rendered table.
2. Run and inspect the dependency smoke test for automation PR #3, then address the collector's staged-write/raw-capture/session-date safeguards before any production run.
3. Continue the 616-session calendar recovery and primary NEPSE notice capture.
4. Continue the OHLCV exception and corporate-action review without overwriting raw values or owner-finalized records.
5. Continue floorsheet source lineage, missing-date and index-anomaly adjudication; keep canonical promotion blocked until all gates pass.


## Work-session update — 2026-11-26 (Priority 94 equity classification)

- Reviewed the three symbols that differ between the 278-symbol candidate list and 281-symbol provisional OHLCV coverage set: NESDO, ULBSL and YMHL.
- ShareSansar company profiles identify NESDO and ULBSL as microfinance-sector companies with listed shares, and YMHL as a hydropower company with listed shares. ShareSansar's YMHL notice records NEPSE listing on 2026-06-19 and trading commencement on 2026-06-22. NEPSE's stock-list page also included all three symbols in its 2026-10-15 snapshot.
- Microfinance is a sector, not a mutual-fund instrument classification. NESDO and ULBSL are company-share equities, not mutual funds. YMHL is a hydropower equity.
- Report: [Priority 94 NESDO/ULBSL/YMHL equity classification evidence](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/blob/main/docs/PRIORITY_94_NESDO_ULBSL_YMHL_EQUITY_CLASSIFICATION_2026-11-26.md), commit `a458485be6c4c1d62de10959be24bf966435389e`.
- **Disposition:** approved-provider evidence supports all three as equity inclusion candidates. Canonical promotion remains blocked pending dated symbol-to-security-ID reconciliation and effective lifecycle evidence; 2026-11-25 snapshot IDs NESDO/8041, ULBSL/8063 and YMHL/9342 are not yet a complete historical security master. No canonical universe or raw OHLCV/floorsheet data changed. No P2 training approval.

### Updated next execution priorities

1. Reconcile NESDO/8041, ULBSL/8063 and YMHL/9342 against dated security-master evidence and the active-equity universe's as-of date; then correct the candidate universe if the identity mapping is validated.
2. Execute and inspect automation PR #3 dependency smoke test; then implement staged writes, immutable raw-response capture, session-date checks and end-to-end validation before production.
3. Continue the 616-session calendar recovery and primary NEPSE notice capture.
4. Continue OHLCV exception and corporate-action review without overwriting raw values or owner-finalized records.
5. Continue floorsheet source-lineage, missing-date and index-anomaly adjudication; keep canonical promotion blocked until all gates pass.


## Work-session update — 2026-11-26 (automation PR #3 CI check)

- Rechecked [automation PR #3](https://github.com/jaljala044/nepse-automation/pull/3), "Fix floorsheet collector NEPSE client dependency". It remains open, unmerged, and marked mergeable by GitHub.
- The PR-head dependency-check workflow run 45803065619 completed with conclusion failure. The associated job 139851025320 is also failed.
- The GitHub job-steps endpoint returned an empty list and the job-log download returned a BlobNotFound/404 response. Therefore the failure cause is not established; do not assume the dependency pin or import itself is wrong.
- Safety decision: do not merge PR #3 or claim the smoke test passed. Obtain a rerunnable/retained diagnostic run and inspect the exact failing step before changing the dependency or enabling production collection. Even after the import test passes, staged writes, immutable raw-response capture, session-date validation and live end-to-end verification remain production gates.
- No live NEPSE request, Google Sheets write, raw-data change, or canonical promotion was performed.

### Next execution priorities (revised)

1. Diagnose the failed dependency-check run for automation PR #3; rerun or add a minimal diagnostic workflow that preserves step output, then only proceed when the import check passes.
2. Reconcile the three equity inclusion candidates NESDO/8041, ULBSL/8063 and YMHL/9342 against dated security-master evidence and the active-equity universe's as-of date.
3. Continue the 616-session calendar recovery and primary NEPSE notice capture.
4. Continue OHLCV exception and corporate-action review without overwriting raw values or owner-finalized records.
5. Continue floorsheet source-lineage, missing-date and index-anomaly adjudication; keep canonical promotion blocked until all gates pass.


## Work-session update — 2026-11-26 (P1 calendar evidence expansion)

- Expanded the secondary-source cross-check for the two 616-date candidates missing from the pinned SocrateAI index archive: 2025-04-03 and 2026-11-20.
- For 2025-04-03, added HimalPress and Expert Nepal historical index-table records alongside Kathmandu Post. For 2026-11-20, added Nepse Decode's date-stamped daily summary and a NepseTrading date-specific close report alongside NepseIQ and ShareSansar.
- Machine-readable cross-check updated in commit `3b96c0783426fe776c20ba6decf0faefd4615e8a`; detailed recovery report updated in commit `662b12bef6673666ff3e36a63e64d2186d909ab1`.
- This increases secondary corroboration but does not satisfy the primary NEPSE date-by-date evidence requirement. All 616 dates remain candidate_unverified; zero canonical dates promoted; exact identity with the original extraction list remains unresolved; P2 training remains blocked.


## Work-session update — 2026-11-26 (historical equity identity)

- Expanded evidence for NESDO, ULBSL and YMHL: dated listing and first-trading timelines plus multiple provider classifications now recorded in `data/reference/nepse_equity_candidate_additions_2026-11-26.json` (commit `b78a9fca080b0763d8ffdcae2d6e1e826ab5ae5c`).
- Added detailed assessment and guardrails to `docs/UNIVERSE_AND_SYMBOL_RECONCILIATION_REVIEW_2026-11-26.md` (commit `d3c7cdd5f03d12120347888360cd8247f1ffa5dc`).
- NESDO and ULBSL are microfinance-sector equities, not mutual funds; YMHL is a hydropower equity. Listing dates are NESDO 2022-03-27, ULBSL 2022-05-26, YMHL 2026-06-19. First trading dates recorded as 2022-03-28, 2022-05-27 and 2026-06-22 respectively.
- Their security IDs (8041, 8063, 9342) are supported by the 2026-11-25 snapshot and 2026-11-19 OHLCV capture. This does not prove unbroken historical stable-ID continuity or complete 281-member membership.
- No raw OHLCV data or owner-finalized historical records changed; canonical manifest promotion remains blocked pending complete dated universe reconciliation and source-provenance gates.


## Work-session update — 2026-11-26 (collector CI diagnostics)

- Automation PR #3 remains open and unmerged. Its dependency-check run `45803065619` and rerun both concluded failure; the available GitHub job-step/log endpoints returned no diagnostic content, so the failing step remains unknown.
- Added verbose dependency-install diagnostics, runner version capture, pinned-commit reachability check, package metadata/import checks, and an always-uploaded 14-day diagnostics artifact in automation commit `323c7c1e9906e26a8418ed47ca4a0fbce7ea9d94`.
- Posted the diagnostic follow-up to [automation PR #3](https://github.com/jaljala044/nepse-automation/pull/3). The new commit has not yet produced a visible workflow run in the available PR-run query. Do not mark dependency validation passed or merge the PR.
- Collector remains blocked from production scheduling: replace-in-place sheet writes, date validation against returned records, immutable raw response retention/hash, and live end-to-end verification are still required.


## Work-session update — 2026-11-26 (Priority 95: four Yonepse IDs resolved)

- Resolved all four previously unmapped stock IDs from the dated 2026-11-25 security-ID snapshot:
  - 8111 → HIDCLP — Hydorelectricity Investment and Development Company Limited Promoter
  - 469 → NIMBPO — Nepal Investment Mega Bank Ltd. Promoter Share
  - 700 → HEIP — Himalayan Everest Insurance Limited Promoter
  - 661 → NMLBBLP — Nerude Mirmire Laghubitta Bittiya Sanstha Limited Promoter
- All four are marked active in the snapshot and have OHLCV files, but their security names explicitly identify promoter/promoter-share instruments. Do not silently treat them as ordinary public-share universe members.
- Mapping coverage for the four previously unmapped IDs is now 4/4 at the 2026-11-25 snapshot level. Effective-dated historical identity and promoter-share inclusion policy remain open.
- Detailed report: [Priority 95 unmapped Yonepse IDs resolved](docs/PRIORITY_95_UNMAPPED_YONEPSE_IDS_RESOLVED_2026-11-26.md), commit `cd08a1c4af0b7196f2fd76e464886df84c38509b`.
- No raw floorsheet/OHLCV records changed; no canonical target-universe or training-data promotion.



## Work-session update — 2026-11-26 (Priority 96: promoter-share classification guardrail)

- Added `promoter_share` as an explicit recognized non-target instrument class in both instrument-manifest and universe-snapshot validation.
- Promoter-share rows remain available for lifecycle/audit retention but are excluded from equity/mutual-fund target counts; the snapshot validator rejects any promoter-share row marked in-scope.
- Added regression tests for audit retention, exclusion from active targets and rejection of target promotion.
- Report: `docs/PRIORITY_96_PROMOTER_SHARE_CLASSIFICATION_GUARDRAIL_2026-11-26.md`.
- This is a validator-only change. No promoter-share ticker was added to the canonical universe; no raw OHLCV/floorsheet data changed; no training-data promotion.
- Tests are committed but await CI execution; do not claim they pass until a workflow confirms.


## Work-session update — 2026-11-26 (Priority 97: merger timeline evidence expansion)

- Added source-backed joint-transaction start dates for six equity predecessor symbols in `data/reference/nepse_historical_identity_evidence_2026-11-26.json` (commit `31d14f61908c2c71c75a3dbde088dbe25b39c650`):
  - BPW → Samudayik Laghubitta: 2024-03-06 (24 Falgun 2080).
  - MMFDB and NLBBL → Nerude Mirmire Laghubitta: 2024-03-13 (30 Falgun 2080).
  - JALPA and KLBSL → Matribhumi Laghubitta: 2024-07-11 (27 Ashad 2081).
  - MKLB → Samata Gharelu Laghubitta: 2024-07-08 (24 Ashad 2081).
- Sources include ShareSansar merger/listing notices and Merolagani's Matribhumi merger announcement. The dates describe joint corporate operations, not proven last-trading/first-trading boundaries or stable-ID validity windows.
- The JSON continues to mark `effective_date_verified=false` and `stable_id=null`; no historical prices were spliced, no aliases renamed, and no raw data changed.
- Next step: obtain exchange suspension/resumption notices and effective-dated security IDs for these predecessor/successor pairs. Do not promote identity intervals until those records are corroborated.


- Follow-up to Priority 97: added joint-operation dates for SABSL/SDLBSL → SMPDA (2024-07-14), SAMAJ → GBLBS (2025-10-19), and SFCL → PFL (2026-07-10), with secondary evidence links. Data commit `c1f5129b7e9658698621fb866ed9a88036e12ae6`; report commit `18fde7c6f07d4b3237df2911c02b5aaf4f8dd1ad`.
- Nine merger predecessor symbols now have documented joint-operation dates across the two Priority 97 batches. These remain corporate-operation dates, not verified exchange-trading boundaries or stable-ID intervals. `stable_id` remains null and `effective_date_verified` remains false; no raw history or canonical manifest changed.


## Final closure review — 2026-11-26

**Disposition: NOT CLOSED — release/production gates remain open.** This is an explicit closure assessment, not a claim that the whole NEPSE AI Scanner Pro is finished.

### Completed in this work session
- Priority 96 promoter-share classification guardrail committed; promoter-share records can be retained as non-target audit rows.
- Priority 97 merger timeline evidence expanded for nine predecessor symbols. Joint-operation dates are recorded, but not treated as exchange trading boundaries or stable-ID intervals.
- Automation safety containment committed to `jaljala044/nepse-automation` (`4b245c4db3dedc1603e676132060d1a45e2cda2d`): scheduled floorsheet writes removed; manual workflow is gated by repository variable `NEPSE_FLOORSHEET_PRODUCTION_ENABLED == 'true'`; Python upgraded to 3.11; unrelated `nepse-scraper` dependency replaced by pinned upstream client and import smoke test added. This is a fail-closed containment measure, not production readiness.

### Still open — cannot honestly mark complete
1. **CI validation:** Priority 96 tests have not been confirmed by a successful GitHub Actions run. The automation dependency PR #3 remains open and unmerged; its latest recorded diagnostic run failed without retrievable step logs.
2. **Floorsheet collector safety:** `fetch_floorsheet.py` still clears the final worksheet before upload and writes directly to the destination. Staging/verification, immutable raw response/hash, idempotency, and response-session-date validation are not implemented. Production variable must remain unset.
3. **Historical equity identity:** nine predecessor symbols have joint-operation dates, but exact last trading dates, successor first trading dates and effective-dated security IDs remain unresolved. The records retain `stable_id: null` and `effective_date_verified: false`.
4. **Session calendar:** 616 candidate session dates remain unverified against a complete date-level primary exchange calendar; two more dates have secondary corroboration only.
5. **Canonical universe:** exact 281-equity membership and full dated lifecycle evidence are not yet verified. Do not promote the candidate list to canonical.
6. **Data quality and governance:** 1,331 invalid OHLC rows and eight cross-source conflicts remain quarantined; floorsheet provenance/coverage and data rights remain unresolved; no final point-in-time/no-lookahead release validation exists.

### Closure rule
Project may be marked closed only after each open gate has a committed evidence artifact, passing automated validation where applicable, an explicit disposition, and no unresolved production safety issue. Until then, status remains **engineering/evidence work in progress; production and model-training promotion blocked**.

### Immediate safety instruction
Keep `NEPSE_FLOORSHEET_PRODUCTION_ENABLED` unset. Do not merge automation PR #3 or enable unattended writes until the dependency check passes and the collector is made non-destructive and independently validated.


### Next-step execution — merger trading-suspension evidence (2026-11-26)
- Added explicit secondary-source trading-suspension effective dates for BPW (2024-03-06), MMFDB/NLBBL (2024-03-13), SAMAJ (2025-10-19), and SFCL (2026-07-10) to `data/reference/nepse_historical_identity_evidence_2026-11-26.json`.
- Each record includes the source URL and interpretation basis. These dates are not labelled as last-trading dates.
- Data commit: `ba06db49fac96999da8f92a105bfac240b379c6e`.
- Report update: `a3f626dcd4f5396a9e57e029dd0abf20d274bbcb`.
- Evidence: ShareSansar notices dated 2024-03-06, 2024-03-12, 2025-10-17 and 2026-07-09 respectively.
- JALPA/KLBSL and MKLB/SAMATA suspension-effective dates remain unresolved. Last actual trade dates, successor first trade dates and effective-dated security IDs remain open for all affected merger groups. No stable IDs or canonical mappings were promoted.


## Priority 97 follow-up — predecessor last-trade evidence (2026-11-26)

Added secondary historical last-recorded-trade evidence for JALPA (2024-07-10), KLBSL (2024-07-10), and MKLB (2024-07-07) to `data/reference/nepse_historical_identity_evidence_2026-11-26.json`. JALPA/KLBSL successor MATRI shares were reported listed 2024-08-12 and available for trading 2024-08-13. Sources include Laganilab, Merolagani, and NepseAlpha; the detailed evidence and interpretation are in `docs/PRIORITY_97_HISTORICAL_EQUITY_MERGER_TIMELINES_2026-11-26.md`.

These are secondary-source observations, not exchange-primary certified lifecycle intervals. No stable IDs were populated, no price history was spliced, and no raw OHLCV/floorsheet data changed. Priority 97 remains open pending dated security-ID validity evidence, raw history boundary checks, and equivalent last-trade evidence for remaining predecessor groups.


## Priority 97 follow-up — OHLCV boundary validation (2026-11-26)

Read-only OHLCV boundary inspection completed for JALPA, KLBSL, MATRI, MKLB and SMATA in `nepse-smc-data` and `nepse-history-starter`. All 17 merger-set CSV blobs present in both repositories have identical SHA-1 blob IDs and file sizes; the archives therefore replicate the same files and do not constitute independent source confirmation.

Observed: JALPA and KLBSL end on 2024-07-10; MATRI begins 2024-08-13. MKLB ends 2024-07-07, while SMATA's existing series begins 2024-03-04, predating the acquisition integration. This confirms the acquisition case is not a simple predecessor-to-new-successor concatenation. Detailed rows, hashes and dispositions are in `docs/PRIORITY_97_HISTORICAL_EQUITY_MERGER_TIMELINES_2026-11-26.md`; JSON observations are in `data/reference/nepse_historical_identity_evidence_2026-11-26.json`.

No raw OHLCV data was modified. The boundary check validates the archive contents only; it does not certify NEPSE-origin data, security-ID continuity, or effective-dated legal identity. `stable_id` remains null and `effective_date_verified` false. No history splice or canonical/training promotion is authorized.


## Priority 97 follow-up — expanded OHLCV boundary review (2026-11-26)

Extended read-only predecessor OHLCV boundary review to BPW, MMFDB, NLBBL, SAMAJ, SFCL, SABSL and SDLBSL. BPW has a nonzero-volume row on the reported suspension-effective date (2024-03-06), so notice timing must be reconciled before asserting last trade. MMFDB/NLBBL files end 2024-03-12; SFCL ends 2026-07-09. SABSL/SDLBSL files extend to 2024-07-13 but rows on 12–13 July repeat the 11 July OHLCV exactly. SAMAJ's rows on 17–18 October 2025 repeat 16 October exactly. Repeated terminal rows must not be treated as actual trades without session evidence.

Successor series SLBSL, GBLBS and PFL already existed before the merger integration events; they are not newly-started ticker histories. NMLBBL and SMPDA file starts are 2024-05-19 and 2024-08-18 respectively, but file starts alone do not establish legal first trading dates. Full row-level notes are in the Priority 97 report and JSON evidence. No raw data was edited, no price histories were spliced, and canonical/training promotion remains blocked pending independent source lineage, exchange-session confirmation and dated security-ID validity.


## Priority 97 follow-up — successor security-ID snapshot reconciliation (2026-11-26)

Attached dated 2026-11-25 successor security-ID observations from `data/reference/nepse_security_id_snapshot_2026-11-25.csv`: SLBSL 2804, NMLBBL 396, MATRI 694, SMATA 2761, SMPDA 2896, GBLBS 583, PFL 236. These are current snapshot observations only and do not prove historical ID validity or continuity with predecessor instruments. Predecessor symbols remain unresolved in `nepse_unmatched_symbol_review_2026-11-26.csv`; no predecessor IDs inferred, no stable IDs populated, and no history splice or canonical/training promotion performed. See Priority 97 report and JSON evidence for details.


## Priority 97 — historical security-ID recovery assessment (2026-11-26)

Repository archive search did not locate dated historical security-master snapshots for predecessor symbols BPW, JALPA, KLBSL, MKLB, MMFDB, NLBBL, SABSL, SDLBSL, SAMAJ and SFCL. ShareHub documentation identifies a current stock-table `nepseSecurityId` field, but access requires a licensed authenticated account and IP allow-listing; its documented companies endpoint does not include a security ID in each company row. No authenticated response was acquired. Current successor IDs remain date-scoped observations only. Added acquisition-gap metadata and regression guard tests; no IDs inferred, no history splice, no canonical/training promotion. See `docs/PRIORITY_97_HISTORICAL_SECURITY_ID_RECOVERY_2026-11-26.md`.


## Priority 97 — historical instrument identity regression framework (2026-11-26)

Added 13 unittest cases in `backend/tests/test_historical_identity_regression.py` (commit 418f719838b7aa44dc898b78e079db93215b2bc8). Checks include duplicate IDs/symbols, inclusive interval conflicts, missing source, invalid ID/date order, merger splice denial and unresolved equity predecessor preservation. Independent inspection of the dated snapshot found 573 rows, 573 unique symbols and 573 unique IDs, with no detected duplicate or invalid ID. Snapshot includes non-equities; observations are date-scoped. Python tests are committed but execution has not been confirmed. This is a test-local framework, not yet a production ingestion gate; no historical IDs inferred or raw prices changed. Next: run tests and integrate reusable validation into canonical promotion path. Priority 97 remains open.


### Priority 97 follow-up — additional predecessor last-trade evidence (2026-11-26)

- Added secondary-reported last-recorded-trade dates for BPW (2024-03-06), MMFDB (2024-03-12) and NLBBL (2024-03-12) to the historical identity evidence JSON.
- Evidence combines Laganilab/Merolagani historical company pages with ShareSansar dated company-history observations. BPW's last-trade date coincides with the reported suspension-effective date; MMFDB/NLBBL last-trade dates precede the reported 2024-03-13 suspension date.
- Updated evidence report: `docs/PRIORITY_97_HISTORICAL_EQUITY_MERGER_TIMELINES_2026-11-26.md`.
- Evidence remains secondary-source level; no historical predecessor security IDs, effective intervals, or legal stable IDs are certified. No canonical promotion, training promotion, or price-history splice is authorized.


### Priority 97 follow-up — successor-side listing evidence (2026-11-26)

- Added secondary-source listing observations for post-merger SLBSL (256,050 shares) and NMLBBL (13,977,643 shares), both reported listed on 2024-05-17 by ShareSansar.
- The report gives opening price ranges for first transactions, but does not establish the first executed trading session. NMLBBL's company profile records operation date 2024-05-19; this is kept separate from exchange trading date.
- first_trading_date remains null for both. Next evidence needed: dated daily OHLCV/floorsheet first trade row or explicit exchange/secondary notice confirming first execution.
- No stable IDs/effective intervals inferred; no canonical/training promotion or price splice. Priority 97 remains open.


### Priority 97 follow-up — expanded successor listing evidence (2026-11-26)

- Added successor-side listing records for MATRI, SMATA, SMPDA, GBLBS and PFL to the evidence JSON. MATRI: NepseAlpha dated 2024-08-13 explicitly says trading from today; retained as a secondary-reported first-trading date pending OHLCV/floorsheet confirmation. SMATA: 2.6m acquisition shares listed 2024-08-02, exact first execution unknown. SMPDA: 7,008,584 shares listed 2024-08-15, exact first execution unknown. GBLBS: 10,053,500 shares listed 2025-12-22. PFL: 19,014,680 shares listed 2026-09-15.
- Flagged date contradictions: GBLBS listing report's Ashwin 23, 2082 joint-transaction date conflicts with 17 Oct 2025 suspension report's Kartik 2, 2082 effective date. PFL listing report also states Ashwin 23, 2082, conflicting with 9 Jul 2026 suspension/integration report. Dates remain separate source observations, not normalized.
- First-trading dates for SMATA/SMPDA/GBLBS/PFL remain null. No stable IDs/validity intervals inferred; no price splice or canonical/training promotion. Priority 97 remains open.


### Priority 97 — project OHLCV first-session cross-check (2026-11-26)

- Inspected exact symbol CSVs in `jaljala044/nepse-smc-data/03_stock_charts_ohlcv` and captured blob SHAs plus nonzero-volume boundary rows.
- First post-listing/resumption session candidates: SLBSL 2024-05-19 (722 shares), NMLBBL 2024-05-19 (864), MATRI 2024-08-13 (1,391), SMPDA 2024-08-18 (5,314), GBLBS 2025-12-23 (51,250), PFL 2026-09-16 (33,240).
- SMATA's acquisition share addition is explicitly not treated as a new ticker first-trade event: the symbol already had active OHLCV rows by 2024-07-20, before the 2024-08-02 additional listing.
- These are project archive OHLCV observations, not independent trade-level verification. Exact floor-sheet contract corroboration is still required; first_trading_date_verified remains false. Repeated carry-forward OHLCV rows are a known caveat.
- No stable IDs/validity intervals inferred, no price series modified/spliced, no canonical or training promotion. Priority 97 remains open.


### Priority 97 — identity snapshot cross-check and acceptance decision (2026-11-26)

- Cross-checked 573-row `nepse_security_id_snapshot_2026-11-25.csv`. Current successor snapshot IDs: SLBSL 2804, NMLBBL 396, MATRI 694, SMATA 2761, SMPDA 2896, GBLBS 583, PFL 236 (all status A). These are recorded as snapshot IDs only; `stable_id` remains null.
- Former symbols BPW, MMFDB, NLBBL, JALPA, KLBSL, MKLB, SABSL, SDLBSL, SAMAJ and SFCL are absent from this current snapshot. This is not evidence of no historical ID; historical IDs remain unresolved.
- Corrected report to reconcile earlier null statements: six positive-volume OHLCV first-session candidates are now recorded in JSON (SLBSL/NMLBBL 2024-05-19; MATRI 2024-08-13; SMPDA 2024-08-18; GBLBS 2025-12-23; PFL 2026-09-16), all unverified pending historical floorsheets. SMATA is an additional-share event on an existing symbol.
- Acceptance decision: Priority 97 is partially evidenced but NOT CLOSED. Missing: historical predecessor security IDs, historical security-master payload, independent contract-level floorsheet confirmation, and legal effective-date boundaries. No canonical ID assignment, price splice or training promotion.


## Priority 98 — historical security-master source audit (2026-11-26)

**CLOSED — source-discovery task only. Historical ID recovery remains blocked and Priority 97 remains NOT CLOSED.** Searched available scanner, NEPSE SMC data, history-starter and automation repository archives/code for dated predecessor security-master snapshots and symbol-to-ID crosswalks. No dated historical security master for BPW, MMFDB, NLBBL, JALPA, KLBSL, MKLB, SABSL, SDLBSL, SAMAJ or SFCL was located. ShareHub's current API schema documents `nepseSecurityId` on its `/stocks` endpoint, but access requires a licensed Data API account, Bearer authentication and server-IP allow-listing; no authenticated payload was acquired. No IDs or validity intervals were inferred; no canonical assignments, price splices, raw-data edits or training promotion. Reopen only on receipt of dated provider/NEPSE security-master evidence and boundary corroboration. Full report: `docs/PRIORITY_98_HISTORICAL_SECURITY_MASTER_SOURCE_AUDIT_2026-11-26.md`.

### Current successor-ID policy implementation — 2026-11-26

- Added `docs/CURRENT_UNIVERSE_SUCCESSOR_ID_POLICY_2026-11-26.md` (commit `fe5bc0f926087d703e36d7be75047f678c724e11`) with the seven successor IDs and retired-alias rules.
- Added the owner-scope clarification to the historical source audit (commit `60457339d3944748576a7c00eba12ca98f79c569`).
- Added a regression test asserting all seven exact IDs, 2026-11-25 snapshot date, active status, OHLCV presence and absence of the ten former symbols from that snapshot (commit `95af5937646ae8eb5c572043b1fb2c9ed0030c53`).
- Updated this register with the owner decision (commit `3dd1e0ea312a65400553daa9501c648e02181f2d`).
- Test execution/CI result has **not** been confirmed in this work session. No price history was spliced and no canonical/training data was promoted.

### Current successor identity regression — verified 2026-11-26

- Focused GitHub Actions workflow `Historical identity regression`: **SUCCESS**, run [45824348509](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45824348509); **14 tests passed**, including the seven exact successor IDs, dated snapshot fields, retired alias exclusion, predecessor quarantine and no-splice guardrail.
- Full backend unit suite: **SUCCESS**, run [45824451318](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45824451318); **603 tests ran**, workflow conclusion success.
- Backend contract tests: **SUCCESS**, run [45824451415](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45824451415).
- Integrated evidence audit: **SUCCESS**, run [45824451368](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45824451368).
- Initial full-suite failure was traced to DuckDB timezone support requiring `pytz`; added `pytz>=2024.1` to `backend/requirements.txt` (commit `c8ee30754e586f704886e9ed7bdd554928ed6384`). All three workflows above then passed on that commit.
- Historical predecessor IDs remain intentionally out of scope for current-universe scanning under the project-owner decision. No predecessor IDs were fabricated, no historical prices were spliced, and no historical continuity/backtest/training promotion is authorized.
- This completion does **not** close the separate release gates already listed in this register (including calendar, universe provenance/lifecycle, quarantined OHLC conflicts, floorsheet production safety, rights/corporate-action validation and other CI/release controls). Those remain open until separately evidenced.


## 2026-11-26 continuation — equity calendar and low-coverage lifecycle review

- Reviewed the equity session-calendar evidence inventory in `jaljala044/nepse-smc-data`: 225 positive-trade observations for sampled security ID 8108 (2025-11-25 to 2026-11-19), 41 explicit 2026 closure rows, and a 401-date bounded calendar. The calendar conservatively retains 26 candidate weekdays; those are not confirmed open sessions. Sample reconciliation found no overlap between the 225 observed dates and the captured 2025 holiday / 2026 closure dates. Evidence: [calendar review](https://github.com/jaljala044/nepse-smc-data/blob/main/reference/nepse_equity_session_calendar_evidence_review_2026-11-26.md), [reconciliation](https://github.com/jaljala044/nepse-smc-data/blob/main/reference/nepse_session_date_reconciliation_2026-11-26.md), [bounded calendar methodology](https://github.com/jaljala044/nepse-smc-data/blob/main/reference/nepse_canonical_session_calendar_2025-2026.md).
- The 281-symbol observed-date overlap audit is complete as a bounded proxy: mean 94.38%, median 99.11%, 26 symbols below 90%, 13 below 50%. This is not an expected-session completeness score because security 8108's sample is not a universal market calendar and symbol lifecycle/trade frequency vary. Evidence: [coverage report](https://github.com/jaljala044/nepse-smc-data/blob/main/reference/equity_observed_date_coverage_audit_2026-11-26.md).
- Added a lifecycle review for three low-overlap cases: PFL's 2026-07-10 to 2026-09-15 merger suspension/relisting window is corroborated by dated ShareSansar notices; BNL's 2024-12-17 suspension and 2024-12-18 release are documented but do not explain all sparse overlap; NLO's OHLCV archive has only 43 rows and ends 2026-09-30 despite a 2026-11-25 Merolagani bonus-share listing notice. No raw OHLCV was changed and no canonical/training promotion was made. Report commit: `bae0d967d40f73d0287e7fa65bfbf143eb6e6fea`; [low-coverage lifecycle review](https://github.com/jaljala044/nepse-smc-data/blob/main/reference/equity_low_coverage_lifecycle_review_2026-11-26.md).
- Remaining: obtain current NLO EOD/floorsheet and resolve archive freshness; investigate BNL's wider sparse history; validate the complete 281-equity universe/lifecycle; perform full row-level checks on both archives; reconcile invalid OHLC/cross-source conflicts, corporate actions, provenance and licensing. Calendar candidate weekdays must remain unpromoted until date-level evidence exists. Model training and production scanning remain blocked.


### NLO sparse-trading investigation — 2026-11-26

- Resolved the suspected NLO archive-staleness exception: 43-row trade-only NLO OHLCV has latest executed trade 2026-09-30 (volume 60), but Hamroshare and Sajilo report zero trades on 2026-11-25 and QuantNepal reports zero volume / unchanged carried-forward close on 2026-11-25 and 2026-11-26. Project 2026-11-25 EOD audit reports 356 traded securities; NLO is absent from the day's broker-summary and price-gap-fill rows. This supports sparse trading / no recent execution, not a proven collector outage. Confidence medium; no zero-volume OHLC bars fabricated.
- Current identity is NLO, security ID 198, active in 2026-11-25 snapshot. NLO excluded from BUY eligibility until repeated execution and adequate liquidity return. Carried-forward NPR 279.40 is not a fresh trade or executable price.
- Corporate-action conflict remains: ShareSansar reports 1,363,637 bonus units and a 20% bonus distribution for FY 2081/82, while ShareHub/Merolagani renderings show 145,725.36 units and inconsistent 15%/20% labels; Hamroshare lists a different FY 2082/83 15% bonus + 6.053% cash context. No adjustment factor or historical price rewrite authorized until primary listing notice, fiscal year, book-close date and quantity are reconciled.
- New report: [NLO sparse-trading vs archive-staleness review](https://github.com/jaljala044/nepse-smc-data/blob/main/reference/NLO_sparse_trading_vs_archive_staleness_review_2026-11-26.md), commit `1f0da79b67fcdac1e0b5adbd75e864bc8bede538`. Lifecycle review corrected in commit `4057f80aea03b22632407cb5232dc9fb36d8e6e3`.
- Next: investigate BNL's wider sparse history, then extend symbol-level trade/no-trade and OHLCV row validation across all 281 equities. Do not classify missing OHLCV rows as missing sessions without execution evidence.


### BNL sparse-history reconciliation — 2026-11-26

- BNL current identity: security ID 195, active in 2026-11-25 snapshot. Project OHLCV has 605 rows and ends 2026-11-19 (blob `01bd01a6e8242b7c0f07143b2164de981b2b7ab6`). NepView and Sajilo independently report a 2026-11-23 trade at NPR 14,600, volume 10; this trade is absent from the project file. This is a confirmed archive freshness/coverage gap, unlike NLO's no-trade explanation.
- ArthaKendra reports a further 2026-11-24 trade at NPR 14,600, volume 10, but this is single-source and remains provisional. Hamroshare and Sajilo report no trade on 2026-11-25. Do not add provisional rows to raw OHLCV.
- BNL is active but extremely illiquid; exclude from ordinary BUY eligibility until trade frequency, turnover and depth satisfy scanner liquidity criteria. 2024-12-17/18 suspension/release explains that event window only, not all historical coverage gaps.
- Report: [BNL sparse-history reconciliation](https://github.com/jaljala044/nepse-smc-data/blob/main/reference/BNL_sparse_history_and_missing_trade_reconciliation_2026-11-26.md), commit `eca287455d4825502948540dbc05c9f32523b167`. Lifecycle report updated in commit `3fef6b18f95f26ac93cb1ec85c5d4891e9eab22d`.
- Next: build a symbol-level reconciliation queue for all low-overlap equities, distinguishing executed trades, no-trade sessions, suspension/corporate-action intervals, and source/archive omissions. Require at least two independent records for trade-row promotion; keep unresolved rows quarantined.


### 26-symbol low-overlap triage — 2026-11-26

- Created a triage register separating the 26 below-90% overlap symbols into 3 reviewed cases (NLO, BNL, PFL), 12 later-start candidates requiring listing/first-trade date verification, and 11 mid-2026-start / low-overlap unresolved cases (including UNL, which warrants a separate older-history audit). The 225-date security-ID-8108 benchmark remains a screening proxy, not a universal expected-session denominator.
- Register: [equity low-overlap triage](https://github.com/jaljala044/nepse-smc-data/blob/main/reference/equity_low_overlap_triage_register_2026-11-26.md), final wording commit `3fd16a798c10598d5d19b92b73f156bec2936b58`.
- Updated the original observed-date audit to reflect NLO sparse trading and BNL's confirmed missing 23 Nov trade: commit `b8a3df878ae4be1a56ccc43ca08bf9654f31c860`.
- No raw OHLCV was modified. Next work is lifecycle verification for later-start candidates and per-symbol trade/no-trade evidence for remaining low-overlap names, then full OHLCV row/value checks across both repositories.


### BENH late-listing validation — 2026-11-26

- BENH's 7.11% overlap is explained by late listing/trading commencement: ShareSansar reports IPO shares listed 2026-10-13 and regular trading commencing 2026-10-14; ArthaKendra and Sun Securities show first executed OHLCV row on 2026-10-15 (O 273, H 313.9, L 273, C 313.9, V 90). The 14 October execution status remains to be checked. No dates before the security's trading commencement should count against its completeness.
- Report: [BENH listing and first-trade validation](https://github.com/jaljala044/nepse-smc-data/blob/main/reference/BENH_listing_and_first_trade_validation_2026-11-26.md), commit `a1f74d1d33ed82e43bffea2eba430c008805541e`.
- Triage register now has 4 reviewed cases and 11 later-start candidates pending verification; update commit `c29f62d8b42f37415eb9ce512110dce77ee3a742`.


### Later-start equity lifecycle validation — 2026-11-26

- Reviewed all 11 low-overlap later-start candidates against dated secondary listing/debut notices and first positive-volume rows in the pinned `nepse-history-starter` OHLCV archive.
- Nine align: SAPIL 2026-08-13; MEPDL 2026-08-12; ECL 2026-07-17; KAHL/SGHL 2026-07-02; SNORL 2026-06-26; TPKHL/YMHL 2026-06-22; SOPL 2026-06-08. Archive first positive-volume rows and volumes are recorded in the evidence report.
- APHL: published commencement 2026-06-09, archive first positive-volume row 2026-06-10 (110 shares). KHPL: published scheduled commencement 2026-05-25, Merolagani reports debut 2026-05-26, archive first positive-volume row 2026-05-26 (40 shares). Both one-session discrepancies remain quarantined pending floorsheet/date-level trade evidence; no automatic date normalization.
- Added [later-start lifecycle validation](https://github.com/jaljala044/nepse-smc-data/blob/main/reference/later_start_equity_lifecycle_validation_2026-11-26.md), commit `992f424c223d83373a80ce707b4b5cba8a23aba6`; updated [low-overlap triage register](https://github.com/jaljala044/nepse-smc-data/blob/main/reference/equity_low_overlap_triage_register_2026-11-26.md), commit `0c3359724d1507bc0ac345898a08f1c71e2838d6`.
- This resolves the *pre-commencement denominator issue* for nine symbols; it does not validate all expected sessions, independent contract-level execution, archive completeness after commencement, or OHLCV row quality. APHL/KHPL boundary checks remain open. No raw OHLCV was edited; no canonical/training promotion or BUY eligibility is implied.
- Next: validate listing/first-trade boundaries for the 11 mid-2026-start names (PCIL, SIPD, SKHEL, RLEL, SKHL, BJHL, SOHL, HFIN, SABBL, RSML) and perform dedicated UNL history/source coverage review; then run full row-level OHLCV checks across both repositories.


### Mid-2026 low-overlap equity archive boundary review — 2026-11-26

- Inspected first/last OHLCV rows for PCIL, SIPD, SKHEL, RLEL, SKHL, BJHL, SOHL, HFIN, SABBL, RSML and UNL in the pinned History Starter archive. All first rows have positive volume; this is archive evidence, not independent floorsheet verification.
- PCIL/SIPD first rows align with published 2026-04-10 commencement; SKHEL/RLEL align with Merolagani's reported first pre-open transactions on 2026-03-29. SKHL, BJHL, SOHL, HFIN, SABBL and RSML have first archive rows after published listing/scheduled commencement references and remain date-boundary exceptions pending trade evidence.
- UNL archive begins 2024-03-05 although the issuer is long-established; this is a dedicated historical source-coverage issue, not a listing date. A 2018 suspension/resumption notice does not explain the 2024 archive start.
- Added [mid-2026 boundary review](https://github.com/jaljala044/nepse-smc-data/blob/main/reference/mid_2026_low_overlap_equity_archive_boundary_review_2026-11-26.md), commit `386cd8bc15ca2633005d7d2e2f3216e9b4110e50`.
- No raw OHLCV edited, synthesized or normalized. No canonical/training promotion. Next: obtain dated trade evidence for six boundary exceptions; conduct dedicated UNL alternate-source/history audit; continue row-level OHLCV validation across both repositories.


### First-trade boundary reconciliation — APHL, KHPL and six mid-2026 equities — 2026-11-26

- APHL scheduled commencement was 2026-06-09, but Merolagani's dated first-trade report says no matching occurred that day and the first transaction matched on 2026-06-10; project archive first positive-volume row is 2026-06-10 (110 shares). This is a reconciled scheduled-vs-actual debut, not an archive omission.
- KHPL scheduled commencement was 2026-05-25, but Merolagani reports the first special pre-open transaction on 2026-05-26; project archive first positive-volume row is 2026-05-26 (40 shares). Scheduled date is not proof of execution.
- SKHL (2026-03-25), BJHL (2026-03-22), SOHL (2026-03-15), HFIN (2026-03-12), SABBL (2026-02-16), RSML (2026-02-16): project archive first positive-volume rows align with dated secondary debut/commencement evidence.
- Evidence report: https://github.com/jaljala044/nepse-smc-data/blob/main/reference/first_trade_boundary_reconciliation_2026-11-26.md (commit `7011860a405d2f047ff6c69af1053cd2e3ae094b`). Triage update `fb1384021a336d55e2faeb5b8b4e50994d3e6b42`; boundary review update `d8bca6a0b43135618ffe61587a48b1ad208e8712`.
- All eight reviewed boundaries now match actual first-trade/debut observations on available secondary evidence. This does not establish full daily archive completeness or exchange-authenticated contract-level provenance. No raw OHLCV changed, no synthetic rows, no canonical/training promotion.
- Next priority: dedicated UNL historical source-coverage audit, then reconcile remaining low-overlap symbols against symbol-specific executed-trade evidence and execute row-level OHLCV validation.


### UNL historical coverage / alternate-source audit — 2026-11-26

- Project UNL archive: 845 rows, 2024-03-05 to 2026-11-20. Alternate public dataset `binayabaral/nepal-market-data/data/nepse/UNL.csv`: 2,018 rows, 2011-03-28 to 2026-11-26; 1,467 rows predate the project archive start.
- Shared-date comparison: 545 dates; all 545 have exact numeric OHLCV matches. This is consistency only, not independent corroboration (potential shared ShareSansar upstream lineage). 300 project rows are absent from alternate; 1,473 alternate rows absent from project.
- Critical blocker: 362/2,018 alternate rows fail OHLC/volume invariants; 361/1,467 pre-2024 rows fail, chiefly Open > High. Example 2011-03-28 Open 6,000 while High/Low/Close are 5,880. No field swapping or synthetic repair permitted.
- Added [UNL historical coverage and alternate-source audit](https://github.com/jaljala044/nepse-smc-data/blob/main/reference/UNL_historical_coverage_alternate_source_audit_2026-11-26.md), commit `560ac404d6585f00fad4abbd4879def6c71de7ad`.
- Disposition: historical source discovered, ingestion rejected pending source correction, independent validation and rights/provenance review. UNL remains historically incomplete; no raw data changed, no price splice, no canonical/training promotion.
- Next: obtain independently documented valid daily OHLCV for UNL, then expand symbol-specific coverage reconciliation and run full row-level OHLCV validation across both archives.


## 2026-11-26 — historical instrument identity gate hardening

- Extended `backend/app/instrument_manifest.py` to reject overlapping effective-date intervals across the full validated lifecycle, not just currently active rows. Conflicts are reported with lifecycle row indexes and the duplicated security ID and/or symbol dimension.
- Adjacent, non-overlapping effective-date intervals remain valid. Added regression tests for historical security-ID overlap, symbol reuse under a different ID, and valid adjacent intervals.
- Updated `.github/workflows/historical-identity-regression.yml` to run both the historical identity regression and instrument-manifest regression suites on relevant pushes and pull requests.
- Focused CI: [Historical identity regression run 45829193181](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45829193181) — SUCCESS; 14 historical identity tests and 14 instrument-manifest tests passed.
- Full backend CI: [run 45829193192](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45829193192) — SUCCESS; 641 tests passed.
- This closes an engineering validation gap only. It does not verify the 281-equity universe, certify primary exchange dates, adjudicate OHLCV/floorsheet exceptions, establish data rights, or authorize canonical/training promotion.


## 2026-11-26 — Equity-only universe gate

- Parsed `data/reference/nepse_active_equity_manifest_2026-11-26.csv`: 281 rows, 281 unique symbols and IDs, all explicitly `Equity` / `Active`, observed 2026-11-26, one NepseAlpha source snapshot hash.
- Confirmed NESDO/8041, ULBSL/8063 and YMHL/9342 are included; NICEF is excluded because it is a mutual fund.
- Added `backend/app/equity_universe_manifest.py` and `backend/tests/test_equity_universe_manifest.py`. The tests validate the actual checked-in CSV and reject duplicate IDs/symbols, non-equities, inactive records, mixed source hashes and count mismatch.
- Added `docs/EQUITY_ONLY_UNIVERSE_GATE_2026-11-26.md`.
- Important qualification: the file is a dated NepseAlpha **secondary-provider snapshot**. Structural validation passes, but official membership/effective-dated lifecycle is not yet authoritative; the validator explicitly keeps `membership_authoritatively_verified=false` and `promotion_allowed=false`.
- Current 281-equity file may be used as a working candidate universe for equity-only scanner development and coverage reconciliation. Mutual funds, promoter shares, debentures, suspended and delisted instruments remain excluded.
- Full backend CI passed: [run 45832163019](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45832163019), including full unittest discovery after the validator date-pattern fix. No canonical/training promotion is approved.


### Equity universe scanner integration — 2026-11-26

- Added the equity-manifest loader and wired it into the scanner API.
- `GET /v1/universe` returns the validated 281-equity candidate manifest and explicitly marks it secondary / non-authoritative.
- `GET /v1/symbols` is now scoped to loaded symbols within the active-equity candidate set.
- `POST /v1/scan` rejects out-of-scope symbols (including mutual funds such as NICEF) before indicator computation; it fails closed if the candidate manifest cannot load.
- Existing row-level reviewed-source, session, price-basis and point-in-time gates remain mandatory. Candidate-universe membership alone does not authorize a signal.
- Added API regression tests and updated the market-structure API test fixture.
- Latest full backend CI: [run 45832612455](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45832612455), **SUCCESS — 677 tests**.
- Final API response hardening (no server-local manifest path exposure) also passed full backend CI: [run 45832850787](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45832850787).
- Evidence/report: [EQUITY_ONLY_UNIVERSE_GATE_2026-11-26.md](EQUITY_ONLY_UNIVERSE_GATE_2026-11-26.md).
- Remaining: primary-source membership/effective-dated lifecycle, official session calendar, OHLCV exceptions, corporate-action review, source rights and per-equity coverage remain separate data-promotion gates.


### NEPSE official holiday API multi-year evidence review — 2026-11-26

- Reviewed committed capture manifest `data/evidence/acquired/nepse-holiday-api-multiyear-audit-2015-2026.json`: 12 annual NEPSE-hosted holiday API captures (2015–2026), 499 raw records, 498 unique date keys summed within annual files, all 12 requests HTTP 200, no failed years. The workflow artifact is pinned by SHA-256 `ce8959b0f185d92c936a0c5e137cb2645b33c5d6d23b1ff38c15e2e1d68b7eec`.
- Preserved annual response hashes and identified 2020-04-13 as a duplicate-date/two-description conflict; 2018 and 2019 annual response date ranges end early (Nov 9 and Oct 30), so completeness is not established.
- All records have null instrumentTypeId and activeStatus. The endpoint is closure/holiday evidence, not a complete open-session calendar; absence from the endpoint is not proof of trading. 2015–2025 records remain source-evidence-only and are not bulk-promoted.
- Added [NEPSE official holiday API multi-year review](NEPSE_OFFICIAL_HOLIDAY_API_MULTYEAR_REVIEW_2026-11-26.md), commit `456225a73eb6c53963a3c34deb524674a4b2b664`.
- 2022-06-16 schedule change has an official NEPSE-hosted notice located and visually reviewed, but original bytes/hash are not archived. 2026-04-06 Monday–Friday transition has multiple secondary reports, but the original NEPSE notice remains uncaptured.
- No date-level session calendar promotion, no OHLCV changes, and no repeated-row reclassification. Next: deterministic raw-payload audit and official date-level market-session evidence acquisition.
- Downloaded workflow artifact `15027700386` and independently verified ZIP SHA-256 against the manifest; all 2015–2025 annual raw response bodies match both their capture-report and SHA256SUMS hashes, and independently parsed JSON exactly matches each stored parsed-response file. Duplicate scan reproduced the sole duplicate date 2020-04-13. This verifies artifact integrity, not API completeness or session status. Detailed verification appended in the report, commit `dc771fca1517345d086ba78405f5b4d6b5499500`.


### UNL low-liquidity / no-trade hypothesis review — 2026-11-26

- Reviewed public UNL chart and floorsheet-derived summaries. NEPSE Quant's "last 20 sessions to 2026-11-25" page lists positive UNL activity on only 10 dates in its recent-session table (2026-11-05, 06, 13, 17, 18, 19, 20, 23, 24, 25). These are confirmed positive-trade dates in the provider's NEPSE floorsheet-derived summary; dates omitted from the table are candidate no-trade dates only, not yet certified zero.
- Direct NEPSE floorsheet rendering for 2026-11-25 shows UNL contract quantity 300 at Rs 47,800 (brokers 34/38); the daily summary reports 310 shares.
- Punji reports 40 UNL shares on 2026-11-26; separate broker activity rendering shows five brokers / eight trade count entries. Third-party exchange-data representations, not project-captured raw official response.
- NEPSE Analysis describes UNL settled daily bars; NEPSEDATA's datewise series is sparse. This supports the hypothesis that UNL's low-liquidity/no-trade sessions may explain some repeated project OHLCV rows. It does not prove every repeated row is a carry-forward.
- Added [UNL low-liquidity chart and floorsheet review](https://github.com/jaljala044/nepse-smc-data/blob/main/reference/UNL_low_liquidity_floorsheet_vs_chart_review_2026-11-26.md), commit `afd47e3c59dd8d554a0cd4b238dd1783c1424123`.
- Revised disposition: do not flag repeated rows as invalid solely because they occur on exchange-open weekdays. Reconcile every date against complete floorsheet records and official session status. If the full floorsheet is complete and has no UNL contract, label `NO_UNL_TRADE_CONFIRMED`; otherwise `UNVERIFIED`.
- No raw rows changed, no synthetic bars, no historical splicing, and no canonical/training promotion.


### Equity lifecycle and OHLCV coverage hardening — 2026-11-26

- Reconciled the 281-symbol equity candidate set against the 2026-11-25 security-ID snapshot: **281/281 symbol-ID matches**, all marked active in that snapshot; no mismatch.
- Confirmed the original target candidate file contains 278 equity rows plus 47 mutual funds. The additional equities are NESDO, ULBSL and YMHL, supported by the Priority 94 classification evidence.
- Added `data/reference/nepse_equity_security_id_crosswalk_2026-11-26.csv`, a 281-row crosswalk. All 281 rows indicate an OHLCV file is present; this does not establish valid or complete date coverage.
- Hardened `backend/build_security_coverage_report.py`: missing lifecycle start dates no longer crash the report, fabricate expected-session denominators, or create false missing-session claims. Per-source lifecycle-unverified counts are reported. Ambiguous overlapping symbols with missing start dates fail closed.
- Added regression tests for missing lifecycle starts and ambiguous symbol overlap.
- Full backend CI passed on crosswalk commit: [run 45833462850](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45833462850) — **736 tests passed**.
- Report: [EQUITY_SECURITY_ID_CROSSWALK_AND_LIFECYCLE_COVERAGE_2026-11-26.md](EQUITY_SECURITY_ID_CROSSWALK_AND_LIFECYCLE_COVERAGE_2026-11-26.md).
- Remaining blockers: effective listing/trading-start and delisting/suspension intervals for the 281 equities; fully verified official trading calendar; OHLCV row-level exceptions and source provenance; corporate-action/price-basis review; source rights. No canonical promotion or model training.

- Added `data/reference/nepse_equity_lifecycle_coverage_input_2026-11-26.csv`: all 281 equities have explicit rows; YMHL first trading date 2026-06-22 is supported by its listing/trading notice, while the other 280 lifecycle starts remain blank/unverified rather than inferred.


## UNL low-frequency execution review — 2026-11-26

- Reviewed chart/history and available UNL-specific floorsheet summaries. UNL is thinly traded; recent sessions show sparse executed volume rather than a reliable continuous daily bar stream.
- 2026-11-25: NepView reports 2 trades / 310 shares / NPR 1.48 crore and shows a 300-share broker-34/38 contract plus a 10-share broker-20 contract. NEPSE Quant's daily floorsheet page displays the 300-share contract; its UNL broker page summarizes 310 shares. Positive trading is established; the 300-vs-310 display reconciliation remains noted.
- 2026-11-26: the accessible full-market floorsheet page excerpt does not expose a complete UNL-filtered contract set or auditable zero-result proof. UNL omission from a top-traded list is not evidence of no trade. Date-level result remains UNKNOWN.
- Rule established: TRADED requires at least one valid contract in a complete date-matched floorsheet; NO_TRADE requires independently verified open session + complete floorsheet coverage + zero UNL contracts; otherwise UNKNOWN. Never infer no trade from flat charts, missing bars, top-N omission, or zero-volume rows alone.
- Scanner API now returns UNL as `unknown_result`, `data_status=UNKNOWN`, `data_quality=LOW_CONFIDENCE`, with no scores/signals/metrics. This keeps UNL visible while excluding unsupported scoring.
- Added focused API regression test: `backend/tests/test_unl_unknown_scan_policy.py`. Test execution/CI result is pending; do not claim it passed until workflow evidence is available.
- Detailed evidence and acceptance criteria: [UNL low-frequency execution and unknown scan policy](UNL_LOW_FREQUENCY_EXECUTION_AND_UNKNOWN_SCAN_POLICY_2026-11-26.md).
- Code commit: [8ac0403](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/8ac0403327d9fd230cbbab32260398a8ffbe4945); test commit: [7f7153c](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/7f7153c3456110ca7e37200d6926c317948b0b4f); evidence report commit: [268f3df](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/268f3fdfbecfd3ee2a56055af8800f3112508297).



### Equity lifecycle provenance validation — 2026-11-26

- Added `backend/validate_equity_lifecycle_input.py` and regression tests to validate the 281-row lifecycle input against the dated current-security-ID crosswalk.
- Enforces unique symbol/ID rows, equity-only scope, current snapshot ID alignment, allowed evidence statuses, mandatory date+URI+note for verified starts, and blank/no-URI handling for unverified starts.
- Current checked-in input validates with 281 rows, 1 verified-secondary first-trading date (YMHL, 2026-06-22), 280 explicitly unverified starts, and zero validation errors. This is a documentation coverage gap, not a claim those 280 securities lack listing dates.
- Backend CI: [run 45834139262](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45834139262), **741 tests passed**.
- Integrated evidence audit: [run 45834139271](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45834139271), success.
- Historical data integrity: [run 45834139312](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45834139312), success.
- Report: [EQUITY_LIFECYCLE_PROVENANCE_VALIDATOR_2026-11-26.md](EQUITY_LIFECYCLE_PROVENANCE_VALIDATOR_2026-11-26.md).
- Remaining: independently sourced effective listing/trading starts and lifecycle end intervals for the remaining 280; verified exchange calendar; source-separated OHLCV row-level coverage; corporate-action/price-basis validation and data rights. No canonical promotion or training.


### Generic UNKNOWN scan policy — 2026-11-26

- Generalized the UNL fail-closed treatment to every in-scope equity when row validation/provenance/session/point-in-time eligibility fails, or when the observation history is insufficient for the basic screen.
- Such results remain visible as `status=unknown_result`, `data_status=UNKNOWN`, `data_quality=LOW_CONFIDENCE`, `overall_rating=NOT_RATED`, with T+2, swing, positional and investment actions all `UNKNOWN`; signals, metrics and structure scores are withheld.
- UNKNOWN is explicitly distinct from NO_TRADE. A no-trade conclusion still requires verified open-session status and complete date-matched floorsheet coverage with zero contracts.
- Added API regression coverage for a candidate equity with no validated rows. Existing UNL-specific evidence reasons and policy remain intact.
- Code commit: [c7d2ed6](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/c7d2ed657495b8fa1c3c89a386f5958c88f34a54); test commit: [82ba000](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/82ba000803eae8b6d13af4a3e2d7cc247ac0a9f9).
- CI/test execution has not yet been verified for these commits. Do not treat the change as test-passed or production-ready until workflow evidence is available.

- Follow-up schema alignment: the UNL-specific quarantine response now also exposes `overall_rating=NOT_RATED` and explicit UNKNOWN actions for all four horizons; its regression test asserts these fields. Commits: [ee7afb9](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/ee7afb965c384c1975149520f05f8740e3b01756) and [a0bf276](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/a0bf2760a0ab860027dee090227eb7e01af7d6ec). CI remains unverified.


### 2026-11-26 follow-up — lifecycle and OHLCV audit
- Added secondary-source first-trade dates for APHL, KHPL, SKHL, BJHL, SOHL, HFIN, SABBL and RSML with source URLs and provenance caveats. With YMHL, 9/281 lifecycle starts are populated; 272 remain unknown. Commit: [085e41a](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/085e41aaeb9f1f75e0edd6c1a1e67edb7eac2c12).
- Expanded the data-repository OHLCV audit for hashes, schema/numeric checks, duplicate/order checks, OHLC bounds, volume, repeated-row flags and cautious calendar classifications. Commit: [711e4e2](https://github.com/jaljala044/nepse-smc-data/commit/711e4e2162c886bf1506f18967073dbc42bd30b9).
- Existing archive comparison matches 276/281 current equities; missing files: NESDO, SYPNL, ULBSL, USLB and YMHL. Full workflow artifact still needs inspection.
- Calendar remains incomplete for an expected-session denominator. Corporate-action register currently contains three adjustment events (LBBL, DORDI, BNHC); NLIC proposed split remains unverified and no split factor is applied.
- Canonical promotion and model training remain blocked.


### Correction — five-symbol OHLCV inventory, 2026-11-26
- Direct repository checks found all five previously described as missing: NESDO, SYPNL, ULBSL, USLB and YMHL. The older rendered-company-list comparison is not a file inventory. It reports unmatched company-list rows or duplicate/multiple list entries, not absent OHLCV files.
- Targeted audit found positive-volume rows and no duplicate dates or OHLC-bound violations for these five, but 81/76/81/81/3 rows respectively occur on dates marked verified-closed in the partial calendar; adjacent identical rows count 320/74/318/320/2. Trade validity remains unverified pending raw floorsheet reconciliation.
- Corrected detailed report: [five-symbol archive reconciliation](https://github.com/jaljala044/nepse-smc-data/commit/75adc64db34029456a846bf5b001845d560fe5e0).
- Corrected OHLCV file presence conclusion: all 281 current equities have files according to the dated inventory, with direct confirmation of the five previously disputed paths. Do not treat this as proof of valid trade history or session completeness.
- Canonical promotion and training remain blocked.


## 2026-11-26 — Generic UNKNOWN policy full-suite validation

- Generic UNKNOWN handling remains fail-closed: missing or unvalidated evidence produces `UNKNOWN`, `NOT_RATED`, and UNKNOWN horizon actions; it is not converted to `NO_TRADE`.
- Validated evidence with insufficient observation history remains `eligibility.eligible=true` while the scan result is `unknown_result`; verified market-structure observations are retained for research context, but ratings, metrics, and trade signals remain withheld.
- UNL remains explicitly visible as `UNKNOWN` pending authoritative historical OHLCV and complete session-level floorsheet reconciliation.
- Lifecycle validator now accepts `verified_secondary_first_trade_archive_match` as a distinct evidence status. Current 281-row input reports 9 verified starts and 272 unverified starts; this remains identity/lifecycle evidence only and does not authorize canonical promotion.
- Full backend suite: **754 tests passed** on commit `c9c1adc5f771ec5931da2f85c9eec6a0bebfea6f` (GitHub Actions run [#1284](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45836505027)).
- Backend contract tests [#732](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45836504981), historical data integrity [#150](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45836505013), and integrated evidence audit [#262](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45836504966) also succeeded on the same commit.
- This closes the generic UNKNOWN policy regression-validation task only. Canonical data, full market calendar, floorsheet provenance/coverage, training, and production promotion gates remain open.


### Five-symbol floorsheet spot reconciliation — 2026-11-26

- Compared the available 2026-11-19 and 2026-11-20 floorsheet CSV samples with NESDO, SYPNL, ULBSL, USLB and YMHL.
- Positive contract observations in the available 500-record files: NESDO 1 and SYPNL 38 on 2026-11-19; SYPNL 4 and YMHL 2 on 2026-11-20. These support TRADED for those symbol/date pairs within the supplied records.
- Both files contain exactly 500 records; completeness/full-day coverage is not established. Missing symbols in these samples (including ULBSL and USLB) remain UNKNOWN, never NO_TRADE.
- Updated data audit flags so rows on calendar-closed dates and adjacent identical OHLCV rows explicitly carry `resolution_status=UNKNOWN` and a reason. No raw OHLCV rows were altered.
- Data repo commits: [audit flag semantics ee3ef59](https://github.com/jaljala044/nepse-smc-data/commit/ee3ef5944e1b89cc06918f5d005c8d5cdcd79940); [floorsheet reconciliation report 48aec5c](https://github.com/jaljala044/nepse-smc-data/commit/48aec5c6d7b8dbe5e48962c603f61b6176005667).
- Remaining: complete day-wide floorsheets, source provenance, exchange-confirmed calendar and per-security contract-to-OHLCV reconciliation. Canonical promotion and training remain blocked.


### Evidence-gated daily floorsheet-to-OHLCV reconciliation engine — 2026-11-26

- Added `tools/reconcile_floorsheet_ohlcv.py` in the data repository. It aggregates date-matched contracts by symbol, calculates shares/turnover/VWAP, compares floorsheet shares with OHLCV volume, and emits explicit `TRADED`, `NO_TRADE` or `UNKNOWN`.
- `TRADED` requires at least one valid date-matched contract. `NO_TRADE` requires verified-open session status, valid date-matched file, explicit full-day completeness evidence, source URI and exact SHA-256 match. Any missing/invalid evidence yields `UNKNOWN`.
- Includes every archived equity symbol even when the OHLCV file has no row for that date. Rejects duplicate contract IDs, non-integral/non-positive quantities, non-positive rates, wrong-date rows and malformed records for negative conclusions.
- Added regression tests and a dedicated GitHub Actions workflow. Test execution is **pending/unverified**; no CI pass is claimed.
- Added runbook and blank completeness-manifest template. Existing 500-row 2026-11-19/20 floorsheet files must remain incomplete; they may support positive contract observations only, not `NO_TRADE`.
- Data repo commits: engine [3672a2e](https://github.com/jaljala044/nepse-smc-data/commit/3672a2e229b764ee818c22cb18dd6c33cbf5237b), test workflow [edc5b85](https://github.com/jaljala044/nepse-smc-data/commit/edc5b85199e8587bef5a34b8bd27c4a7ac4cb594), hardening [2e7c779](https://github.com/jaljala044/nepse-smc-data/commit/2e7c779a498f5baa7893d1caaa98352a75eb35c9), tests [6fd862e](https://github.com/jaljala044/nepse-smc-data/commit/6fd862e259c5b7a17dc86ce894c2d6bcabd600a3), runbook [72c54b4](https://github.com/jaljala044/nepse-smc-data/commit/72c54b4c6ebbba4b1fba9ae4e703507de6eb9d98).
- Canonical promotion and model training remain blocked until complete, independently evidenced daily floorsheets and exchange session data are available and reconciled across the universe.

## 2026-11-26 — UNKNOWN ranking and scan-output integration

- Default /v1/scan now selects the complete active equity candidate universe, not only symbols with locally loaded OHLCV. This ensures missing-data candidates such as UNL remain visible as UNKNOWN on a default scan.
- API responses retain the complete results list and additionally expose unknown_results, ranked_results, buy_candidates, out_of_scope_results, and research_only_results.
- UNKNOWN results carry result_bucket=unknown_results, ranking_eligible=false, buy_list_eligible=false, and an explicit evidence-based exclusion reason. They cannot enter ranked or BUY buckets.
- Out-of-scope symbols are explicitly separated. If the universe manifest is unavailable, the API returns a dedicated fail-closed universe_unavailable_results bucket and empty ranking/BUY buckets.
- A security that passes the evidence gate but has only research observations is labeled research_only; its horizon actions are NOT_ASSESSED, not NO TRADE. It is not ranked or presented as a BUY because the scoring/recommendation engine is not authorized by this API path.
- Added regression tests for default-universe UNL visibility, mixed UNKNOWN/out-of-scope responses, UNKNOWN exclusion from rankings/BUY candidates, and preservation of valid research-only observations.
- Full backend suite: 765 tests passed on commit 33991baca6b74990c49d9e2131099a1d8e4182ec (run #1302: https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45838083281).
- Backend contract tests #759: https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45838083286
- Historical data integrity #163: https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45838083343
- Integrated evidence audit #270: https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45838083385
- This completes UNKNOWN ranking/output integration only. No securities are yet eligible for production ranking/BUY recommendations through this research-only endpoint; data and release gates remain open.


### Strict floorsheet-to-OHLCV reconciliation gate — 2026-11-26

- Hardened `tools/reconcile_floorsheet_ohlcv.py`: `NO_TRADE` now requires verified-open session, valid file, HTTPS source reference, exact raw-file SHA-256 match, explicit completeness evidence and independently matching market-wide trades/shares/turnover/distinct-symbol totals. A positive or malformed OHLCV volume observation blocks `NO_TRADE`.
- Positive contracts remain `TRADED`; OHLCV quantity disagreement is separately exposed as `ohlcv_reconciliation=CONFLICT` rather than concealed.
- Added regression cases for market-total mismatch, positive OHLCV contradiction and traded-volume conflict. The existing workflow `.github/workflows/floorsheet-reconciliation-tests.yml` is configured to run on changes to the engine/tests.
- Data repo commits: [strict completeness gate 23068a7](https://github.com/jaljala044/nepse-smc-data/commit/23068a77ce6de2346082801accbbbb4fc463a549); [test updates 2f1d420](https://github.com/jaljala044/nepse-smc-data/commit/2f1d4207ec907f3af0dc80f0129dee22fb372071); [OHLCV contradiction safeguards 39bc98c](https://github.com/jaljala044/nepse-smc-data/commit/39bc98cbfde984d03be58b5c6a9b2703427d2327); [expanded regression tests 757c61c](https://github.com/jaljala044/nepse-smc-data/commit/757c61c05b48eed7912fe64a7ec050de05c21450); [reconciliation contract e749a91](https://github.com/jaljala044/nepse-smc-data/commit/e749a916250c10d3d305c9ee5b1c4261ab0435a0).
- CI status is not yet observable in the available commit status response; do not claim tests passed until the Actions run is inspected.
- The two 500-record floorsheet samples remain incomplete/unverified, so no absence in those files can establish `NO_TRADE`. Canonical promotion and model training remain blocked.


- Follow-up regression correction: the market-total-mismatch test now creates the zero-contract symbol in the archive universe, and malformed OHLCV volume is explicitly tested as UNKNOWN rather than NO_TRADE. Latest test commit: [937ef1b](https://github.com/jaljala044/nepse-smc-data/commit/937ef1b3324c4f576b8192309af55ddad64caf56).
- Latest commit status query returned no status checks; CI execution remains unverified.


- Final hardening pass: floorsheet input now requires recognized date/symbol/quantity/rate/contract headers; duplicate OHLCV rows for the same symbol/date are ambiguous and cannot support `NO_TRADE`. Added regression tests for invalid schema and duplicate OHLCV dates. Data repo commits: [schema/duplicate-bar guard 724d694](https://github.com/jaljala044/nepse-smc-data/commit/724d694a5367c96e7af7105608068c6d8456d3d9); [regression tests 37c8ba8](https://github.com/jaljala044/nepse-smc-data/commit/37c8ba86e379ad7c401f6881b026e2c9403c93d2).


## 2026-11-26 — V3 feature-bundle scoring adapter (research-only)

- Added `build_component_scores()` and `score_feature_bundle()` in `backend/app/scoring_engine.py`.
- The adapter maps only upstream feature objects with `status="observed"` and a valid 0–100 score into the eight weighted components: Wyckoff 25, trend 25, relative strength 15, broker 10, volume 10, liquidity 5, sector 5 and SMC 5.
- Missing features, missing scores, partial broker identity coverage, insufficient evidence and experimental SMC outputs remain unavailable; they are not imputed as neutral.
- Added seven adapter regression tests in `backend/tests/test_scoring_feature_bundle.py`, including explicit rejection of experimental SMC as production evidence.
- Backend unit workflow passed: 772 tests, run [#45839064611](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45839064611), commit `7b8ae438cbdd4f80b9948d94c5ab93078b6d7473`.
- Backend contract workflow passed: [#45839064532](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45839064532).
- Integrated evidence audit and historical integrity workflows were still running at the time of this register update.
- This is an adapter milestone, **not live scanner integration**. `/v1/scan` remains research-only; no production feature bundle is currently assembled from canonical point-in-time inputs. No Top 20, Top 10, BUY, probabilities or live ranking are enabled by this change.
- Next: construct and test a per-symbol, point-in-time feature bundle from canonical reviewed inputs; wire it into scan only after market regime, corporate-action, broker identity, liquidity execution and reward/risk gates are themselves evidence-backed. Until then keep ranked and BUY arrays empty.


### Floorsheet reconciliation CI verified and third-party source audit — 2026-11-26

- Cleared the previously unverified CI gate. Added `pull_request` path triggering to `.github/workflows/floorsheet-reconciliation-tests.yml` via [PR #11](https://github.com/jaljala044/nepse-smc-data/pull/11), merged as `ebcbab60df19c84e00afa4d8de9e6cc85e2a7fff`.
- GitHub Actions run [45839148076](https://github.com/jaljala044/nepse-smc-data/actions/runs/45839148076) completed `success`. Job `test` ran 13 unittest regression tests; logs show `Ran 13 tests` and `OK`. This verifies the floorsheet reconciliation test suite at PR head `4576d71096c3f0315e2f643bdacb5d541fe391ca`; it does not verify upstream data completeness.
- Investigated public candidate `socrateai-official/nepse-open-data`. Its 2026-11-20 floorsheet contains 39,966 rows, 352 symbols, zero duplicate transaction IDs, zero date/quantity/rate/amount-identity failures, 10,602,468 shares and NPR 3,887,563,470.82 turnover. Repository lacks a per-date upstream total/pagination completeness manifest, so classification remains third-party candidate, not verified complete.
- Cross-check against existing local OHLCV for NESDO, SYPNL, ULBSL, USLB and YMHL found exact share-volume matches: 1,521; 32,947; 504; 1,595; 5,951 respectively (608 contracts, 42,518 shares). Positive corroboration only for those five symbol/date pairs.
- Existing 500-row floorsheet extract for 2026-11-20 has no exact tuple overlap with the third-party candidate under symbol/buyer/seller/quantity/rate. This is unresolved source discrepancy; do not merge the files.
- Detailed report: [third-party full-session floorsheet candidate audit](https://github.com/jaljala044/nepse-smc-data/commit/55ab5aca4b59c7581a4c085da78aca7ad0075a32).
- Decision: candidate source may support cautiously validated positive trades, but absent symbols remain UNKNOWN. No NO_TRADE, canonical promotion, broker-flow scoring or model training from this source until source completeness and provenance are independently established.


- Added and merged a third-party floorsheet CSV adapter after CI initially exposed a regex defect; corrected it and reran. PR #12 merged as `91cf082b53cb2ed3564d06c85cc08a7964a5eaee`. CI run [45839623070](https://github.com/jaljala044/nepse-smc-data/actions/runs/45839623070) passed all 16 tests. It accepts the alternate lower-case schema, parses K/lakh/crore display amounts with precision-aware tolerance, and rejects quantity × rate mismatches. Detailed source audit updated in [commit cf083be](https://github.com/jaljala044/nepse-smc-data/commit/cf083be7698d6c2c0704ff1cd506487f783398bc).


### Follow-up provenance lead — independent capture pipeline (2026-11-26)

- Inspected the public ANKITSANJYAL/nepse-pipeline source. Its floorsheet collector reads upstream totalElements, fetches all pages, archives raw payloads before parsing, upserts by contract ID, retries incomplete sweeps and applies uniqueness, required-field, positive-value, trade-date and amount-identity checks. The public workflow publishes the warehouse to Hugging Face after close.
- This establishes a concrete capture methodology to test, NOT a link between that pipeline and the SocrateAI CSV. SocrateAI's public repository contains no capture workflow, raw page archive or per-date metadata manifest; its meta/ directory is empty apart from .gitkeep.
- The published Hugging Face dataset card declares floorsheet coverage from 2026-08-19 with a gap 2026-08-26 through 2026-11-18. Therefore 2026-11-20 is a promising independent comparison date, but the page inspected did not expose date-specific contract rows/count, upstream totalElements or bronze evidence. Direct partition retrieval was unavailable in this execution environment; no cross-source row match is claimed.
- Updated data-repo audit: https://github.com/jaljala044/nepse-smc-data/commit/65e8ac1e285934477938894c63fe0087bcae49cd
- Still unresolved: 500-row vs 39,966-row extract mismatch; date-specific independent completeness proof; broader 281-equity floorsheet/OHLCV reconciliation. Keep absent symbols UNKNOWN and keep NO_TRADE, canonical promotion, broker-flow scoring and training disabled until evidence is recovered.
- Next recovery attempt: obtain the Hugging Face 2026-11-20 floorsheet partition and compare normalized contract IDs/rows against both local extracts, then recover date-specific upstream totalElements and page-level bronze evidence.


## 2026-11-26 — Per-symbol point-in-time feature bundles wired to V3 research scoring

- Updated `backend/app/feature_pipeline.py` to retain an evidence-bearing feature bundle for every symbol and pass that bundle through `score_feature_bundle()` rather than passing naked scalar values to the legacy scorer.
- Bundles now carry the upstream feature status, score, and selected provenance/context fields for Wyckoff, Minervini trend, relative strength, broker footprint (1W window), volume/VSA, liquidity, sector strength and SMC.
- The adapter only admits `status="observed"` plus a valid numeric score. Missing or non-observed feature outputs remain unavailable and are reflected in component coverage.
- **SMC score excluded intentionally:** current SMC feature output describes its score as an uncalibrated directional heuristic. The feature observations remain visible, but the weighted SMC component is marked `experimental_only` with no score until a reviewed/calibrated mapping exists. This corrected prior over-crediting of the SMC heuristic.
- Added regression assertions for bundle retention, component evidence status, SMC exclusion and recalculated coverage.
- Backend suite: **775 tests passed**, [run #45840667564](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45840667564).
- Backend contract tests passed: [run #45840667450](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45840667450).
- Integrated evidence audit passed: [run #45840668902](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45840668902).
- Historical data integrity passed: [run #45840667505](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45840667505).
- Tested code commit: `2898dcaf686fe828309c882fbebd9f22053b0617`.
- This remains a research feature pipeline, not a production scan recommendation path. The top-level `/v1/scan` is still fail-closed/research-only because market-regime, Stage-1 data gates, execution liquidity, horizon trade geometry and complete canonical input assembly are not connected. No BUY, ranked results or probability claims are enabled.
- Next: harden feature-input contracts (especially calendar alignment, exact session coverage and provenance for OHLCV/broker rows), then wire the research pipeline into an explicitly separate scan-preview endpoint without changing production ranking eligibility.


### Date-specific archive recovery — 2026-11-20 partition located

- Live Hugging Face repository tree inspection found `floorsheet/business_date=2026-11-20/part-0.parquet` in `AnkitSanjyal/nepse-market-data`.
- File size 840,136 bytes; tree OID `0f58264637283ce959ed54837fd92518a5534cfa`; LFS SHA-256 `7f52d0004418a7aa82a5930e84438968022a14e3acf94ac9e3e51c431ccbc480`.
- This confirms a date-specific partition exists, not that its contents or completeness have been verified. The dataset viewer's default tabular config is minute bars and does not expose this floorsheet parquet as its rows endpoint.
- Binary retrieval/decoding was not completed in this environment; browser automation could not start because its external wallet was out of funds. No retry was made. Data-repo audit updated: https://github.com/jaljala044/nepse-smc-data/commit/4866c9cedfaea5e9e329ccbe4757a14fbce80487
- Next: retrieve/decode this exact parquet file; compare contract IDs and normalized transaction fields against the 39,966-row SocrateAI file and 500-row local extract; then reconcile count, shares, turnover, distinct symbols and any upstream totalElements evidence. Current classification remains `INDEPENDENT_ARCHIVE_PARTITION_LOCATED_NOT_RECONCILED`; NO_TRADE, canonical promotion and broker scoring remain disabled.


### I. Feature-input contract hardening — implemented; CI validated (2026-11-26)

Final code/test commit: `ecda316910195b577a91ed0491419a38ca122b49`.

Updated `backend/app/feature_pipeline.py` and its regression tests so feature values cannot enter weighted V3 scoring solely because a row exists or has a point-in-time timestamp.

- **OHLCV scoring gate:** requires a supplied, unique, ascending canonical session list; each point-in-time OHLCV row must map to one of those sessions and carry `source_validation_status=verified`, a nonblank source ID, a valid SHA-256 payload digest, a verified adjusted/unadjusted price basis, and a clear/verified-adjusted corporate-action status.
- **Broker footprint scoring gate:** requires exact canonical trade-date alignment, `session_calendar_status=confirmed_open`, `floorsheet_coverage_status=verified_complete`, verified source status, source ID and payload digest. Unqualified rows are excluded from broker footprint scoring; raw broker rows remain available for descriptive identity-coverage diagnostics.
- **Sector scoring gate:** requires every expected sector member to have a verified, effective-dated membership record with explicit as-of verification, source ID and payload digest. Missing or ambiguous membership is not treated as neutral.
- **Per-symbol isolation:** OHLCV and broker eligibility is now evaluated per symbol, so one bad symbol does not automatically withhold every other symbol's eligible component scores. Snapshot-wide coverage and exclusions remain visible.
- **Coverage output:** the snapshot now exposes `input_contracts` with input/admitted/excluded row counts, per-row exclusion reasons, per-symbol eligibility and explicit snapshot-level score-eligibility flags.
- **Fail-closed behaviour:** unverified OHLCV, broker or sector inputs have their weighted component score withheld. Raw point-in-time price observations can still be emitted as descriptive diagnostics. Existing production/recommendation hard blocks remain unchanged.
- **Regression handling:** initial CI runs exposed two failures (broker identity diagnostics were inadvertently filtered with score inputs, and the OHLCV eligibility count was using the descriptive raw-row list). Both were corrected; the latest full run is green.

Latest commit validation:
- Backend unit tests: **776 passed**, [run 45842265582](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45842265582).
- Backend contract tests: passed, [run 45842265641](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45842265641).
- Integrated evidence audit: passed, [run 45842265609](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45842265609).
- Historical data integrity workflow: passed, [run 45842265882](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45842265882).

**Limitations / next contract work:** the snapshot-wide OHLCV flag remains conservative for cross-sectional components such as sector rotation; per-symbol Wyckoff/trend/volume and broker scoring now have isolated eligibility. A separate independent date-level floorsheet coverage manifest is still required so an absent symbol/date can be distinguished from a genuinely complete zero-contract result. Broker input rows still need an independent date-level floorsheet coverage manifest so an absent symbol/date can be distinguished from a genuinely complete zero-contract result. Sector membership producers must populate the new effective-date/as-of fields. Canonical calendar authority and upstream source authenticity remain separate data-governance gates; these code checks do not prove source truth. No canonical data promotion or production BUY authorization is implied.


### J. Date × security floorsheet coverage classifier — implemented; CI validated (2026-11-26)

Code commits:
- `ddb78c427d913ce7dbd46514a353d0325fdc3f2b` — `backend/app/floorsheet_coverage.py`
- `551d31046782cb13fa1834c560322e4ef4971f44` — `backend/tests/test_floorsheet_coverage.py`

Added a standalone evidence-gated classifier that produces one date × instrument cell with exactly one of:
- `TRADED`: verified positive contract observation and all session, daily coverage and instrument lifecycle gates pass.
- `NO_TRADE`: no contract observation, but the session is confirmed open, full daily capture is verified, daily controls reconcile, and the instrument is verified active on that date.
- `UNKNOWN`: any required session, capture, control, provenance or lifecycle evidence is absent/ambiguous.

Validation rules include unique session dates and instrument symbols, effective-dated instrument lifecycle, source IDs, SHA-256 payload digests, unique date × symbol observations, positive verified contract counts, and matching daily source-row/unique-contract controls. Output includes explicit reasons and evidence status per cell. Canonical promotion is hard-coded false.

Regression coverage: seven tests cover confirmed trade vs zero, missing/partial capture, unverified session, inactive instrument, duplicate observations, invalid hashes and unverified contracts.

CI on test commit `551d31046782cb13fa1834c560322e4ef4971f44`:
- Backend tests: **783 passed**, [run 45842689286](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45842689286).
- Backend contract tests: passed, [run 45842689315](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45842689315).
- Integrated evidence audit: passed, [run 45842689356](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45842689356).
- Historical data integrity: passed, [run 45842689311](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45842689311).

**Important limitation:** this is a reusable classifier and schema contract, not a populated production coverage manifest. Existing public archives still lack proven full session coverage and independently verified daily exchange controls. The classifier is not yet connected to the live feature pipeline, and no real-world date × symbol cell is upgraded by this code alone. The broker scoring gate remains fail-closed. No zero-trade claims, canonical promotion, training or BUY authorization are inferred from these tests.


### 2026-11-20 floorsheet — independent upstream capture count now verified

- Retrieved the full log for independent NEPSE pipeline workflow run [44748903787](https://github.com/ANKITSANJYAL/nepse-pipeline/actions/runs/44748903787), job 136331336130, completed SUCCESS on 2026-11-20.
- Collector recorded upstream totalElements=39,966; read 80/80 pages; parsed/held 39,966/39,966; 0 rejected rows; no empty pages; complete after one full sweep; published the Nov 20 Parquet partition.
- All floorsheet quality checks passed: 0 duplicate contract IDs, 0 required nulls, 0 amount identity failures, 0 nonpositive rate/quantity, 0 date mismatches, 352 symbols. Companion EOD checks passed for 352 securities, 0 duplicate symbols, 0 invalid high/low, 4 bounded quality flags and 1% drift from trailing median.
- SocrateAI candidate file independently has 39,966 rows and 352 symbols, with 10,602,468 shares and NPR 3,887,563,470.82 turnover; its row count and breadth match the independent capture log. Contract-level equality is not asserted because the Parquet rows were not decoded and compared.
- Provenance caveat: the same run log says `HF_BRONZE_REPO not set - raw responses not archived this run`. Therefore upstream count/quality evidence is strong, but page-level raw replay evidence is missing.
- Revised date status: `UPSTREAM_COUNT_RECONCILED_THIRD_PARTY_CAPTURE`; positive trades can be treated as third-party evidence, but symbol absence remains UNKNOWN until contract-level comparison or raw bronze recovery. Do not merge the 500-row extract or enable broker/manipulation scoring based on this alone.
- Detailed audit updated: https://github.com/jaljala044/nepse-smc-data/commit/04b48672f7bb9631bbb414ef7e78b75d8876f3ee


### 2026-11-20 floorsheet completeness — resolved by exact cross-source reconciliation

- Independent NEPSE pipeline run [44748903787](https://github.com/ANKITSANJYAL/nepse-pipeline/actions/runs/44748903787): upstream total 39,966; 80/80 pages; held 39,966/39,966; zero rejected/empty; all quality checks PASS.
- Downloaded the pipeline Parquet and SocrateAI CSV in data-repo CI. Exact normalized trade multiset match: **39,966/39,966, zero unmatched on either side**. Both have 352 symbols, 10,602,468 shares and NPR 3,887,563,470.82 turnover. Data audit workflow [45843030655](https://github.com/jaljala044/nepse-smc-data/actions/runs/45843030655) passed.
- The apparent 500-row extract mismatch is explained: 500/500 trade identities are contained in the full session file, with 39,466 additional full-session rows and zero unmatched local identities. Amount field is abbreviated/rounded: 210 exact; 46 within NPR 1; 138 within NPR 10; 21 within NPR 100; 85 above NPR 100. It is a partial sample, not a conflicting full-session source.
- **UNL on 2026-11-20: TRADED** — 4 contracts, 50 shares, NPR 2,408,700.00 turnover. Contract rows are recorded in the data-repo audit and machine-readable manifest. This does not resolve UNL on 2026-11-26 or other dates.
- Date status: `VERIFIED_COMPLETE_BY_INDEPENDENT_UPSTREAM_CAPTURE`. Caveat: pipeline raw bronze repository was not configured for that run, so raw page replay is unavailable. Scope is one date only; other dates in the 281-equity completeness project remain to be audited. No global canonical promotion or model training.
- Data audit report/manifest commit: https://github.com/jaljala044/nepse-smc-data/commit/53fbed2fee581c97822a6e3b90322719aacb656d and manifest commit 3de09c870c8d2f2618898072c2e029ff1f541743.


### Reproducible Nov 20 cross-source audit merged

- Added `tools/reconcile_nov20_independent_floorsheet.py` and extended the existing floorsheet CI workflow to download the independent Parquet + SocrateAI CSV, compare normalized trade multisets, report local partial-extract identity/amount deltas, emit per-symbol metrics and UNL contract detail, and upload the JSON artifact.
- Clean PR #16 merged after both CI jobs passed: https://github.com/jaljala044/nepse-smc-data/pull/16
- CI run: https://github.com/jaljala044/nepse-smc-data/actions/runs/45843631263 (audit job and existing reconciliation tests both SUCCESS).
- Merge commit: `57ee5507bef77e457bdbbb75a0963c25786cdc25`.
- Superseded stale PR #15 closed; no duplicate open implementation remains.


### Recent floorsheet parity expanded to three dates

- Merged PR #17: https://github.com/jaljala044/nepse-smc-data/pull/17, commit `ad79a4493ca69df4ed16c29401c8f0e12c09627c`.
- CI matrix run [45844039616](https://github.com/jaljala044/nepse-smc-data/actions/runs/45844039616) passed all date jobs and regression tests.
- 2026-11-19: 40,837 Parquet rows; exact multiset match to SocrateAI CSV; 347 symbols; 9,437,842 shares; NPR 3,877,645,728.62; UNL 8 contracts / 80 shares / NPR 3,854,360.
- 2026-11-24: 52,387 rows; exact multiset match; 350 symbols; 14,670,177 shares; NPR 5,553,019,249.46; UNL 8 contracts / 72 shares / NPR 3,501,589.
- These two dates are `CROSS_SOURCE_PARITY_CONFIRMED_COMPLETENESS_NOT_YET_VERIFIED`: no date-specific upstream totalElements/full-pagination capture logs recovered. Positive UNL trades are evidenced; absences remain UNKNOWN.
- 2026-11-20 remains the only date in this batch with verified upstream totalElements=39,966, 80/80 pages and exact full-session cross-source match.
- Detailed report and JSON manifest commits: https://github.com/jaljala044/nepse-smc-data/commit/fcb3ae9e534129d4469b5f1d863a096940f00069 and 96ed31e5db64d5b2b7202d821d51ea50c9f0aea4.


## 2026-11-26 — floorsheet coverage integration readiness

- Reviewed the current date × security classifier, its seven unit tests, explicit Urek/Samir source profiles, archive acquisition utility, 2026-11-24 Samir/Mero capture audit, SocrateAI same-day comparison and broker-code coverage review.
- Added [FLOORSHEET_COVERAGE_INTEGRATION_READINESS_2026-11-26.md](FLOORSHEET_COVERAGE_INTEGRATION_READINESS_2026-11-26.md), commit `ef2cbb98098f6d2be359f249707ad84984ed182e`.
- Confirmed the 2026-11-24 SocrateAI file has 52,387 unique contracts and contains all 52,369 Samir contracts plus 18 records that reconcile the published MeroLagani quantity/amount totals. This is same-day consistency evidence, not independent source lineage or an exchange completeness certificate.
- Confirmed Samir's date field is generated from scraper `date.today()`; it must not be treated as an independently verified exchange trade date without page/date evidence.
- Confirmed 91 observed broker codes match the current CDSC CM-number directory, but effective-dated historical broker entity identity remains unresolved. Broker codes are execution-channel identifiers, not beneficial-owner evidence.
- **No archive-to-classifier adapter or populated 281-equity coverage matrix was claimed or promoted.** Current pinned sample does not justify setting `complete_verified` / `reconciled` daily evidence, and exact point-in-time instrument lifecycle plus primary session calendar remain incomplete.
- Classifier remains review-only; unknown is mandatory when capture, controls, session or lifecycle evidence is incomplete. Canonical promotion, broker scoring and BUY authorization remain blocked.
- Next implementation gate: resolve source-use rights and acquire reproducible pinned daily raw bytes; then parse source-specific schemas, reconcile contract IDs and daily controls, and join only to verified sessions and effective-dated instrument IDs.


## 2026-11-26 — SocrateAI source-profile adapter

- Added an explicit pinned SocrateAI 2026-11-24 CSV source profile in `backend/app/floorsheet_source_profiles.py`, commit `bbd65f9baa6063e561059c01485ea9574f0bf982`.
- Added exact header review and explicit mapping for `transaction,symbol,buyer,seller,quantity,rate,amount,date`; recorded pinned commit, Git blob SHA-1 and expected byte size. Profile status explicitly says lineage and completeness are unverified.
- Added parser/schema tests, including a test that parsing does not promote source trust; corrected CSV fixture line breaks in commit `630a05f6c82fc456b6b05402830cf9de7b95b57d`.
- CI on `630a05f6c82fc456b6b05402830cf9de7b95b57d`: backend tests **786 passed** (run 45845056584); unit test workflow passed (45845056512); integrated evidence audit passed (45845056446); historical data integrity workflow passed (45845056635). Logs and job conclusions inspected.
- The evidence audit's security-coverage report remains skipped because verified universe, calendar or OHLCV inputs are unavailable. Passing CI validates code and existing audits, not archive completeness.
- This is a schema/parser adapter only. No raw SocrateAI archive was acquired into canonical storage; no date × security coverage cells were upgraded; no broker score or BUY authorization was enabled.


## 2026-11-26 — cross-source contract reconciliation engine

- Added `backend/app/floorsheet_cross_source.py` to compare two independently parsed source datasets by (trade date, contract ID), enumerate exact shared contracts, conflicting shared fields, and source-only contract keys, and calculate source-specific contract/quantity/gross-amount totals.
- The comparator rejects empty or untyped inputs and duplicate date/contract keys. It explicitly sets `source_independence_verified=false`, `daily_capture_completeness_verified=false`, `coverage_admission_allowed=false` and `canonical_promotion_allowed=false`; matching rows do not certify completeness or independence.
- Added five unit tests covering exact overlap, source-only records, field conflicts, totals, duplicate keys and invalid inputs.
- CI on commit `5c79285099f42e93dcc7b3bf80bab513f7bc5c5f`: backend tests **797 passed** (run 45845284256); standard unit workflow **797 passed** (run 45845284092); integrated evidence audit passed (run 45845284090); historical data integrity passed (run 45845284193). Job conclusions and test logs inspected.
- The historical integrity workflow's pinned inventory/coverage generation passed; this does not turn candidate archive inventory into verified exchange coverage.
- Next: add a date/contract identity anomaly report for cases where the same contract ID appears under different trade dates across source files; then run the comparator on pinned raw files only when reproducible raw bytes are acquired and rights permit. Keep the 2026-11-24 pair review-only until lineage, trade-date semantics, rights and point-in-time universe/session controls are resolved.


## 2026-11-26 — P4.14 contract-date identity audit

- Added `backend/app/floorsheet_identity_audit.py` and `backend/tests/test_floorsheet_identity_audit.py`, commits `6b51623b5e3d7458ddf7bcd0b0a13f3a95b79fbd` and `8a43afaf8269532706934e40ed17f9af53076780`.
- Audit reports (a) same contract ID on multiple dates within a source, (b) cross-source date disagreements for shared contract IDs, and (c) diagnostic YYYYMMDD-like contract-ID prefixes that disagree with the CSV date.
- Prefix semantics are explicitly unverified and are never used to correct dates. Report is review-only; `trade_date_authority_verified=false`, `coverage_admission_allowed=false`, and `canonical_promotion_allowed=false`.
- Five tests cover cross-source date conflict, within-source reuse, valid date-prefix disagreement, invalid/non-date prefixes, and invalid inputs.
- CI on `8a43afaf8269532706934e40ed17f9af53076780`: backend tests **802 passed** (run 45845610879); standard unit tests **802 passed** (run 45845610858); integrated evidence audit passed (run 45845610874); historical data integrity passed (run 45845610982). Backend test logs and all workflow job conclusions inspected.
- Historical data integrity workflow completed its pinned broker-party derivation, inventory generation and source-separated date-coverage report successfully. These remain candidate archive inventory/coverage artifacts, not primary exchange verification.
- Next: compose a single reproducible report runner that applies cross-source comparison and identity anomaly checks to two locally acquired pinned CSV byte streams, validates each file SHA-256 against the pinned profile, and emits JSON only. Do not download or promote source data until rights and acquisition provenance are resolved.


## 2026-11-26 — reproducible pinned archive-pair audit runner

- Added `backend/app/floorsheet_archive_pair_audit.py`, commit `e50cae794863db455063f57140dd378ad2f8ff1e`.
- Runner accepts two caller-supplied raw CSV byte payloads, source IDs, explicit source mappings and independently supplied expected SHA-256 digests. It verifies both exact payload hashes before parsing, then runs the cross-source contract comparator and contract-date identity audit.
- Output includes per-file hash, parsed/rejected row counts, source comparison and identity findings. Rejected rows downgrade the result to `review_only_with_rejected_rows`; hash mismatch aborts before parsing.
- Hard-coded fail-closed fields: source independence, daily completeness, source rights, coverage admission and canonical promotion all remain false. Runner performs no network fetch and does not imply permission to acquire/redistribute publisher data.
- Added four tests for hash-checked parsing/comparison, cross-source date findings, rejected-row status and invalid payload/digest.
- CI on `32efd5857ce2c287c3c0ffef86e5322ef6e3b4b9`: backend tests **806 passed** (run 45845827979); standard unit tests **806 passed** (run 45845828021); integrated evidence audit passed (run 45845828091); historical data integrity passed (run 45845828045). Test logs and completed job conclusions inspected.
- Historical integrity workflow successfully generated its source-separated date-coverage and pinned inventory artifacts; those are still candidate archive outputs, not primary exchange calendar or daily completeness certification.
- Next: add a documented CLI wrapper and run the pair audit on reproducibly acquired raw files only after rights/provenance approval; record exact file hashes and outputs. If raw bytes remain unavailable, do not substitute fabricated fixtures or source summaries for a real audit.


## 2026-11-26 — pinned archive-pair CLI

- Added `backend/audit_floorsheet_archive_pair.py`, commit `0448731fdfdd9df84df01914048c56da6e679cd6`.
- CLI supports the explicit Samir, SocrateAI and Urek source profiles; validates the exact observed header schema, requires source IDs and caller-supplied expected SHA-256 digests, reads local raw bytes only, and writes a JSON report.
- It performs no network fetch and has no option to promote data. The underlying audit hard-codes rights, source independence, daily completeness, coverage admission and canonical promotion to false.
- CI on `0448731fdfdd9df84df01914048c56da6e679cd6`: backend tests **806 passed** (run 45846005770); standard unit tests **806 passed** (run 45846005736); integrated evidence audit passed (run 45846005989). Test logs and job conclusions inspected.
- No actual source files were run through the CLI in this session because the raw pinned CSV byte payloads and their acquisition/right-to-use evidence have not been made available in the scanner repository. The CLI's correctness is covered by the underlying hash/parse/comparison unit tests; source-data findings remain ungenerated.
- Next: obtain approved reproducible local source bytes and expected SHA-256 values, execute the CLI on the pinned pair, inspect its JSON and exception ledger, and then add verified date/session/instrument evidence only where independently supported. If access/rights remain unresolved, keep this integration at review-only status.


## 2026-11-26 — P4.16 archive audit hardening

- Hardened `backend/app/floorsheet_archive_pair_audit.py` to retain every rejected CSV row in a row-numbered exception ledger and to preserve exact/conflicting duplicate contract rows for review. Duplicate date/contract keys now block cross-source comparison until adjudicated; the audit does not silently deduplicate.
- Hardened `backend/audit_floorsheet_archive_pair.py` to verify profile-pinned file byte size, Git blob SHA-1, and Samir's pinned raw SHA-256 before accepting a local file. JSON output includes repository, pinned revision/path, observed local size/hash, caller expected hash, header review and source evidence status.
- Added regression coverage for empty parsed sides, rejected-row retention, duplicate-key blocking, CLI profile header review, source manifest construction and pinned-file mismatch rejection.
- CI at commit `1197c24a2158822729a396036aee0ca9121bc697`: backend tests **821 passed** (run 45847568824); standard unit tests **821 passed** (run 45847568785); integrated evidence audit passed (run 45847568797). Logs and final job conclusions inspected.
- Repository inspection found the smaller `02_floorsheet_daily` files use abbreviated amount strings (e.g. K/Lac) and are not accepted as exact canonical transaction inputs. A full-session CSV also exists in the data repository, but the available GitHub content interface did not provide its full raw bytes in this session. The SocrateAI and Samir source profiles pin different raw sizes/objects; similarly named files are not interchangeable.
- **Real pair execution not yet performed.** No claim is made that the full Samir/SocrateAI archive pair was reconciled. The runner now refuses wrong pinned object hashes/sizes and preserves rejected/duplicate exceptions. Actual execution requires the exact pinned local bytes and acquisition/usage provenance.
- All source independence, completeness, rights, coverage admission and canonical promotion gates remain false. No data was promoted and UNL remains governed by the generic UNKNOWN policy.


### P4.16 follow-up — stricter archive acceptance and row-quality gate

- CLI now validates exact pinned source-object metadata before parsing: expected byte size, Git blob SHA-1 for pinned Samir/SocrateAI objects, and pinned raw SHA-256 where available. Caller-supplied SHA-256 is still independently checked by the pair-audit runner.
- Cross-source comparison is now withheld when either side has duplicate contract keys or any quantity × rate vs reported amount exception beyond the configured NPR 0.01 tolerance. All duplicate/rejected/amount-exception rows remain in the JSON review ledger.
- Added CLI tests for source-profile header validation, manifest generation and pinned-object size rejection; added amount-arithmetic exception regression.
- CI at commit `e92fa561f6217bcf09783ffc26f6676a83a64e83`: backend tests **822 passed** (run 45847792155); standard unit tests **822 passed** (run 45847792069); integrated evidence audit passed (run 45847792074); historical data integrity passed (run 45847792158). Test logs and completed workflow conclusions inspected.
- Real Samir/SocrateAI pair execution remains pending exact local raw files; no synthetic substitute or summary-derived comparison was run.


## P4.17 — actual pinned floorsheet archive reconciliation completed (2026-11-26)

- Added reproducible GitHub Actions workflow `.github/workflows/p417-pinned-archive-reconciliation.yml`. Successful run: [#45849142578](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45849142578). Review-only JSON artifact ID `15132074862`.
- Downloaded the exact SamirWagle commit/file and SocrateAI commit/file; both pinned Git blob SHA-1 and byte-size checks passed. Full payload SHA-256 values are recorded in `docs/P4.17_PINNED_FLOORSHEET_ARCHIVE_RECONCILIATION_2026-11-26.md`.
- First real execution exposed a parser defect: Samir numeric fields use thousands separators. Corrected decimal parsing to accept only valid 3-digit grouping and reject malformed grouping. Added regression tests for grouped values, malformed groups and exact Decimal preservation.
- Final execution: Samir **52,369/52,369** rows parsed; SocrateAI **52,387/52,387** parsed; zero rejected rows, duplicates or quantity × rate arithmetic exceptions.
- Contract comparison: **52,369 exact shared records**, **0 shared-field conflicts**, **0 Samir-only**, **18 SocrateAI-only**. No same-contract date collisions or cross-source date disagreements were observed.
- The 18 SocrateAI-only records sum to **7,831 shares / NPR 1,350,692.80**. Point-in-time 2026-11-25 security snapshot/candidate classifications identify 16 RSY2 mutual-fund trades, one NMLBBLP promoter-share trade and one ICFCD89 debenture trade. They are out of ordinary-equity scanner scope; retain in raw reconciliation, do not add to the equity universe.
- SocrateAI totals match the indexed MeroLagani 2026-11-24 quantity and gross-amount controls exactly. This is same-day arithmetic/set consistency, not independent source-lineage or exchange completeness proof: Samir's scraper is MeroLagani-derived and SocrateAI's upstream capture route remains unverified.
- **Disposition:** high-confidence one-day transaction-set consistency; LOW CONFIDENCE for source independence and daily completeness; review-only. Source rights, official session completeness, effective-dated 281-equity master, coverage admission, broker scoring and production BUY authorization remain blocked.
- Detailed report: [P4.17 pinned floorsheet archive reconciliation](docs/P4.17_PINNED_FLOORSHEET_ARCHIVE_RECONCILIATION_2026-11-26.md).


- Follow-up scope caveat: 52,369 is the cross-source shared-contract count, **not** a verified ordinary-equity contract count. The complete 52,369 shared rows have not yet been joined to the effective-dated 281-equity register; other shared records may also be out of scope. The 18 one-sided rows alone have been classified from the dated snapshot.
- CI after the P4.17 report/progress commits: backend unit tests **836 passed** (run 45849859966; log inspected). P4.17 pinned archive workflow itself completed successfully (run 45849142578) and uploaded the JSON artifact.

## 2026-11-26 — P4.18 floorsheet instrument-scope audit hardening

- Added `backend/audit_floorsheet_symbol_scope.py` and focused tests to reconcile symbols observed in the pinned 2026-11-24 Samir/SocrateAI floorsheet pair against the dated equity crosswalk, target-universe candidate list and 2026-11-25 security snapshot.
- Scope outcomes are explicitly review-only: ordinary-equity candidates, mutual funds, promoter shares, debentures, bonds, equity candidates absent from the crosswalk, snapshot-only unclassified instruments, and UNKNOWN symbols. Unknowns are not promoted; archive absence is not NO_TRADE.
- Hardened the audit to require the exact trade date (2026-11-24), exact security-snapshot date (2026-11-25), and row-for-row symbol/ID/name/status/date agreement between the 281-row equity crosswalk and dated security snapshot. It fails closed on date drift, missing snapshot matches, crosswalk identity conflicts and duplicate contract keys.
- Direct CSV reconciliation of the committed reference files: equity crosswalk **281 rows**, security snapshot **573 rows**, target candidates **325 rows** (278 Equity + 47 Mutual Fund); **zero crosswalk/snapshot identity conflicts** across the 281 crosswalk symbols.
- Added regression cases for instrument classification including bonds, wrong trade date, crosswalk/snapshot identity conflict, equity candidate missing from crosswalk, and duplicate contract keys. The P4.17 workflow and historical integrity workflow now run the focused scope tests.
- Latest implementation/test/workflow commits include `17241d8`, `4cde582`, `0c24d7b`, `a18da38`, `bb594d2`, `e713b1d`, `3c4353d` and `859d1f3`.
- **Execution status:** no CI status or workflow-run result is visible through the currently available commit-status/workflow query. The audit has not yet been run on the real pinned pair after this hardening. No symbol scope is admitted to canonical coverage and no data is promoted.

## 2026-11-26 — P5.2c official summary activity validation hardening

- Extended `backend/capture_nepse_market_summary_history.py` to distinguish mere date-field presence from a validated activity record. A date is listed as activity-confirmed only when it has exactly one summary row and positive, parseable values for total turnover, traded shares, transaction count and traded scrip count.
- Duplicate summary dates, missing/invalid/nonpositive activity metrics and invalid dates remain unverified. The report separately emits candidate dates with validated activity and dates without it. The canonical-calendar promotion flag remains hard-coded false.
- Added regression tests for positive activity, zero-activity rows, duplicate-date rejection, missing activity metrics and list payloads with no recognized date field. The historical integrity and scheduled capture workflows now execute the focused parser tests before their other work.
- Implementation commits: `eecb1aa` and `68ddb3a`; test commits: `1e90ea2` and `b7f24a2`; workflow commits: `8c6cc03` and `6e1bf85`.
- **Execution status:** tests and live official API capture have not yet been observed passing in this work session. No candidate date has been promoted. The 616-date inventory remains `candidate_unverified` until date-by-date source evidence and review are complete.


## P4.18 — dated instrument-scope reconciliation completed (2026-11-26)

- Added `backend/audit_floorsheet_symbol_scope.py` and `backend/tests/test_floorsheet_symbol_scope.py`; integrated the audit into the pinned P4.17/P4.18 workflow.
- The scope runner checks every row is dated 2026-11-24, validates the 281-row equity crosswalk against the 2026-11-25 security snapshot by ID/name/active status/snapshot date, and classifies every observed symbol without inferring scope from ticker spelling.
- Successful workflow: [#45851300443](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45851300443), artifact ID `15132588935` (pair and symbol-scope JSON reports).
- Across **350 unique observed symbols** in 52,369 Samir + 52,387 SocrateAI rows: 279 equity-crosswalk candidates, 43 mutual funds, 23 debentures, 4 promoter shares and 1 bond. Zero unknown or unclassified symbols after adding explicit bond-name handling.
- **Two equity crosswalk symbols, BNL and NLO, were not observed** in these files. Four mutual-fund candidates (C30MF, NICEF, RMF2, SFMF) were also not observed. Absence is not proof of NO_TRADE; retain UNKNOWN until complete session/security capture and controls exist. Mutual funds remain excluded from the equity scanner.
- The 52,369 shared contracts are a source-overlap count, not an equity-contract count. Shared rows also contain out-of-scope instruments. The 18 one-sided records are 16 mutual-fund RSY2 trades, one promoter-share NMLBBLP trade and one ICFCD89 debenture trade.
- CI at commit `bbd19f9eed0651056acd75ba57b23367ccce4c66`: backend tests **845 passed** (run 45851300651; log inspected). P4.17/P4.18 archive + scope workflow passed (run 45851300443).
- Detailed report: [P4.18 floorsheet symbol scope reconciliation](docs/P4.18_FLOORSHEET_SYMBOL_SCOPE_RECONCILIATION_2026-11-26.md).
- **Disposition:** one-day instrument-scope partition is review-only. Official session completeness, source independence/rights, full 281-equity daily coverage, canonical promotion and production BUY authorization remain blocked.

### P4.19 next

Reconcile the 279 observed equity candidates against independently verified 2026-11-24 session status and per-security controls; investigate BNL/NLO absence without treating it as zero trades; then repeat on further overlapping dates.


## P4.19 — 2026-11-24 session and security controls (initial investigation, 2026-11-26)

- Date-level cross-check: the 2026-11-24 SocrateAI row set totals **52,387 transactions, 14,670,177 shares, NPR 5,553,019,249.46 and 350 unique symbols**. ShareSansar's contemporaneous report independently publishes 52,387 transactions, 14,670,177 shares and 350 companies, with turnover Rs 5.55 Arba; the MeroLagani indexed datewise page reports exact quantity and gross turnover. Treat these as secondary published controls, not official NEPSE raw-response evidence.
- The 18 SocrateAI-only contracts exactly close the full difference between Samir's 52,369-row subset and the MeroLagani published quantity/turnover totals. This supports high-confidence arithmetic consistency, not source independence or exchange completeness.
- BNL and NLO absence investigation: MeroLagani company detail currently reports BNL last traded 2026-11-23 and NLO last traded 2026-09-30, with NLO 30-day average volume 0. These support sparse/no recent execution but are third-party page fields, not primary per-security NO_TRADE controls. Both remain UNKNOWN in the canonical coverage matrix.
- NLO bonus-share listing was announced/listed on 2026-11-25; retain this as a separate dated corporate-action event and do not treat it as a 2026-11-24 trade or apply an adjustment without the correct ex-date policy.
- Detailed report: [P4.19 initial session and security control investigation](docs/P4.19_2026-11-24_SESSION_AND_SECURITY_CONTROLS_2026-11-26.md).
- **Remaining:** capture immutable official NEPSE market-summary-history response; obtain date-specific per-security EOD volume/turnover controls for all 279 observed equities plus BNL/NLO; verify effective-dated lifecycle and repeat on additional overlapping dates. No coverage cells, source rows, broker scores or BUY signals admitted.
- **Disposition:** P4.19 initial investigation complete; full P4.19 acceptance remains open and LOW CONFIDENCE for full-day/per-security completeness.

### P5.2c execution note

- The latest main-branch historical-integrity workflow [#45851207167](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45851207167) and the P4.17/P4.18 workflow [#45851300443](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45851300443) both completed successfully. The parser tests are included in the historical-integrity workflow; this does **not** mean the scheduled/live official market-summary capture has run or that any calendar dates were promoted.


## P4.19 — three-date pinned archive comparison completed (2026-11-26)

- Added `backend/audit_floorsheet_archive_window.py` and tests. The runner verifies exact Git blob SHA-1 + byte size for three pinned overlapping dates and computes full-file SHA-256 before parsing/comparison.
- Dates: 2026-11-19, 2026-11-20 and 2026-11-24. Successful workflow: [#45851945767](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45851945767); artifact ID `15132514513`.
- Across the three dates: **133,114 exact shared contracts**, **76 SocrateAI-only**, **0 Samir-only**, **0 shared-field conflicts**, **0 rejected rows** and **0 amount arithmetic exceptions**.
- SocrateAI-only rows by date: 19 Nov 19 records / 2,450 shares / NPR 22,432.00; 20 Nov 39 records / 39,950 shares / NPR 4,814,040.21; 24 Nov 18 records / 7,831 shares / NPR 1,350,692.80. Aggregate: 76 records / 50,231 shares / NPR 6,187,165.01.
- Do not generalize the P4.18 24-Nov out-of-scope classification to the 19-Nov and 20-Nov one-sided rows; P4.20 must classify those rows individually against dated scope evidence.
- CI at commit `d3a391d1cd02ea9f35bb83864332103edbf96932`: backend tests **848 passed** (run 45851946021; log inspected). P4.17–P4.19 multi-date workflow passed (run 45851945767).
- Detailed report: [P4.19 multi-date floorsheet reconciliation](docs/P4.19_MULTI_DATE_FLOORSHEET_ARCHIVE_RECONCILIATION_2026-11-26.md).
- **Disposition:** three-date transaction-set consistency; source independence, official session status, per-security completeness and source rights remain unverified. Review-only; no canonical promotion.

### P4.20 next

Classify the 19-Nov and 20-Nov one-sided records by dated instrument scope, compare them with independent date-specific controls, and expand the overlap sample without treating any source-only row as a missing equity trade until its instrument class and source lineage are established.


## P4.20 — one-sided archive instrument-scope classification completed (2026-11-26)

- Added `backend/audit_floorsheet_one_sided_scope.py` and focused regression tests; integrated the audit into the pinned three-date archive workflow.
- Classified all **76 SocrateAI-only contracts** from 2026-11-19, 2026-11-20 and 2026-11-24 against the 2026-11-25 security snapshot, equity crosswalk and target-candidate registry.
- Current-snapshot scope-hint results: **59 mutual-fund**, **11 promoter-share**, **6 debenture** contracts; **0 ordinary-equity candidates**, **0 unclassified snapshot-only**, **0 unknown**.
- Date partitions: 19-Nov = 19 RSY2 mutual-fund contracts; 20-Nov = 24 RSY2 mutual-fund, 10 ILBSP promoter-share and 5 debenture contracts (ICFCD89 and NBLD87); 24-Nov = 16 RSY2 mutual-fund, 1 NMLBBLP promoter-share and 1 ICFCD89 debenture contract.
- Aggregate one-sided rows: **50,231 shares / NPR 6,187,165.01**. The 20-Nov variance is 39,950 shares / NPR 4,814,040.21.
- Successful P4.20 workflow: [#45853427659](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45853427659), artifact ID `15135245912`. All substantive workflow steps passed, including pinned fetches, three-date reconciliation, one-sided classification and upload.
- Full backend suite: **854 tests passed**, run [#45853295329](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45853295329). The later workflow-only summary enhancement was followed by backend suite success [#45853428193](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45853428193).
- Detailed report: [P4.20 one-sided instrument-scope reconciliation](P4.20_ONE_SIDED_INSTRUMENT_SCOPE_RECONCILIATION_2026-11-26.md).
- **Critical limitation:** the 2026-11-25 registry is a current snapshot scope hint, not an effective-dated historical instrument master for 19/20/24-Nov. Historical identity remains unverified. This does not prove source independence, daily completeness, official session status or source rights.
- **Disposition:** classification passed, review-only. No coverage admission, canonical promotion, broker scoring, training promotion or BUY authorization.

### P4.21 next

Obtain historical effective-dated security identity/lifecycle evidence for the 19/20-Nov one-sided symbols; reconcile date-specific aggregate controls for all three dates using genuinely independent evidence; investigate the 20-Nov 39-contract / NPR 4.814m variance; then expand the pinned overlap window. Keep source rights, official session verification and per-security coverage fail-closed.

## P4.21 — date-specific daily-control cross-check (initial review, 2026-11-26)

- Added [P4.21 daily-control cross-check report](P4.21_DAILY_CONTROL_CROSSCHECK_2026-11-26.md) for 19, 20 and 24 November.
- 19-Nov ShareSansar and HamroShare published counts align with SocrateAI (40,837 contracts / 9,437,842 shares); NepseAlpha's published turnover aligns exactly at NPR 3,877,645,728.62.
- 20-Nov HamroShare and NepseTrading align with SocrateAI (39,966 contracts / 10,602,468 shares); NepseAlpha turnover aligns exactly at NPR 3,887,563,470.82. ShareSansar 20-Nov article repeats 19-Nov's share/transaction counts and is flagged as a likely stale/cross-date duplicate.
- 20-Nov Nepse Decode publishes a conflicting summary (37,740 transactions / 9,998,302 shares / NPR 3,691,342,187.97). Raw payload, capture time and aggregation scope remain unverified; preserved as an unresolved exception.
- 24-Nov ShareSansar/MeroLagani published controls and NepseAlpha turnover align numerically with SocrateAI, as previously recorded.
- Numerical alignment is **not** proof of independent source lineage. No immutable raw official NEPSE daily-summary responses or complete per-security official controls were acquired. Source independence, session completeness, historical security identity and rights remain unverified.
- **Disposition:** secondary-control comparison only, LOW CONFIDENCE for independence and completeness. No canonical promotion or coverage admission.

### P4.21 remaining

Acquire date-matched raw official NEPSE summary responses and per-security controls, establish publisher/source lineage, and resolve the Nepse Decode 20-Nov discrepancy. Continue historical lifecycle verification for one-sided instrument symbols before using any classification as historical fact.



## P4.21 — three-date per-symbol floorsheet/EOD controls completed (2026-11-26)

- Added `backend/audit_floorsheet_eod_controls.py` and focused tests; integrated pinned EOD retrieval and reconciliation into the P4.17 archive workflow.
- Compared SocrateAI transaction-level floorsheet aggregates against pinned EOD volume and turnover from `srijankarki07/nepse-data@688d59c03915dcee73ecad4230d2083a41c61764`.
- Results: **1,049 / 1,049 symbol-date pairs exact** — 347 on 19-Nov, 352 on 20-Nov and 350 on 24-Nov. Zero mismatches, zero floorsheet-only symbols, zero EOD-only symbols; total volume and turnover differences were exactly zero on each date.
- Date-level totals: 19-Nov 9,437,842 shares / NPR 3,877,645,728.62; 20-Nov 10,602,468 / NPR 3,887,563,470.82; 24-Nov 14,670,177 / NPR 5,553,019,249.46.
- This independently validates arithmetic agreement between transaction aggregates and a pinned third-party EOD dataset for the three observed dates. It does **not** prove source independence, exchange authority or daily completeness; the source chains may share upstream data.
- Successful workflow: [#45854170918](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45854170918), artifact ID `15136360063`; focused EOD control suite **5 tests passed**.
- Detailed report: [P4.21 three-date floorsheet/EOD control reconciliation](docs/P4.21_THREE_DATE_FLOORSHEET_EOD_CONTROL_RECONCILIATION_2026-11-26.md).
- **Disposition:** exact third-party arithmetic control, review-only. No canonical promotion, broker scoring, training admission or BUY authorization.

### P4.22 next

Extend the pinned floorsheet/EOD comparison to additional overlapping dates, preferably a 20–30 session sample; add an effective-dated historical instrument registry rather than relying on current-snapshot hints; investigate whether the EOD and floorsheet datasets share upstream lineage; preserve official NEPSE raw daily controls where accessible. Continue to fail closed on source independence, rights and completeness.

## P4.21 — official NEPSE aggregate capture and reconciliation completed (2026-11-26)

- Strengthened `backend/capture_nepse_market_summary_history.py` to require HTTPS, approved NEPSE hostname, expected endpoint path and HTTP 200 before accepting a response as official. Added a negative-origin regression test. Capture workflow now triggers on capture-code/test/workflow changes and uses Nepal local date for the evidence directory.
- Successful official capture: [workflow #45854574932](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45854574932), artifact ID `15134617498`. NEPSE endpoint returned HTTP 200; raw response 31,150 bytes; SHA-256 `74165b75b936a920f83ee1d3dc21955a50ef1afaac43e569c719d79d665fb95f`; 229 unique dated summary rows from 2025-11-26 to 2026-11-26, zero duplicate/invalid dates and 229 rows with positive daily activity metrics.
- Immutable raw response and metadata committed at `data/evidence/raw/nepse/market-summary-history/2026-11-26/`, commit `043344174e7f048560a112c294d11a727289ac87`.
- Added `backend/audit_official_market_summary_reconciliation.py` and tests. The audit verifies the raw response SHA-256 against its capture report, validates official endpoint host/path/status, and compares transaction count, shares, turnover and traded-scrip count for 19, 20 and 24 Nov.
- **SocrateAI matches all 12/12 official aggregate controls exactly** across the three dates. Samir mismatches all four metrics on all three dates, with deficits matching the 19/39/18 one-sided contract variances already recorded. This is official daily aggregate corroboration only; it does not establish individual-contract accuracy, per-security completeness, source independence or historical instrument identity.
- P4.17 reconciliation workflow [#45854828580](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45854828580) succeeded, including the new official aggregate comparison step. Artifact ID `15134937413`. Full backend suite [#45854828626](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45854828626): **864 tests passed**.
- Detailed report: [P4.21 official NEPSE aggregate reconciliation](P4.21_OFFICIAL_NEPSE_AGGREGATE_RECONCILIATION_2026-11-26.md).
- **Disposition:** official aggregate controls verified for these three dates. Per-security completeness, official full floorsheet, source rights and source lineage remain unverified. No canonical floorsheet promotion, coverage admission, broker scoring, training/backtest promotion or BUY authorization.

### P4.22 next

Investigate official NEPSE `securityDailyTradeStat` historical date support and capture a raw, immutable date-specific response for 19/20/24-Nov if the endpoint permits. If it only returns current-session data or historical dates are rejected, preserve the exact response and keep per-security controls UNKNOWN. Compare symbol-level totals only after historical instrument identity and instrument-class scope are independently validated.

## P4.22 — official per-security history and 281-equity reconciliation completed (2026-11-26)

- Captured NEPSE bulk daily price-volume rows for 19/20/24-Nov via `/api/nots/nepse-data/today-price`: 347, 352 and 350 unique symbols respectively, one page each. These match official market-summary-history `tradedScrips` exactly.
- Captured per-security history via `/api/nots/market/history/security/{security_id}` for all 281 equity crosswalk candidates over 19–24 Nov. **281/281** current security IDs match the 2026-11-25 crosswalk; all 281 symbols returned rows for 19, 20, 23 and 24 Nov, one page per symbol. Historical effective-dated identity remains unverified.
- Reconciled all 281 current equity candidates against both pinned floorsheet archives:
  - 19-Nov: 280 exact positive-activity matches + one official-zero/no-floorsheet row.
  - 20-Nov: 279 exact positive-activity matches + two official-zero/no-floorsheet rows.
  - 24-Nov: 279 exact positive-activity matches + two official-zero/no-floorsheet rows.
  - Same counts for Samir and SocrateAI; no other per-symbol mismatches.
- Official zero-activity symbols: NLO (all three dates) and BNL (20/24-Nov; positive activity 19-Nov). Status is `OFFICIAL_ZERO_ACTIVITY_NO_FLOORSHEET_ROW`, **not** `NO_TRADE`; full session and floorsheet completeness gates still apply.
- Capture workflows succeeded: bulk daily rows [#45855624574](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45855624574), artifact `15135926661`; 281-symbol history [#45855303233](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45855303233), artifact `15134658233`.
- Integrated three-date reconciliation [#45856360530](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45856360530) passed all steps, artifact `15135807711`. Full backend suite [#45856360382](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45856360382): **879 tests passed**.
- Detailed report: [P4.22 official per-security history reconciliation](P4.22_OFFICIAL_PER_SECURITY_HISTORY_RECONCILIATION_2026-11-26.md).
- **Disposition:** official per-security cross-check completed for 281 current equity candidates and three dates, review-only. Historical IDs, full session/floorsheet completeness, source lineage and rights remain unverified. No canonical promotion, coverage admission, broker scoring, training/backtest promotion or BUY authorization.

### P4.23 — 29-date official per-security history window completed (2026-11-26)

- Added `backend/audit_official_security_history_window.py` and five focused regression tests. The audit validates the official market-summary raw-body hash, official endpoint/origin metadata, history response URL and date parameters, current security-ID mapping, unique symbols/dates, nonnegative activity metrics and bounded subset totals. Missing rows remain UNKNOWN; explicit zero rows remain separate evidence.
- Fixed the history-capture workflow's output/commit path and extended the requested range to **2026-10-05 through 2026-11-26**. The immutable official market-summary history contains **29 dated positive-activity summary rows** in this range; these are not independently certified session-calendar rows.
- Captured **281 / 281** current equity crosswalk candidates, with **281 / 281** current security-list IDs matching the 2026-11-25 snapshot and **281 accepted official history responses**.
- Of 8,149 possible candidate/date cells, **8,142 rows returned**: **8,079 positive-activity**, **63 explicit zero-activity**, and **7 missing**. All seven missing cells are BENH on 2026-10-05, 06, 07, 08, 09, 12 and 13. The lifecycle-aware audit finds **44 secondary dated starts, 0 primary dated starts and 237 undated starts** across the 281 equities. All seven BENH cells precede its secondary-evidence first-trade date of 2026-10-15, so they are classified as `pre_valid_from_missing`; **0 unexplained missing rows** remain. Missing rows were never converted to zero or NO_TRADE.
- Raw responses, SHA-256 manifest and capture report are immutable under `data/evidence/raw/nepse/security-history/2026-10-05_to_2026-11-26/`, commit [13a4dbfa978d0affd82692c1b621e9297b5ab2ec](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/13a4dbfa978d0affd82692c1b621e9297b5ab2ec). Lifecycle-aware audit workflow [#45861518248](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45861518248) succeeded with artifact ID `15138007916`; derived `window-audit.json` update committed separately in [0c22daaed4f5f64c1e0c71b19b0b3f52e300aae6](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/0c22daaed4f5f64c1e0c71b19b0b3f52e300aae6). Backend suite [#45861451148](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45861451148): **892 tests passed**.
- A duplicate queued capture [#45857826871](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45857826871) initially failed on a second write to the immutable data path. Workflow hardening in [7ce4790](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/commit/7ce4790ab9533481e2e700cdcdad21e5f91f05a2) now reuses raw evidence and commits only derived audit changes; idempotent rerun [#45858760669](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45858760669) and lifecycle-aware rerun [#45861518248](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45861518248) both succeeded.
- Detailed report: [P4.23 29-date official security history window](docs/P4.23_29_DATE_OFFICIAL_SECURITY_HISTORY_WINDOW_2026-11-26.md).
- BENH context: ShareSansar reports listing on 2026-10-13 and scheduled trading from 2026-10-14. The pinned official history response (`symbols/BENH/response-01.bin`, SHA-256 `76e420614abd0a095bb6b3954d16b2ef4bb758b592d47b0cd999eda8d93215cb`) records 14-Oct as 0 trades/0 shares/NPR 0 and 15-Oct as 9 trades/90 shares/NPR 26,634. The seven earlier missing cells are pre-first-trade by secondary lifecycle evidence, not unexplained gaps; contract-level floorsheet and the linked official listing PDF remain outstanding.
- **Disposition:** 29-date official per-security capture and lifecycle-aware bounded validation completed, review-only. Historical stable IDs remain unverified; 237 equities have no dated start evidence; official session calendar, full-market completeness, source lineage and rights remain unresolved. No canonical promotion, coverage admission, broker scoring, training/backtest promotion or BUY authorization.


## P4.24 — official bulk traded-symbol scope reconciliation completed (2026-11-26)

- Added `backend/audit_official_bulk_symbol_scope.py` and seven focused tests; integrated raw official bulk-response verification and dated instrument-scope classification into the P4.17 workflow.
- Verified pinned official NEPSE bulk response bodies and capture manifest for 19/20/24-Nov against the official market-summary response. Raw/parsed symbol sets, transaction count, quantity, turnover and traded-scrip count match exactly on all three dates.
- Classified **1,049 / 1,049 symbol-date rows** against the 2026-11-25 security snapshot, 2026-11-26 equity crosswalk and target-candidate registry:
  - 19-Nov: 347 = 280 ordinary-equity candidates + 44 mutual funds + 20 debentures + 2 promoter shares + 1 bond.
  - 20-Nov: 352 = 279 ordinary-equity candidates + 45 mutual funds + 22 debentures + 6 promoter shares.
  - 24-Nov: 350 = 279 ordinary-equity candidates + 43 mutual funds + 23 debentures + 4 promoter shares + 1 bond.
  - Aggregate: 838 equity, 132 mutual fund, 65 debenture, 12 promoter-share and 2 bond symbol-date rows; **zero UNKNOWN after normalized name checks**.
- The bulk endpoint has trailing whitespace in security names for eight symbols (CKHL, GMLI, MLBSL, NWCL, PBLD84, SGHC, TVCL, VLUCL), producing 22 exact-string differences across the three dates. All 1,049 names match the dated snapshot after trimming leading/trailing whitespace. Raw names and exact-match flags remain preserved; semantic name mismatches remain UNKNOWN.
- Successful integrated workflow [#45861384270](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45861384270), artifact ID `15137892681`; the compact summary also removes the prior GitHub step-summary size warning. Backend suite [#45861451148](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/45861451148): **892 tests passed**.
- Detailed report: [P4.24 official bulk symbol-scope reconciliation](docs/P4.24_OFFICIAL_BULK_SYMBOL_SCOPE_RECONCILIATION_2026-11-26.md).
- **Disposition:** current-snapshot instrument scope classification is review-only. Effective-dated historical identity, corporate actions, full session completeness, source independence and rights remain unverified. No canonical promotion, coverage admission, broker scoring, training/backtest promotion or BUY authorization.

### P4.25 next

Build and validate the effective-dated security identity and corporate-action registry using the existing 36-record historical identity evidence set, six typed lifecycle events and 281-row lifecycle coverage input. Preserve the current coverage: 44 secondary dated-start records, 237 undated, zero primary dated-start evidence; historical stable security IDs remain unresolved for the predecessor set. For BENH, preserve the ShareSansar listing notice, official per-security 14-Oct zero / 15-Oct first-positive rows and secondary first-trade archive match, while obtaining and pinning the underlying NEPSE listing PDF and contract-level floorsheet. Validate symbol/ID changes, mergers, delistings, bonus/rights, splits and instrument-class transitions before historical joins or scanner admission.
