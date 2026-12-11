# 32-date NEPSE floorsheet recovery matrix

**Created:** 2026-12-08  
**Scope:** The 32 candidate dates carried forward from the P329 recovery register.  
**Status:** Updated secondary archive recovery matrix; no date is admitted or marked PASS.

## Current recovery checkpoint — supersedes earlier acquisition status

27 of 32 dates now have 161,652 secondary transaction rows recovered from the public qramkrishna Drive mirror. Four dates remain without recovered tape (2019-09-12, 2020-07-26, 2020-08-26, 2020-08-30); 2016-09-03 remains the Saturday closure. Archive SHA-256: `adc938ab6f5fb0d359d2edf17c97eed5ff3157dd7b9b10761797daa364800bba`. Archive URL: https://drive.google.com/file/d/1eGBUP8-pFkdLYK2xKuKSSsMCYDCgVS6K/view. Counts and totals are from the previously generated date extracts; raw data is not redistributed here. All 27 remain PARTIAL_SECONDARY_ARCHIVE pending complete controls, source rights and independent acceptance. The original exchange response bytes remain unavailable. The following source discovery sections are retained as historical investigation records, not the latest acquisition state. The publisher restricts use to noncommercial/educational purposes.

2018-11-11: recovered 1,457 rows against 1,465 transactions in the contemporary ShareSansar market report; eight unresolved. Positive transaction evidence supersedes earlier zero-row findings from other archives.

## Source inventory at start

| Source | Published/observed coverage | Result for this 32-date range |
|---|---|---|
| Kaggle, viking303, “NEPSE Historical Floorsheet” | Publisher description reportedly claims 2014-05-05 through 2026-04-21 and `YYYY_MM_DD_floorsheet.csv` files | **NOT ENUMERATED.** Claim is a lead only. No file existence, byte size, hash, or row count has yet been retrieved. |
| SocrateAI `nepse-open-data` | Pinned manifest audit starts 2024-01-01 | No target-date files expected from the audited archive window. |
| SamirWagle `Nepse-All-Scraper` | Pinned manifest audit starts 2026-02-22 | No target-date files expected from the audited archive window. |
| Urekmazino Hugging Face | Pinned inventory starts 2024-01-02 | No target-date files expected from the audited archive window. |

The three non-Kaggle source windows above do not overlap the 2015–2020 targets. “No coverage by published archive window” is not evidence that a trading session did not occur.


## Kaggle candidate identity correction

The repository's existing source register and staging helper identify a different, previously researched Kaggle dataset: `qramkrishna/nepal-stock-exchange-data`. Its published description says historical floorsheets through 2019-10-10, split into per-company CSVs (218 companies), with no separate trade-date field in the documented schema. The existing helper is hard-coded to that slug and requires the owner's configured Kaggle CLI; no raw archive has been staged. This is not the same publisher as the user-mentioned `viking303` dataset. The viking303 name, claimed 2014-05-05–2026-04-21 coverage and daily filename convention remain an unverified lead until the exact Kaggle dataset URL/slug and live manifest are established. The matrix now tracks both candidates separately. Do not infer dates from contract numbers until their encoding is independently validated.

The existing qramkrishna candidate may support 2015–2019 dates after its archive is obtained and date extraction is validated; it cannot cover the 2020 targets under its published end date. Neither candidate currently has measured per-date availability, file hashes or row counts in this matrix.


## Additional source discovery — Merolagani historical date filter

A public scraper implementation was found in `vuwon/NEPSEAPI` (repository README and `merolagani/scraper.py`, `constants.py`, `parser.py`). It targets the public Merolagani datewise floorsheet page and documents a historical date-range interface from 2016-01-01 through 2024-04-29. Its implementation submits an ASP.NET date-filter POST and paginates the response. This is a promising acquisition route for the 2016–2020 targets, but the README's sample command is not proof that all dates are available, and no target-date response has yet been retrieved or archived in this task.

The live Merolagani floorsheet page was also independently located; it visibly provides a date filter. The search/index result only exposed the current session, not historical POST responses. Therefore Merolagani target-date file availability, row counts, daily totals and hashes remain **NOT MEASURED**.

### Scraper qualification warnings

The third-party scraper must not be treated as a validated evidence collector without additional controls:

