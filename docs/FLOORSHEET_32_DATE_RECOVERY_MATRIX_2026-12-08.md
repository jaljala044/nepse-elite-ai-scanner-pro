# 32-date NEPSE floorsheet recovery matrix

**Created:** 2026-12-08  
**Scope:** The 32 candidate dates carried forward from the P329 recovery register.  
**Status:** Initial evidence matrix; no date is admitted or marked PASS.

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
