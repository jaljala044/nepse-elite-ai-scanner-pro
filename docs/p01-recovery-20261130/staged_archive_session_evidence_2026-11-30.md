# P01 staged-archive session evidence — 2026-11-30

Review-only evidence note. `admitted_records: 0`. No canonical session, OHLCV,
lifecycle or trading admission is made or implied. The September 3 calendar
decision is **not** applied: no authorized ruling is on file, so both date
labels remain quarantined pending independent review.

Scope: the five unresolved P01 dates were re-examined against the staged local
archives in the companion master-data repository
(`Nepse-master-data/data/staging/`, gitignored). Machine-readable manifest with
per-file SHA-256, sizes and mtimes:
`staged_archive_session_evidence_2026-11-30.json`.

## Per-date findings

| Date | Staged-archive evidence | Contract-level evidence | Assessment |
| --- | --- | --- | --- |
| 2016-04-05 (Tue) | srijan daily: 124 symbols, turnover NPR 547,101,606; menace: 41 symbols; sharehub LTP cache: 60 symbols with volume; hf_indices NEPSE close 1,375.26 | None — kaggle floorsheet archive has 2016-04-03/04/06 but **not** 04-05 | Session activity strongly corroborated by three archives plus index record and same-day SKDBL trading-commencement reports. Executed-contract and completeness evidence still missing. |
| 2016-09-03 (Sat) | srijan daily is the **only** archive labeling rows this date (146 symbols); menace has zero rows; sharehub and hf_indices date lists jump 2016-09-01 → 2016-09-04 | None | srijan's "2016-09-03" rows are the same session data other archives label 2016-09-04 (see below). No independent source supports a Saturday session. |
| 2016-09-04 (Sun) | menace: 45 symbols; sharehub: 123 symbols with LTP+volume; hf_indices NEPSE close 1,819.83 | **kaggle floorsheet: 8,972 contracts, 141 symbols** — every `Transact. No.` prefixed `20160904`, every `Date` field `2016-09-04`, zero amount-arithmetic failures, total amount NPR 1,629,873,414.32 | Strongest artifact for the disputed date: exchange contract identifiers dated 2016-09-04. Supports the Sunday label; canonical use still awaits the authorized calendar ruling. |
| 2017-03-06 (Mon) | srijan: 140 symbols, turnover NPR 655,004,593; menace: 50; sharehub: 80; hf_indices NEPSE close 1,358.41 (matches Artha Bazar and TUCL thesis) | None — kaggle archive has 03-01/02/07 but not 03-06 | Session corroborated by four archives and two secondary reports. Artha Bazar's NPR 747.3m turnover conflicts with the archive NPR 655,004,593; conflict preserved, not resolved. |
| 2017-10-17 (Tue) | srijan: 161 symbols, turnover NPR 608,300,270; menace: 52 (51 common with srijan); sharehub: 92; hf_indices NEPSE OHLC 1564.90/1573.91/1552.12/1559.18 (matches Scribd and the −5.72pt report) | None — kaggle archive has 10-15/16/18 but not 10-17 | Session corroborated by four archives and secondary reports. hf_indices `turnover_values` 554,140,032 equals Scribd's "volume" figure — suspected shared lineage; not independent. |

## The 2016-09-03 / 2016-09-04 label conflict — quantified

- srijan labels the session **2016-09-03** (Saturday); its `sessions.json`
  contains 2016-09-03 and excludes 2016-09-02 and 2016-09-04.
- menace, sharehub_ltp_cache and hf_indices all label the identical session
  **2016-09-04** (Sunday); none contains any 2016-09-02 or 2016-09-03 rows.
- Cross-checks on shared symbols: srijan-09-03 vs sharehub-09-04 — 97 common
  symbols, 89 with exact close **and** volume match; vs menace-09-04 — 45 common,
  44 exact matches.
- ADBL anchor: srijan-09-03 (O 998 H 1029 L 989 C 1020 V 13,611 turnover
  13,681,335) == sharehub-09-04 ltp 1020 V 13,611 == kaggle floorsheet-09-04
  aggregate amount 13,681,335.00, volume 13,611.
- The kaggle floorsheet transaction numbers are prefixed `20160904` and its
  `Date` column reads `2016-09-04` on all 8,972 rows.

Conclusion: the session is real; the exchange-dated contract identifiers place
it on **2016-09-04**. The srijan 2016-09-03 labeling is a one-day-early date
artifact (consistent with a UTC→NPT timestamp shift seen in other archives).
This materially strengthens the pending September 3 exclusion proposal but
does **not** itself constitute the authorized calendar decision — the proposal
remains quarantined until independent review approves it.

## Source lineage caveats

- `kaggle_floorsheet` and `nepse_historical_floorsheet` 2016-09-04 files are
  byte-identical (same SHA-256) — one lineage, counted once.
- hf_indices is a HuggingFace-hosted sector/subindex archive; its
  `turnover_values` field semantics are unverified and it shares values with
  other secondary sources — treated as secondary, not primary.
- menace is a partial per-symbol archive (77 files, 54 with rows on the
  relevant dates); srijan and sharehub have broader coverage. Menace open
  prices differ slightly from srijan on some symbols; close/volume agreement is
  the comparison used.
- No floorsheet contract capture exists for 2016-04-05, 2017-03-06 or
  2017-10-17 in any staged archive. Daily-bar agreement is not proof of the
  first executed contract and does not establish session completeness.
- Official NEPSE `today-price` history retains ~12 months; it cannot supply
  2016/2017 primary records.

## What remains missing

1. Authorized independent ruling on the 2016-09-03 vs 2016-09-04 label (the
   evidence now favors 09-04).
2. Contract-level floorsheet or NEPSE daywise market summary for 2016-04-05,
   2017-03-06 and 2017-10-17 to confirm completeness and turnover.
3. Resolution of the 2017-03-06 turnover conflict (NPR 655.0m archive vs
   NPR 747.3m Artha Bazar report).
4. Provenance/rights review before any staged archive is promoted; all staged
   sources remain `UNVERIFIED_SOURCE_ONLY` lineage.
