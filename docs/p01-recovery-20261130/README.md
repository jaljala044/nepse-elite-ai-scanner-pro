# P0/P1 evidence recovery and safeguards

Baseline main commit: `ddefe73b0805494ae9e2721cf129b9b66dbb1244`. Existing evidence reviews #485 and #486 and scope PR #487 remain separate. No canonical, trading, or training promotion is authorized by this change.

- The historical identity audit rechecks the pinned BENH response and current equity crosswalk. Of 281 equities, 44 have secondary lifecycle start evidence and 237 have no dated start. There are zero authenticated historical stable-ID/effective-date joins and zero supplied primary corporate-action records.
- The existing floorsheet audit processed 2,471 files and found dated positive contract evidence in 2,437 (98.62%). Full-session control totals, provenance and rights still require qualifying evidence. Positive rows are not a completeness guarantee.
- The SEBON broker annexes provide 150 primary roster observations for 50 codes across three fiscal years. They do not establish a daily effective-dated contract join. The 2015 sample covers 49 of 49 observed codes against the roster, while each 2026 sample has 42 codes outside the older roster.
- The independent reviewer evaluator binds a review to exactly one repository, commit and SHA-256 of the request bytes. It excludes contributors and unauthorized reviewers, applies an explicit cutoff, and honors dismissals and change requests. Its CLI requires a trusted policy JSON with repository and authorized_reviewers, a request JSON with repository, commit, submitted_at and contributors, and an authenticated external review export. None of these files can be supplied by the requesting party as evidence of its own review. The CLI reports review status and never writes admission state.
- The recorded Tier A decision still lacks the exact immutable request and independently authenticated reviewer authority. Actual gate status remains pending.
- Historical replay validates OHLCV through each decision date. Undatable rows fail closed. Later eligible-dated malformed or duplicate bars cannot affect earlier decisions.
- Training readiness rejects boolean coverage and counters. The read-only report still passes 0 of 12 evidence gates. No production-grade holdout, cost-model result or training run is claimed.

| Stream | Measured result | Remaining acceptance condition |
| --- | --- | --- |
| A | 12 of the original 16 have dated open-session evidence, including 9 new candidates. Retained coverage is 2,716 of 2,720. | Four dates remain pending, including the proposed Saturday correction. All new candidates need independent admission. |
| B | Prior floorsheet positivity 2,437 of 2,471 audited files. Current equity snapshot crosswalk 281 of 281; historical primary lifecycle starts 0 of 281; primary corporate-action records supplied 0. | Complete exchange control totals, source lineage, rights and dated corporate-action evidence. No single combined completion percentage. |
| C | 50 of 50 roster codes agree across the three snapshots. Verified daily historical joins in this batch: 0. | Official membership-effective dates, suspensions and successor mappings. |
| D | Review evaluator checks 5 of 5 test scenarios. Current independent approval count: 0. | Authenticated reviewer export, approved reviewer policy and the exact immutable request. |
| E | 15 of 15 replay regression tests passed in the focused run. Production research windows admitted by this work: 0. | Admitted point-in-time inputs, verified fees and market constraints, reviewed chronological holdout. |
| F | 0 of 12 production training evidence gates pass. | Real reviewed upstream reports and coverage measurements. |

Three original floorsheets were compared with their pinned Git blobs and recomputed SHA-256 values. The regression checks that manifests retain those verified values. Two source-manifest digests were corrected. The January 4, 2015 arithmetic exception and November 18, 2026 contract shortfall remain quarantined.

## Follow-up secondary-source evidence research (2026-11-30)

The following follow-up branches add pinned secondary-source diagnostics for the four remaining session dates. They do **not** change the 2,716/2,720 retained session count, the 12/16 secondary evidence count, or any canonical admission status.

