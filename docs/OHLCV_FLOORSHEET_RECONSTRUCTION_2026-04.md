# Issue #4 — April 2026 floorsheet reconstruction evidence

## Result

A row-level reconstruction has now been completed for **13 of the 1,331 invalid OHLC rows**. These are all 13 invalid rows dated in April 2026. The four date-level floorsheet files were fetched at pinned commits from two separately maintained archives. For every affected symbol/date, the two archives matched exactly by contract ID and transaction fields: **zero missing IDs, zero extra IDs, zero field mismatches**.

The matching transaction records reproduce open (rate at lowest contract number), close (rate at highest contract number), high, low, volume (sum of quantities), and trade count. This is stronger evidence than using the SocrateAI daily EOD candidate alone; that daily candidate disagreed with floorsheet volume on several rows.

## Row-level reconstruction

| Symbol | Date | Original O/H/L/C/V | Floorsheet O/H/L/C/V | Trades |
|---|---|---|---|---:|
| MERO | 2026-04-24 | 731.1 / 730.0 / 720.0 / 726.0 / 1671.0 | 730 / 730 / 720 / 726 / 1671 | 34 |
| UAIL | 2026-04-24 | 449.9 / 449.8 / 440.5 / 445.1 / 4553.0 | 445 / 449.8 / 440.5 / 445.1 / 4553 | 52 |
| API | 2026-04-27 | 339.9 / 345.0 / 340.0 / 341.0 / 206969.0 | 345 / 345 / 331.8 / 341 / 206969 | 543 |
| RAWA | 2026-04-27 | 648.7 / 645.0 / 625.0 / 630.0 / 3747.0 | 640 / 645 / 625 / 630 / 3747 | 42 |
| KEF | 2026-04-28 | 10.89 / 10.8 / 10.7 / 10.79 / 5400.0 | 10.7 / 10.8 / 10.7 / 10.79 / 5400 | 20 |
| SPDL | 2026-04-28 | 408.0 / 406.3 / 396.0 / 399.0 / 64356.0 | 404 / 406.3 / 389 / 399 / 64356 | 212 |
| BGWT | 2026-04-29 | 740.0 / 731.0 / 718.0 / 730.0 / 1573.0 | 720 / 731 / 700.4 / 730 / 1573 | 32 |
| HRL | 2026-04-29 | 685.5 / 685.0 / 676.1 / 679.2 / 74867.0 | 685 / 685 / 659.4 / 679.2 / 74867 | 900 |
| KDBY | 2026-04-29 | 11.54 / 11.5 / 11.25 / 11.38 / 23420.0 | 11.25 / 11.5 / 11.25 / 11.38 / 23420 | 42 |
| RADHI | 2026-04-29 | 780.0 / 775.0 / 755.0 / 764.8 / 57510.0 | 775 / 775 / 749.9 / 764.8 / 57510 | 276 |
| RAWA | 2026-04-29 | 615.0 / 610.0 / 587.0 / 610.0 / 2840.0 | 610 / 610 / 587 / 610 / 2840 | 58 |
| UAIL | 2026-04-29 | 446.0 / 444.9 / 438.0 / 438.0 / 9360.0 | 442.6 / 444.9 / 424.9 / 438 / 9360 | 102 |
| UNHPL | 2026-04-29 | 487.9 / 487.0 / 475.0 / 475.4 / 46481.0 | 480.2 / 487 / 475 / 475.4 / 46481 | 150 |

## Pinned evidence

- SMC source commit: `ef9e217cd143f840ab22521b51293284d8e7a063`.
- SocrateAI floorsheet commit: `ffcc5c12f25a8344ec4e08fe1ff699301ead7c69`.
- SamirWagle floorsheet commit: `c20b9980baab0ab92dbba8c269d24d302188bc3f`.
- Daily-file Git blob SHAs and each original source row's SHA-256, path and line number are in `data/reference/ohlcv_floorsheet_reconstruction_2026-04.json`.

## Disposition and next work

These 13 rows now have complete transaction-level reconstruction candidates. The raw SMC source rows remain unchanged. The evidence does **not** authorize canonical admission, training, or production use; both floorsheet archives may derive from the same upstream exchange feed.

**Remaining invalid rows: 1,318.** The current floorsheet manifests start in 2024, so they do not cover the 2009–2020 bulk of the invalid rows. The next recovery target is the 2015–2020 rows: locate date-complete floorsheet captures or dated exchange daily-price records, then apply the same exact-contract reconciliation. Do not use the SocrateAI EOD candidate as a final replacement by itself.


## Updated historical recovery disposition — 2026-12-19

The pinned `sarojrana/nepse-data` cross-check covered 1,318 rows dated 2009–2021: 1,251 match High, Low, Close and Volume; 29 have field conflicts; 37 have no matching date; and one date is duplicated. The duplicated AHPC 2010-04-15 records are three exact copies with identical transaction count, volume, high, low and close. The cross-check now collapses those identical copies; it does not collapse conflicting duplicates.

A source-level diagnostic also found that **1,286 of 1,325 invalid rows with a prior session record have Open exactly equal to the preceding session Close**. This is strong evidence of systematic previous-close substitution in the Open field, but it is not by itself proof of the true opening trade.

The combined evidence overlay classifies **1,275 of 1,331 rows (95.8%)** as research correction candidates:
- 1,239: non-open fields match the pinned secondary archive and the SocrateAI candidate Open is inside the corroborated daily range.
- 22: SocrateAI and Sarojrana agree on the disputed fields, with candidate Open inside the range.
- 1: the identical-duplicate date has a matching candidate Open inside the range.
- 13: transaction-level floor reconstruction from two matching archives.

**56 rows remain unresolved**: 37 missing secondary dates, 8 missing candidate Open values, 11 conflicting or insufficient candidate records. The Merolagani probe is testing historical transaction retrieval for 2017–2020 before expanding to the 658 affected rows across 390 dates in those years. The 2015 and 2009–2014 rows still require an older floorsheet archive or other dated opening-trade evidence.

All 1,275 rows remain research-only candidates. No raw source row, canonical dataset, training dataset, or production dataset has been changed.