- It parses rendered HTML and stores normalized rows, but does not preserve original HTTP response bytes or a per-page raw-response hash manifest.
- It warns when parsed rows differ from the page's expected total, but still calls `mark_scraped`; a truncated day can therefore be checkpointed as complete.
- Its parser converts quantity/rate/amount to binary floating-point values; exact monetary reconciliation should use decimal parsing from preserved source strings.
- Its database uses `transaction_no` alone as a global primary key; uniqueness across all historical dates must be tested before relying on the storage model.
- The included parser tests use a synthetic sample fixture and do not establish live historical availability or date-filter correctness.
- The project states an educational/testing purpose; check source-code and data-use terms before reusing its code or redistributing scraped records.

Consequently, use the public Merolagani page as a source lead, not as an accepted dataset yet. A qualified collector must retain raw page bytes, URL/date/page metadata, HTTP status and retrieval time; validate page count against parsed count; use exact decimal arithmetic; detect duplicate contract IDs per date and globally; and only checkpoint after all checks pass. Respect rate limits and applicable site terms.

## Other relevant source leads

- The public Kaggle `qramkrishna/nepal-stock-exchange-data` card says its archive runs through 2019-10-10, with one CSV per 218 companies and no documented separate trade-date column. The existing project helper requires owner-configured Kaggle CLI credentials. No archive bytes have been staged.
- The user-mentioned `viking303` Kaggle dataset identity and claimed daily file naming remain unverified; no exact slug or manifest is available yet.
- Public GitHub project `srijankarki07/nepse-data` describes 3,600 daily OHLCV sessions from 2011 onward, but it is **EOD price data, not transaction-level floorsheets**. It may help cross-check session existence and daily OHLCV, not supply contracts.
- Public Hugging Face Urek floorsheets begin 2024-01-02, and the audited SamirWagle floorsheet archive starts in 2026; neither supplies the 2015–2020 target transactions.


## Pinned archive measurements — 2026-12-08

The exact 32-date cohort was recovered from the prior P329 integration record in `jaljala044/Nepse-master-data` PR #60 and checked directly against `rajeevpaudel/nepse-history` at immutable commit `adc277640ae5d6840eea59b3a134e4dd6b502d56`.

- All **32/32 expected date paths exist** in that pinned archive.
- All **32/32 files are 61 bytes and header-only**, with 0 transaction rows.
- All share Git blob SHA-1 `c75ce923e3f7b1d6288294b166e076ae6e6804d2` and content SHA-256 `b2e6aa3a5c211ff810c32236e04398a179036f9541707919f61b5db55d2ab381`.
- The common file content is the CSV header only: `date,transaction_no,symbol,buyer,seller,quantity,rate,amount\n`.
- The archive's `data/discrepancies.csv` reports each as `rows_written=0,status=no_data` (checked 2026-07-05). It does not include a reliable per-date expected record count or explain whether the day was closed.

These are **measured negative results for one archive only**. The 31 non-closure dates remain `BLOCKED_EXTERNAL`; a header-only file is not proof of a non-trading day or global unavailability. The one exception is 2016-09-03: it was Saturday, the weekly closure, and is `CONFIRMED_UNAVAILABLE` as a transaction session. The adjacent 2016-09-04 Sunday session is separate and has a populated archive file.

## Secondary LTP/volume cross-check — Yonepse

The monthly JSON files in `Shubhamnpk/yonepse` at pinned commit `a59bfbceacb9cc0044828d9f45244e0e6fc8d746` were fetched and parsed. Their date index and per-symbol arrays show **30/32 dates present**, with the following per-date symbol-row counts and summed reported per-symbol volume. These are LTP/volume observations, **not contract counts or floorsheets**; turnover and trade-count fields are zero or incomplete in much of this historical data.