| Date | New evidence | Remaining issue / disposition |
| --- | --- | --- |
| 2016-04-05 | ShareSansar-derived rearchive has an SKDBL row with volume 10 and turnover NPR 3,160 at close 316. | The row has open=0 and invalid OHLC geometry. The rearchive is the same upstream publisher as ShareSansar, not independent or transaction-level evidence. No primary NEPSE/floorsheet record. PR #499 (stacked on #495). |
| 2016-09-03 | A Saturday-dated ShareSansar-derived file has 65 symbols matching the pinned 2016-09-04 SocrateAI file exactly on HLCV; only 6 match full OHLCV. Its own README says the NEPSE week is Sunday–Thursday. | Likely a 2016-09-04 file mislabeled as Saturday, but both archives are secondary, 59 open values differ and 22 OHLC geometries are invalid. Keep 2016-09-03 in the denominator pending independent calendar ruling. PR #500 (stacked on #497). |
| 2017-03-06 | ShareSansar-derived rearchive sums to NPR 655,004,593, matching the retained archive; SocrateAI index close 1,358.41 agrees with Artha Bazar/TUCL. 78 overlapping stock rows match HLCV; 13 match full OHLCV. | Artha Bazar reports NPR 747.3m; SocrateAI index field named volume is 732,656,000. These are distinct unresolved measures, not interchangeable turnover. PR #502 (stacked on #496). |
| 2017-10-17 | ShareSansar-derived rearchive and SocrateAI stock file match HLCV on 92 overlapping symbols; 16 match full OHLCV. SocrateAI index close 1,559.18 agrees with Artha Bazar. | Rearchive total NPR 608,300,270 vs Artha Bazar NPR 612,092,451; 161 vs 162 companies; 12 invalid OHLC geometries. PR #501 (stacked on #496). |

The ShareSansar-derived GitHub rearchive explicitly says its data is scraped from ShareSansar and that the data is not covered by its MIT code license. Raw rearchive CSVs are therefore referenced and hashed but **not copied** into this project. Their commit dates are backfill dates, not original market-capture timestamps. SocrateAI upstream lineage is not independently established. None of these files is a NEPSE-primary response or a complete transaction-level floorsheet.

The source-daily reconciler enhancement in PR #503 now distinguishes exact HLCV matches from full OHLCV matches, reports turnover separately from share volume, hashes input files, rejects unlabelled empty CSVs, and supports explicitly identified missing-row control diagnostics. PR #505 adds a research-only earliest-positive-volume candidate audit for the 237 unverified lifecycle starts; archive-boundary candidates, invalid OHLC, duplicate rows and source disagreements remain explicit. It never writes lifecycle valid_from or verifies a first trade. Both tools remain descriptive only and cannot select a canonical source or promote records.

**Current decision:** all four dates remain unresolved for canonical session admission. The secondary evidence is more specific and reproducible, but independent review, source-rights decisions, primary exchange records where required, and the separate floorsheet/lifecycle gates remain outstanding.

### Lifecycle-start secondary research (PR #506)

A separate research pass identified **73 securities still marked unverified** in the 2026-11-26 lifecycle input with SRAN profile First Trade dates. Nine have same-day ShareSansar market reports showing trading activity; the other 64 have profile, listing-notice, next-session activity or historical-chart support only. This covers all 73 unverified security IDs >= 8000 in the snapshot. Candidates include AHL, ANLB, AVYAN, BEDC, BGWT, KDL, MKHC, DOLTI, MSHL, SMHL, CITY, IHL, MCHL, MHCL, SMH, HHL, HRL, NWCL, HATHY, MMKJL, TVCL, VLUCL, MANDU, MKCL, ILI, SNLI, NRM, RNLI, MEHL, CLI, TSHL, USHL, ULHC and GCIL.

These dates remain candidates. SRAN lineage is not independently established, page payloads have not yet been captured and hashed, and no lifecycle event/input was modified. All 73 remain unverified pending independent review. The follow-up capture pass stored 68 SRAN rendered-profile extracts with matching IPO Date/First Trade fields and SHA-256 hashes, five NepseLabs rendered extracts that did not expose the Trading Started field, and seven ShareSansar rendered market-report extracts covering ten symbol mentions. These are cleaned rendered extracts, not raw HTTP payloads or primary NEPSE records; the 73 authoritative lifecycle rows remain unchanged. See first_trade_secondary_candidates_20261130.md and its JSON manifest.
