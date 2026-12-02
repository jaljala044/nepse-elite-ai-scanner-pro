# NEPSE Elite AI — Daily Operations Report

**Run:** 2026-12-02 14:54:25 Asia/Dubai (10:54:25 UTC)  
**Repository main:** \`69de6d3c9087931027f605f0609524dd12300c19\`  
**Integration candidate:** \`agent9/final-application-integration\` at \`bda0c10d4049e732f5727036d5b9024f5520356d\`  
**Official market-summary cutoff:** 2026-12-01 11:58:49.362957 UTC. No 2-Dec official raw capture was present in main at this run.

## 1. Engineering delivered

Two bounded integration defects were fixed in separate draft follow-up PRs, both based on Agent 9's integration branch (#546). Neither was merged.

### PR #550 — portfolio UI DOM contract

[PR #550](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/550)

- Restored the existing owner-scoped portfolio create/edit, transaction, preference, alert and notification controls from the reviewed portfolio implementation.
- Added the initially hidden \`portfolio-entry\` wrapper expected by \`portfolio.js\`; portfolio creation remains available before a portfolio exists.
- Extended \`frontend/dashboard-contract.test.cjs\` to check the script's required DOM IDs.
- Structural check: 37 referenced portfolio IDs, zero missing; zero duplicate HTML IDs; one initially hidden \`portfolio-entry\`.

Hosted CI: 3/3 workflows passed.
- Backend suite: **2,229 tests passed** — [run 46866789347](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/46866789347).
- Frontend build/smoke: passed — [run 46866788527](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/46866788527).
- Staging acceptance: passed — [run 46866788533](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/46866788533).

This is CI staging acceptance, not proof of a live cloud deployment.

### PR #551 — scheduled daily price-volume capture workflow

[PR #551](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/551)

The workflow in #546 referenced a non-existent \`backend/capture_nepse_price_volume_history.py\`, passed unsupported \`--start/--end\` flags, and expected a \`day_reports\` schema not emitted by the existing producer.

Corrected it to:
- Call \`backend/capture_nepse_daily_security_prices.py\` with its supported \`--dates ... --output-dir ...\` arguments.
- Read the producer's actual \`date_reports / capture_event / analysis\` schema.
- Archive only HTTP-200, origin-verified, date-matched responses with returned rows as review-only raw evidence.
- Preserve capture reports and hashes; use unique run-ID/attempt paths and refuse overwrites.
- Add two workflow-contract regression tests in \`backend/tests/test_nepse_daily_security_prices.py\`.

Hosted CI: 5/5 workflows passed.
- Backend suite: **2,231 tests passed** — [run 46867836314](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/46867836314).
- Backend contract suite: **2,231 tests passed** — [run 46867836240](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/46867836240).
- Docker persistence acceptance, integrated evidence audit and staging acceptance: all passed — runs [46867836509](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/46867836509), [46867836236](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/46867836236), [46867836417](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/46867836417).

No ingestion was executed by this PR and no data was imported.

### Integration and PR dependency findings

- [PR #546](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/546) remains a draft integration candidate on main commit \`69de6d3\`; all 7/7 workflows passed, including frontend smoke, backend, contract, portfolio, Docker, evidence audit and staging acceptance.
- [PR #549](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/549) overlaps #546. Seven implementation/test files are byte-identical by blob SHA across the two heads: \`backtest_qa_bias.py\`, \`backtest_robustness.py\`, \`horizon_performance.py\`, \`portfolio_simulation.py\`, \`signal_evaluation.py\`, \`backtest_synthetic.py\` and \`test_backtest_qa_b06_b10.py\`. The progress-register document differs. An overlap note was posted on #549; do not independently merge duplicate code.
- [PR #520](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/520) and [PR #521](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/521) are confirmed merged on 30 November.
- P0 historical integrity #511 remains open/draft; #516 remains stacked on its research branch. #517 is still open on an older main base. #474/#475 remain open drafts; the file-completion register was not re-counted or changed.
- [PR #533](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/533) is open/draft but its base is still \`e2e28960\`, older than current main \`69de6d3\`; rebase and rerun CI before review.

No PR was merged and no protected settings were changed. No local test execution is claimed; all pass claims above are from hosted GitHub Actions.

## 2. Universe and official data integrity

### Current approved scanner universe

The current checked-in gate is **equity-only**, not the older 281-equity-plus-47-mutual-fund scope:
- \`data/reference/nepse_active_equity_manifest_2026-11-26.csv\`: 281 rows, 281 unique symbols and 281 unique security IDs; every row is \`Equity / Active\`, observed 26-Nov-2026, sourced from the same NepseAlpha snapshot.
- \`docs/EQUITY_ONLY_UNIVERSE_GATE_2026-11-26.md\` explicitly excludes mutual funds, promoter shares, debentures, suspended and delisted instruments from this scanner.
- Membership remains a secondary-provider candidate snapshot, not exchange-authoritative; promotion is disabled. No 47-mutual-fund count was revalidated, and mutual funds were not scanned.

### Official NEPSE market-summary history

Main commit \`69de6d3\` archived the 1-Dec official response:
- Source: \`https://nepalstock.com.np/api/nots/market-summary-history\`
- Retrieval: \`2026-12-01T11:58:49.362957Z\`
- HTTP 200; 31,150 bytes.
- SHA-256: \`55dcfe038453baa53e84caf10afe7bcbcdb793321ea782a19702774b27db375b\`
- 229 records / 229 unique dates; zero duplicate dates; zero invalid-date rows; 229/229 activity-validated.
- Candidate calendar comparison: 222/616 matched; 394 candidate dates remain unmatched. Seven recent primary-summary dates fall outside the old candidate list. No calendar promotion was allowed.

Evidence:
- [Capture report](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/blob/69de6d3c9087931027f605f0609524dd12300c19/data/evidence/raw/nepse/market-summary-history/2026-12-01/capture-report.json)
- [Parsed response](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/blob/69de6d3c9087931027f605f0609524dd12300c19/data/evidence/raw/nepse/market-summary-history/2026-12-01/parsed-response.json)

Official aggregate comparison, 1-Dec vs 30-Nov:

| Metric | 30-Nov | 1-Dec | Change |
|---|---:|---:|---:|
| Turnover | NPR 3,997,080,405.93 | NPR 5,118,594,037.01 | +28.06% |
| Shares | 10,116,988 | 12,381,955 | +22.39% |
| Transactions | 42,776 | 44,840 | +4.83% |
| Traded scrips | 358 | 350 | -2.23% |

These are exchange market-summary aggregates, not per-security OHLCV.

### Per-security history remains review-only

Latest official capture remains 19–24 November, retrieved 26-Nov:
- 281 symbols / 281 current security-ID matches.
- 1,124 observations across four dates (19, 20, 23, 24 Nov).
- Endpoint returns high/low/close plus trades, quantity and value; it does not return open.
- Historical security identity verified: 0; completeness verified: false; coverage admission and canonical promotion: false.

[Capture report](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/blob/69de6d3c9087931027f605f0609524dd12300c19/data/evidence/raw/nepse/security-history/2026-11-19_to_2026-11-24/capture-report.json)

## 3. Market, sectors and risk

### Latest complete session: 1 December

Third-party EOD sources agree on NEPSE close **2,628.51**, up **11.87 (+0.45%)**. Arthotix reports breadth 198 advancing / 124 declining / 28 unchanged, and the index remains down 0.40% over five sessions. Official NEPSE summary confirms turnover, shares, transactions and traded-scrip counts above.

[Arthotix 1-Dec market report](https://www.arthotix.com/news/market-summary-2026-12-01) · [ShareRocketPro 1-Dec EOD](https://www.sharerocketpro.com/)

One-day sector sub-index changes (third-party):
- Leading: Commercial Banks +1.07%; Hydropower +0.63%; Manufacturing & Processing +0.54%.
- Improving: Mutual Funds +0.38%; Finance +0.34%; Life Insurance +0.31%.
- Weakest: Trading -0.44%; Non-Life Insurance -0.30%; Hotels & Tourism -0.17%.

These are one-day sector readings only; no 1W/1M/3M/6M relative-strength ranking was established. NepseIQ's average-constituent sector moves differ from the sub-index series; definitions were not blended.

**Regime/health:** no formal Wyckoff regime or 0–100 health score assigned. Evidence supports a positive one-day rebound with positive breadth, but the five-session index return is still -0.40% and the 2-Dec close is not verified. Posture: selective exposure / capital preservation, not aggressive trading.

### 2 December data quality

Two third-party 2-Dec pages show different index snapshots: Nepsense **2,635.07 (+6.56, +0.24%)**, labelled market open, and Mr Market **2,631.65**, with opening price 2,628.51, high 2,640.23 and low 2,626.00. Exact observation timestamps and close labels are unavailable. Mr Market's word "Open" labels the opening-price field, not exchange status. The normal continuous session is 11:00–15:00 NPT; at this run's inspection time it had ended. Neither vendor snapshot is promoted as an official close.

The MacroLens floorsheet page initially returned an indexed partial summary (16,295 trades, 4,735,269 shares, NPR 170.80 crore, 335 stocks, no broker fields). Opening the same page later in this run showed a larger summary (48,001 trades, 14,367,510 shares, NPR 521.46 crore, 366 stocks and broker aggregates). The full 48,001 rows were not downloaded or reconciled. The latest official market-summary capture in main remains 1-Dec. See the run addendum for the retained vendor observations and reconciliation gap.

No 2-Dec official market-summary capture was present in main at inspection. No live ingestion was attempted.

## 4. Broker footprint

**No broker signal or net-buy/net-sell score issued.**

For 1-Dec, NepView's third-party floorsheet summary reports 44,412 trades, NPR 508.14 crore, 12,284,330 shares, 350 symbols and 91 brokers. The official NEPSE aggregate reports 44,840 transactions, NPR 511.8594 crore and 12,381,955 shares. The floorsheet summary is short by 428 trades, NPR 37.19 million and 97,625 shares. NepseTrading's third-party summary matches the official aggregate, but that does not resolve the row-level discrepancy.

NepView lists broker 58 at NPR 152.42 crore gross turnover, followed by broker 33 at NPR 36.82 crore and broker 77 at NPR 31.69 crore. Its gross broker turnover counts both sides of contracts; this is not net buying/selling or beneficial ownership. With the aggregate mismatch, these figures remain PARTIAL and are not admitted to scanner scoring. The initial 2-Dec indexed partial floorsheet snapshot had no broker IDs; a later page state exposed broker-side net aggregates, but those remain PARTIAL and are not admitted to scanner scoring (see addendum).

## 5. Corporate actions

- **MDB — VERIFIED:** official NEPSE-hosted AGM notice states 5% bonus, 6% cash dividend and book closure from 2-Dec (Mangsir 16). Merolagani reports the 1-Dec reference adjustment to NPR 545.71 from NPR 573 after the 5% bonus; adjustment is a third-party observation.
  - [ShareSansar notice and NEPSE PDF link](https://www.sharesansar.com/index.php/eventdetail/21st-agm-and-book-closing-dates-mdb-2026-11-25)
  - [Merolagani adjustment record](https://eng.merolagani.com/AnnouncementDetail.aspx?id=68685&ntf=true)
- **UMRH — VERIFIED:** official NEPSE-hosted 17th AGM notice states 5% bonus, 0.2632% cash dividend and book closure on 2-Dec (Mangsir 16).
  - [ShareSansar notice and NEPSE PDF link](https://www.sharesansar.com/index.php/eventdetail/17th-agm-notice-umrh-2026-11-18)
  - [Merolagani 1-Dec adjustment record](https://aichart.merolagani.com/AnnouncementDetail.aspx?id=68684)
- **USHL — PARTIAL / PROPOSED:** official AGM notice includes a proposed 1:1 rights issue; ShareSansar reports book closure on 2-Dec and AGM on 17-Dec. The rights proposal is not an issued/approved rights entitlement until the AGM and subsequent approvals.
  - [ShareSansar AGM page](https://www.sharesansar.com/index.php/eventdetail/10th-agm-ushl-2026-11-25)
  - [NEPSE-hosted AGM PDF](https://www.nepalstock.com/api/nots/security/fetchFiles?fileLocation=ushl_user/2026-11-24/USHL-AGM%20Date%20Informed%20to%20Nepse_1795519298929.pdf)

No project historical prices or scanner levels were adjusted.

## 6. Scanner, backtesting and release gates

- Scanner: **NOT RUN**. The current 281-row universe is a secondary candidate snapshot; per-security history is only four HLCV dates through 24-Nov, without open prices or historical identity/completeness approval.
- T+2, swing, positional and investment actions: **NOT ASSESSED**. No BUY/SELL, entry, stop, target, liquidity zone or prediction record created.
- Broker component: unavailable for scoring.
- Backtesting: **NOT RUN**; no adequate point-in-time OHLCV and complete corporate-action/session history.
- Production deployment/live API integration: not verified. Staging acceptance CI is not a live deployment.
- Security/dependency alerts and production configuration: not audited this run.
- Weekly bundle: not due (Wednesday, Asia/Dubai).

## 7. Next engineering priority

1. Complete independent review of the P0 historical integrity chain #511/#516 and reconcile its base with current main.
2. Review and integrate #550/#551 into #546 in dependency order; then review the Phase 1 integration branch as a whole.
3. Rebase stale #533/#517 and the remaining P01 evidence drafts; rerun exact-head CI.
4. Keep official per-security history review-only until complete OHLCV, effective-dated identity, session coverage and corporate-action gates are satisfied.

**Run disposition:** two concrete follow-up PRs created; 8 hosted workflows across #550/#551 passed; 2,229 and 2,231 backend test runs passed at their respective heads; official 1-Dec market aggregates verified; 2-Dec intraday/vendor conflicts quarantined; no data import, canonical promotion, backtest, scanner signal, merge, production deployment or trade occurred.


---

## Run addendum — refreshed 2-Dec market and floorsheet observations

**Additional inspection:** 2026-12-02, approximately 15:21 Asia/Dubai (17:06 NPT). This addendum preserves the earlier observations above rather than overwriting them.

### 2-Dec market snapshots — still third-party, not exchange-certified

- Mr Market's 2-Dec dashboard now shows NEPSE **2,631.65**, session open **2,628.51**, high **2,640.23**, low **2,626.00**, turnover **NPR 4.96bn**, shares rounded to **1 crore**, and transactions rounded to **45 thousand**. The page gives the date but no exact observation timestamp or explicit close label: [Mr Market dashboard](https://mrmarketnepse.avocado.com.np/market/market-overview).
- Nepsense separately showed **2,635.07 (+6.56, +0.24%)** and labelled the session open: [Nepsense market page](https://nepsense.com/nepse). This is a different snapshot; exact timestamp is unavailable.
- The normal continuous session is 11:00–15:00 NPT. At this additional inspection (17:06 NPT), those intraday/open-labelled values must not be treated as live quotes. No 2-Dec official market-summary raw response was present in main at inspection. Therefore **2-Dec official close remains UNVERIFIED** and neither vendor value is promoted as the final close.

### 2-Dec floorsheet page changed from a partial indexed snapshot to a larger page snapshot

The earlier search-index observation recorded **16,295 trades, NPR 170.80 crore, 4,735,269 shares and 335 stocks**, with broker fields blank. Opening the same provider page later in this run showed a different, larger summary:

- **48,001 trades**
- **NPR 521.46 crore** turnover
- **14,367,510 shares**
- **366 stocks**
- **NPR 3.68 crore** biggest trade

Source: [MacroLens NP 2-Dec floorsheet](https://np.nptrade24.com/nepse-floorsheet), which states 1–100 of 48,001 trades and exposes 481 pages.

Retain both observations as separate retrieval/index states. The opened page is the later visible state, but the complete 48,001-row export was not downloaded, hashed or reconciled against the official exchange response. Do not call this a verified complete archive.

A second third-party dashboard reports 2-Dec turnover of NPR 4.96bn. The MacroLens floorsheet summary is NPR 5.2146bn, a **NPR 254.6m (5.13%) difference**. The rounded share/transaction figures on the dashboard also do not provide an exact row-level reconciliation. Keep both vendor observations; do not silently choose one.

### Indicative third-party broker aggregates — not admitted to scoring

The current MacroLens page lists the following broker-side net figures for 2-Dec:

| Broker | Reported net |
|---|---:|
| #4 Opal Securities | +NPR 8.17 crore |
| #77 Nabil Stock Dealer | +NPR 5.19 crore |
| #17 ABC Securities | +NPR 3.53 crore |
| #44 Dynamic Money Managers | +NPR 1.34 crore |
| #48 Trishakti Securities | +NPR 67.86 lakh |
| #58 Naasa Securities | -NPR 2.75 crore |
| #42 Sani Securities | -NPR 2.23 crore |
| #34 Vision Securities | -NPR 1.16 crore |
| #49 Online Securities | -NPR 26.77 lakh |

These are provider-reported broker-side trade aggregates, not beneficial ownership. Because the market-summary totals conflict, the full trade rows have not been independently downloaded and reconciled, and the source's prior indexed state was partial, these figures remain **PARTIAL / LOW CONFIDENCE** and are not admitted to scanner scoring. No manipulation or ownership inference is made.

### Sector data limitations

Mr Market provides 2-Dec sector index levels but no exact observation timestamp or verified close label. Nepsense reports a 2-Dec sector-percentage snapshot (Commercial Banks +0.69%, Others +0.43%, Finance +0.39%; Non-Life Insurance -0.52%, Mutual Fund -0.33%, Microfinance -0.17%), but its page labels the market open and gives no exact timestamp. These are untimestamped third-party observations, not verified EOD sector returns. No multi-horizon sector ranking or formal market-regime classification is justified. No numerical market-health score is issued.

### Corporate-action cross-check

ShareSansar's 2-Dec report confirms NEPSE's reference-price adjustments following the 5% bonus proposals:

- **UMRH:** NPR **487.43**, adjusted from NPR 511.80.
- **MDB:** NPR **545.71**, adjusted from NPR 573.00.

[ShareSansar price-adjustment report](https://www.sharesansar.com/index.php/newsdetail/united-mardi-hydro-and-miteri-development-bank-share-prices-adjusted-following-their-bonus-shares-2026-12-02). NEPSE's homepage also lists UMRH and MDB price-adjustment notices dated 1-Dec: [NEPSE](https://nepalstock.com.np/).

No historical project prices were changed. These observations still need the raw official notice payload and event metadata archived in the repository before canonical corporate-action admission.


### Additional engineering result — PR #553

[PR #553 — explicit UNKNOWN staging data freshness](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/553)

A review of the earlier monitoring failure found that a readiness response without any session date could be reported as `data_freshness=OK`. The healthcheck now uses `scripts/staging_data_freshness.py` to distinguish `FRESH`, `STALE`, `FUTURE`, `UNKNOWN` and `INVALID`; absent evidence prints `data_freshness=UNKNOWN` and increments `checks_unknown`, rather than passing as fresh. UNKNOWN remains non-fatal to service liveness, but the script explicitly requires `data_freshness=OK` and `checks_unknown=0` for data-release readiness.

Files added/changed:
- `scripts/staging_data_freshness.py`
- `scripts/staging_healthcheck.sh`
- `backend/tests/test_staging_data_freshness.py`

Hosted validation on exact head `373f21d4d90bc6aa51cd5481da155bbd0c630957`:
- Backend unit suite: **2,238 passed** in 9.778s, including eight deterministic classifier cases and one shell-level UNKNOWN regression test — [run 46871749648](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/46871749648).
- Backend contract tests: passed — [run 46871749568](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/46871749568).
- Docker persistence acceptance: passed — [run 46871749631](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/46871749631).
- Integrated evidence audit: passed — [run 46871749813](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/46871749813).
- Staging deployment acceptance: **8/8 jobs passed**, including browser, load, live Caddy security, backup/restore and monitoring acceptance — [run 46871749630](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/46871749630).

PR #553 remains a draft based on integration branch #546; it is not merged. These are hosted CI results, not proof of a live cloud deployment. No production endpoint, data, database or release configuration was changed.