| Date | LTP symbol rows | Sum of symbol volume | LTP date index |
|---|---:|---:|---|
| 2015-06-01 | 39 | 307,010 | Present |
| 2016-02-21 | 50 | 678,843 | Present |
| 2016-04-05 | 56 | 420,554 | Present |
| 2016-08-08 | 61 | 620,416 | Present |
| 2016-08-09 | 48 | 210,314 | Present |
| 2016-08-10 | 109 | 2,318,449 | Present |
| 2016-09-03 | 0 | 0 | Absent |
| 2016-11-30 | 107 | 1,325,169 | Present |
| 2017-01-11 | 62 | 257,256 | Present |
| 2017-02-01 | 74 | 926,901 | Present |
| 2017-02-14 | 73 | 494,519 | Present |
| 2017-03-05 | 79 | 752,801 | Present |
| 2017-03-06 | 78 | 675,018 | Present |
| 2017-03-23 | 75 | 1,091,926 | Present |
| 2017-03-29 | 78 | 1,908,014 | Present |
| 2017-04-04 | 76 | 1,218,844 | Present |
| 2017-04-11 | 79 | 1,543,050 | Present |
| 2017-04-13 | 80 | 974,193 | Present |
| 2017-07-18 | 87 | 950,409 | Present |
| 2017-07-19 | 89 | 924,895 | Present |
| 2017-08-31 | 89 | 796,215 | Present |
| 2017-10-17 | 95 | 696,935 | Present |
| 2018-01-28 | 97 | 528,978 | Present |
| 2018-04-04 | 101 | 533,342 | Present |
| 2018-08-22 | 94 | 248,098 | Present |
| 2018-11-11 | 0 | 0 | Absent |
| 2019-01-14 | 98 | 580,488 | Present |
| 2019-01-22 | 101 | 728,321 | Present |
| 2019-09-12 | 119 | 832,908 | Present |
| 2020-07-26 | 134 | 3,145,533 | Present |
| 2020-08-26 | 131 | 4,078,147 | Present |
| 2020-08-30 | 121 | 2,638,310 | Present |

The 2018-11-11 absence requires independent official calendar adjudication; do not infer closure from the LTP index alone. The Yonepse repository has no matching historical `data/floor_sheet/daily/YYYY-MM-DD.json` transaction files for these 32 dates in the inspected pinned tree.


## Additional legacy archive lead — sheezh.com

A 2021 Reddit post by the archive's apparent publisher described a free NEPSE floorsheet archive at `https://datasets.sheezh.com/floorsheets`, claiming coverage from 2014-05-05 onward and daily updates. The linked endpoint is currently inaccessible through the available public retrieval path. A later Reddit comment (2026-11-22) says another user has JSON files from 2014-05-05 through 2021-06-29, but no downloadable files, archive hash, owner confirmation or rights statement were obtained in this review. This is a high-priority lead for the 2015–2020 cohort, not verified archive availability. Do not attribute it to the unverified `viking303` Kaggle publisher; these are separate leads until identities are established.

Next permitted recovery action for this lead: locate a public mirror or obtain the JSON archive directly from its holder with provenance, retrieval date, source terms and original bytes intact. No transaction rows are claimed from it at this stage.


## New archive lead — Laganisutra research evidence (2018-10 onward)

A public read-only research evidence site at `https://api.laganisutra.com/research/nepse/` was located. Its featured historical run spans 2018-10-01 through 2026-11-05 and reports 98,445,038 source transaction rows, 98,385,353 retained rows, 392,633 matched raw keys, and 81.51% all-field agreement. The run is explicitly marked FAILED / partial research; its page says it uses an observed database vintage and does not claim an authenticated historical snapshot or exact reproduction. The page exposes aggregate/day-level coverage, not downloadable original transaction rows or raw-byte hashes.

Important finding for 2018-11-11: the published daily coverage row shows **0 source transaction rows**, 15 raw OHLCV rows, 15 adjusted OHLCV rows, and 0 raw-only / 0 trade-only keys. This is useful independent calendar/data-quality evidence that the source's database contains no trades for that date, but it is not a transaction file and does not by itself prove an official market closure. Keep the date blocked pending calendar/official corroboration rather than relabeling it as a recovered floorsheet.

Annual coverage reported by this run: 2018 (from October) 254,990 transaction rows; 2019 1,565,202; 2020 5,397,605. This confirms the database has broad later-year transaction coverage, but it does not show whether the exact target-day rows are exportable. Request the owner/operator to provide authorized per-date CSV/Parquet or a read-only export for the 2018–2020 target dates, with raw provenance, field definitions, counts, and hashes. Do not use aggregate statistics as substitute records.

## Human escalation — who can supply the missing bytes

