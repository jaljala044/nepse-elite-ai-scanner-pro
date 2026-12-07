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
