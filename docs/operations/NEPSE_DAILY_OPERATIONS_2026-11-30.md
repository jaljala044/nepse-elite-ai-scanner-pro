# NEPSE Daily Operations — 2026-11-30

**Run time:** 2026-11-30 15:22 Asia/Dubai  
**Repository:** `jaljala044/nepse-elite-ai-scanner-pro`  
**Verified main head:** `dbcd7d45619691383951ab2db2e00031d88be41b`  
**Official market-data cutoff:** 2026-11-30 10:59:30.338992Z (NEPSE capture)  
**Disposition:** Research-only. No trades, canonical OHLCV admission, training approval, backtest promotion or production signals.

## 1. Repository and engineering work

- Main is at `dbcd7d45619691383951ab2db2e00031d88be41b` (2026-11-30 10:59:30Z), which adds the preserved official NEPSE market-summary-history capture for 2026-11-30.
- PR [#511](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/511) is open/draft and mergeable. Exact head `3813e02589900b27368539bc29d2d9f982bf267b` has four successful GitHub checks: backend-unit-tests, unit-tests, restart-persistence and build-and-validate. Its description reports 174 focused local tests; that local count was not independently reproduced in this run.
- A concrete follow-up was implemented in [PR #516](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/516), stacked on #511. It fixes scoped-audit accounting so rows with an unparseable date remain gate-failing exceptions but do not inflate a requested `--start-date` denominator. The row is explicitly tagged `UNSCOPED_INVALID_DATE`; the new regression also preserves all-row counting when no cutoff is supplied.
- The first #516 CI attempt exposed a malformed newline escape in the new test fixture. That fixture was corrected. The current head `14a031ada48e0dfa473f5b9bdb190923114d9b95` passed all six GitHub checks; both full Python test jobs reported 1,847 tests and OK. Two regressions now cover scoped and unscoped malformed-date accounting. No local test run is claimed.
- PR [#475](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/475) remains draft for independent review; its exact head `639fd4e2797b3c99928f67736665a9cf7889c0e5` passed unit-tests, full-source-gap-inventory and overlap-tests. It hardens evidence-byte binding and report-output safety; it does not adjudicate or promote any calendar gap.
- PR [#488](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/488) remains open; its exact head `92e01a5f0ae6b5d4de4de70c1dd7d3dce28e9bd5` passed backend-unit-tests, unit-tests and restart-persistence. Its four historical dates remain unresolved pending independent review; no canonical admission or training/backtest promotion.
- PR [#510](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/510) remains open and fail-closed: unbound historical evidence subsets cannot authorize training. Its exact head `76613dc949e2e8c8a3df22da02744ecde6c3f08f` passed all five reported GitHub checks (backend unit, unit, restart persistence, tests/inventory and the second backend-unit run). The full authenticated scope inventory and source-rights gates remain outstanding; no training authorization is granted. No merge or protected-setting change was made.
- PR [#474](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/474) has an evidence-gated project-file register. I compared it with the current main Git tree (2,058 blobs), found 12 main paths missing from the older 2,049-row register, and added all 12 with default `UNASSESSED` / `NOT_REVIEWED` status. The expected PR merge tree is 2,061 files (current main plus the three register/generator/test files); the updated register has 2,061 unique rows and zero duplicates. No completion status was promoted. Exact updated head `8fb1eaa98cf4624b678ca755de074e4a399a2f94` passed unit-tests run 46410253381: 1,844 backend tests and 9 register tests, both OK.
- This daily report is itself a new tracked file in PR #517 and is not in #474's 2,061-row snapshot. If #517 merges before or after #474, regenerate the register after the merge so this file is added as `UNASSESSED`; do not manually mark it complete.

## 2. Official NEPSE data integrity

Source: [NEPSE market-summary-history endpoint](https://nepalstock.com.np/api/nots/market-summary-history).

Repository capture:
`data/evidence/raw/nepse/market-summary-history/2026-11-30/`

- HTTP 200 from the NEPSE host; 31,150 response bytes.
- Raw response SHA-256: `383fd227ad95a87659d2b67b19a9d515391e1ea65ad67ca8dc74399acf16020a`.
- 229 unique dated records, 2025-11-30 through 2026-11-30; zero duplicate dates, zero invalid date rows and 229/229 records with validated positive activity fields.
- The capture report matches **223 of 616** historical candidate dates to this rolling primary summary. The other 393 are not covered by this response; they are **unknown**, not closed or non-trading. Six primary-summary dates fall outside the candidate-date set: 2026-11-23, 24, 25, 26, 27 and 30.
- Earlier PR #233 documented 225/616 against a different rolling response (2025-11-26 through 2026-11-26). The new rolling window begins 2025-11-30, so its overlap is 223/616. Do not carry the older 225 count forward.
- The capture report explicitly keeps `calendar_claims_promoted=false` and `canonical_calendar_promotion_allowed=false`. No calendar or OHLCV row is promoted.
- Separate official per-security history capture `data/evidence/raw/nepse/security-history/2026-11-19_to_2026-11-24/capture-report.json` was retrieved 2026-11-26 16:06:45Z. It contains 281 crosswalk symbols and 1,124 observations (exactly four dates per symbol: 19, 20, 23 and 24 November). All 281 crosswalk IDs match the captured current security-list IDs, but every record is `ROWS_RETURNED_REVIEW_ONLY` and `historical_security_identity_verified=false`. The API rows contain high/low/close but no open, so they are not full OHLCV candles. The latest captured per-security date is 2026-11-24, not 2026-11-30. The existing `.github/workflows/capture-nepse-daily-security-prices.yml` has `workflow_dispatch` but no date inputs; its command hard-codes 2026-11-19, 20 and 24 and its commit step pushes directly to `main`. This run did not trigger it: it cannot request 2026-11-30 and would make a direct main-branch write. No current per-security snapshot is claimed.

### Official market-wide controls

| Metric | 2026-11-30 | Previous session 2026-11-27 | Change |
|---|---:|---:|---:|
| Turnover | NPR 3,997,080,405.93 | NPR 4,824,732,213.82 | -17.15% |
| Traded shares | 10,116,988 | 13,198,757 | -23.35% |
| Transactions | 42,776 | 42,821 | -0.11% |
| Traded scrips | 358 | 353 | +5 |

These are exchange-host market-summary aggregates, not a per-security OHLCV feed or a broker-level floorsheet.

## 3. Market health and sector participation

Secondary EOD snapshot: [NepseIQ — 30 Nov 2026](https://nepseiq.com/nepse-today/2026-11-30).

- NEPSE closed at **2,616.64**, down **11.53 points (-0.44%)**.
- Ordinary-share breadth: **57 advancers, 211 decliners, 12 unchanged** across 280 ordinary shares. This is a broad negative session.
- NepseIQ's rounded turnover is Rs 4.00 arba, consistent with the official NEPSE aggregate above. Its 280 ordinary-share count is a different scope from the official summary's 358 traded scrips.
- NepseIQ's sector page reported the NEPSE index down 1.3% over one month and 1.8% over one year as of 2026-11-27. One-week, three-month and six-month sector comparisons were not verified in this run.

### 30 November daily sector snapshot

The following are NepseIQ-reported average constituent moves and turnover, not a verified official sector-index return series.

| Sector | Average move | Turnover |
|---|---:|---:|
| Hotels & Tourism | -0.08% | NPR 23.25 crore |
| Commercial Banks | -0.18% | NPR 75.48 crore |
| Investment | -0.47% | NPR 13.20 crore |
| Finance | -0.48% | NPR 27.45 crore |
| Development Banks | -0.64% | NPR 22.53 crore |
| Life Insurance | -0.73% | NPR 10.94 crore |
| Non-Life Insurance | -0.73% | NPR 6.26 crore |
| Microfinance | -0.87% | NPR 13.92 crore |
| Hydro Power | -0.89% | NPR 150.00 crore |
| Others | -1.25% | NPR 11.11 crore |
| Manufacturing & Processing | -1.91% | NPR 39.77 crore |

**Interpretation:** risk-off / bearish breadth on the day; Hotels & Tourism and Commercial Banks were the least weak on the reported average-move measure, while Manufacturing & Processing was weakest. A formal Wyckoff regime (distribution, markdown, correction, etc.) and a 0–100 market-health score are **UNVERIFIED** because the complete point-in-time index, breadth and sector history needed for that classification was not available in this run. Conditions do not support aggressive trading.

### Active names — monitor only, not scanner signals

NepseIQ reported CFCL as the highest-turnover ordinary share: close NPR 550.00, -0.18%, turnover NPR 18.93 crore. Other high-turnover names included LBBL (NPR 553.00, +1.99%, NPR 12.63 crore), CITY (NPR 319.00, +4.25%, NPR 11.85 crore), GHL (NPR 313.50, -1.29%, NPR 10.30 crore) and LSL (NPR 275.00, +0.61%, NPR 10.21 crore). These single-session observations are not enough to generate T+2, swing, positional or investment entries.

## 4. Universe and scanner disposition

- `nepse_target_universe_candidates_2026-11-26.csv` contains **325 rows: 278 Equity + 47 Mutual Fund**. `nepse_active_equity_manifest_2026-11-26.csv` contains **281 unique symbol/ID rows** marked Active: the 278 base equities plus three candidate additions. The additions file records corroborating evidence for those three, but explicitly says the complete 281-member universe is not yet verified. A separate 284-entry provider count remains unverified because its raw export is unavailable. Do not call 281 an exchange-certified active universe.
- The 281-row lifecycle input has **237 `unverified`** first-trade dates, **30 `verified_secondary_first_trade_archive_match`** and **14 `verified_secondary_notice`**. Only 44/281 have some reviewed secondary start-date evidence; this does not establish full 120-session historical eligibility.
- The 281-row current security-ID crosswalk has 281 unique IDs and matches the captured current NEPSE security-list IDs, but the 2026-11-19–24 per-security capture still marks historical security identity unverified for all 281.
- Suspended/delisted lifecycle boundaries and security-level historical eligibility remain separate controls.
- A market-wide technical scan was **NOT RUN**: the official market-summary endpoint supplies aggregates, not the complete 281-security EOD OHLCV set; current point-in-time per-symbol bars, verified corporate-action states, sector evidence and current broker/floorsheet inputs were not available together. No BUY, SELL, entry, stop, target or liquidity zone is issued. No forced Top 20 list.

## 5. Broker footprint

**NOT RUN for 2026-11-30.** No current-day timestamped contract-level floorsheet was available in the inspected project state. The #511 research package reconciles the 2026-11-18 floorsheet control totals: 33 contracts were recovered in a second archive, bringing it to 41,627 transactions, 10,162,605 shares, NPR 4,154,925,107.54 turnover and 347 scrips, matching the preserved official aggregate. This is historical aggregate reconciliation, not current broker net buying/selling and not evidence of beneficial ownership.

## 6. Corporate actions

**PARTIAL — one key event has primary exchange-hosted notice evidence; other recent events remain secondary until their original circulars are pinned.**

- **LSL — VERIFIED notice fields:** the NEPSE-hosted company PDF dated 2026-11-18 records the 26th AGM, 5% bonus, 0.26% cash dividend and book-close date 2026-11-30. The original PDF is linked from the [ShareSansar event record](https://www.sharesansar.com/index.php/eventdetail/agm-and-book-closure-lsl-2026-11-19) to the [NEPSE-hosted notice](https://www.nepalstock.com/api/nots/security/fetchFiles?fileLocation=lbl_user/2026-11-18/26th%20AGM%20Information_1794999764209.pdf). Hamroshare separately reports the reference-price adjustment from NPR 287.00 to NPR 273.33 on 2026-11-27 after the 5% bonus; that adjustment-price observation remains third-party until independently matched to an official price-adjustment record. Treat the event as adjustment-state awareness, not permission to rewrite archived candles.
- Recent notice aggregations also report DDBL's 5% cash + 10% bonus and MLBBL's 0.5% cash + 9.5% bonus declarations on 2026-11-27, plus upcoming book closures in early December. Confirm each original notice and effective date before applying it to scanner data.
- NICA's 50% rights and GILB's 6% bonus adjustments are reported for 2026-11-26. Keep adjusted and unadjusted price bases distinct.
- The 2026-11-30 Hamroshare disclosure feed also lists an NICA independent-director resignation; its 2026-11-29 feed lists MEPDL's ordinary-share lock-in expiry. These are governance/supply watch items, not price adjustments; the original notice files were not pinned in this run.
- No merger, suspension, delisting or security-ID change was verified from the limited notices reviewed; this was not a complete official notice sweep.

Sources: [NEPSE-hosted LSL notice](https://www.nepalstock.com/api/nots/security/fetchFiles?fileLocation=lbl_user/2026-11-18/26th%20AGM%20Information_1794999764209.pdf), [NepseIQ book-closure list](https://nepseiq.com/book-closure), [Hamroshare disclosures](https://hamroshare.com.np/disclosure), [ShareSansar book-closure news](https://www.sharesansar.com/category/book-closure).

## 7. Release, integration and weekly checks

- No merge, deployment, production API test or live-feed ingestion was performed.
- Backend/frontend end-to-end integration and security/dependency-alert inventory were **NOT RUN** in this environment. Main README continues to describe live feeds, paid broker integrations, deployment and scheduled automation as not yet connected or verified.
- The weekly bundle is **not due** on Monday 2026-11-30; it runs Friday. No backtest was run because approved point-in-time session/lifecycle coverage, source-rights clearance and realistic execution-cost calibration are not established.

## 8. Next highest-priority actions

1. Implement a date-parameterized, branch-safe official per-security capture workflow (the current workflow hard-codes 19/20/24 November and pushes directly to main); then capture 2026-11-30 into an immutable review branch and validate its symbol/date coverage.
2. Obtain independent review for #511 and #516 plus the outstanding Issue #20 historical-session evidence; keep unresolved dates and source conflicts quarantined. The #516 exact-head CI is already green.
3. Complete the 2015-onward per-security lifecycle/120-session eligibility manifest and source-rights binding before any historical backtest or training-readiness promotion.
4. Resolve Issue #4's remaining HRL 2026-11-19 field conflict and retain all 1,331 invalid OHLC rows in quarantine until independent evidence supports a disposition.

**No canonical data promotion, raw OHLCV edits, forward-fills, training, approved backtests, production signals or external financial actions were performed.**