1. **Sheezh archive publisher / current holder** — highest-value lead for the whole 2015–2021 range. A 2021 public post claimed a free archive beginning 2014-05-05; a 2026 comment says a holder has JSON through 2021-06-29. Ask for the actual archive or a public mirror, with source/rights statement and original file hashes.
2. **Kaggle dataset owners** — ask the owner of the `viking303` floorsheet dataset to confirm the exact dataset slug, date coverage, file naming and grant a public download route; ask `qramkrishna` for the per-company CSVs and any transaction-level date mapping. A signed-in Kaggle account can download public files; owner action is needed if files are private, gated or deleted.
3. **Laganisutra research archive operator** — request per-contract source rows and provenance for the 2018–2020 dates, not just the published daily aggregates.
4. **Nepse Signal operator** — its public floorsheet page states its transaction-level archive starts in 2018. Ask whether historical per-date export/API access is available, whether it is free/licensed, and whether they can supply original contract fields for the target dates.
5. **NEPSE Data/IT department or an authorized data vendor** — formal request for certified historical floorsheets and daily totals for all remaining dates, including written permission for research use.

I can continue public repository/archive checks and reconcile any bytes that become accessible. I cannot authenticate to the user's Kaggle account, compel private dataset owners to release data, obtain NEPSE-restricted records, or represent third-party aggregate data as original NEPSE bytes. Those are the actual human/credential/authorization handoffs; they do not require another coding agent.

## September 4, 2016 — separate adjacent-session recovery

Do not include 2016-09-04 in the 32-date missing-tape cohort. The pinned archive has a populated 2016-09-04 CSV: 8,972 contracts, 2,086,381 shares, NPR 1,629,873,414.32 turnover, 141 symbols. The archive reports 9,082 expected records, leaving a 110-contract residual. A secondary Kaggle/Google Drive archive recovered 30 of those 110 rows (SKDBL 23; TNBL 7), matching their aggregate residuals exactly. The remaining 80 are NGBBL 26, RMFL 1 and TDBL 53. The 30-row subset is secondary research evidence, not original NEPSE HTTP bytes; no canonical admission is allowed. The daily aggregate cross-check and exact prior work are documented in Nepse-master-data PR #60 comments.

## Merolagani collection restriction

The prior P329 review checked Merolagani's published disclaimer and recorded that automated collection/scraping, scripts, APIs, data mining, robots and copying/redistribution are prohibited absent written permission. Therefore **do not execute the vuwon scraper or automate Merolagani requests**. The public scraper repository demonstrates only that a date-filtered technical workflow exists; it is not permission. Further acquisition requires written authorization, a permitted manual/export route, or another independently licensed archive. The earlier source-lead note above must be read subject to this restriction.

## Disposition rules

- **PASS:** The date is independently established as a NEPSE trading session; an original source file is acquired and hash-verified; schema/date/contract uniqueness/arithmetic checks pass; daily counts, volume and turnover reconcile to suitable controls; source lineage and use rights are cleared.
- **HOLD:** Any required evidence is missing, conflicting, unauthenticated, or awaiting review. This is the initial disposition for all 32 dates.
- **REJECT:** Only when reliable calendar evidence establishes the date was not a trading session, or the candidate file is demonstrably invalid and cannot be corrected from preserved evidence. A missing file alone is never grounds for REJECT.

## Required acquisition and validation fields

For each file, preserve the exact source URL, dataset revision, archive path, compressed and uncompressed byte counts, source-provided digest, locally computed SHA-256, retrieval timestamp, CSV header, row count, unique contract count, duplicate/conflicting contract count, quantity sum, amount sum, and independent daily-control references. Treat contract numbers as strings. Do not synthesize execution times or repair source rows in place.

## Important constraints

- The Kaggle coverage statement and naming convention have not yet been confirmed by a live file manifest. All Kaggle availability fields therefore remain `NOT_ENUMERATED`.
- No transaction row counts, hashes, turnover totals, or reconciliation outcomes have been invented; blank cells mean not measured.
- September 3, 2016 remains separately disputed as a possible non-session; do not silently replace it with September 4.
- This matrix is a recovery workpaper, not canonical data and not a production admission artifact.
- Production remains HOLD; AI/BUY remains disabled; admitted_records remains 0; incremental cost target is $0.
