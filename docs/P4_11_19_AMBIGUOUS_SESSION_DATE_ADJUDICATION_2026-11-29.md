# P4.11.19 — Ambiguous Session-Date Adjudication (2026-11-29)

Phase: resolve the 19 `project_accepted_open` dates left unverified by
P4.11.16 Chukul volume corroboration, using the independent
`Aabishkar2/nepse-data` archive (pinned ref
`b5d75c0830e3aa151a7615590044662a61651690`, 102 overlapping symbols,
160,715 observations cross-validated in P4.11.18).

## Method

For each ambiguous date, compared per-symbol OHLCV rows between Chukul
(`data/evidence/raw/chukul/historydata/2026-11-29/`, 281 symbols) and
aabishkar2, and tested aabishkar2 rows for date-shift artifacts
(`aa[d] == chukul[d±k]`) after discovering aabishkar2 carries phantom
Saturday duplicates (e.g. 2016-09-03 == 2016-09-04) and shifted labels
(2021-03-07 "Sunday" row == Chukul Monday 2021-03-08 for 91/92 symbols).

## Promoted — dual-source agreement (5 dates)

| Date | Status | Evidence |
|---|---|---|
| 2015-05-24 | `verified_open` | Chukul 14 symbols; aabishkar2 12/12 overlapping symbols exact OHLCV match |
| 2015-05-25 | `verified_open` | Chukul 20 symbols; aabishkar2 15/16 exact (1 symbol ±1 close rounding) |
| 2018-03-05 | `verified_open` | Chukul 30 symbols; aabishkar2 16/20 match, 4 differ by ±1 close only (same open+volume) |
| 2020-05-12 | `verified_exceptional_open` | COVID-closure window: Chukul 63 symbols volume + aabishkar2 matching rows (CIT volume 50020 identical in both); NEPSE holiday API lists surrounding closure days but NOT this date; below-median participation = limited session |
| 2020-05-13 | `verified_exceptional_open` | Same pattern: Chukul 58 symbols + aabishkar2 agreement; holiday API does not close this date |

The 2020-05-12/13 finding corrects the prior assumption that the
COVID closure (2020-03-23 → 2020-06-05 per holiday API) was
unbroken: two real sessions with broad multi-symbol volume occurred
inside the window on dates the holiday API did not list as closed.

## Remain unverified — evidence ceiling (14 dates)

`project_accepted_open` retained; each has a documented reason:

- **aabishkar2 proven shifted/phantom** (its rows for the date equal a
  Chukul row on a different date — label artifact, not session evidence):
  2012-01-19 (→01-18), 2015-02-18 (→02-19, 42 symbols), 2015-12-06,
  2015-12-27, 2016-09-03 (Saturday phantom → 09-04; stays
  `verified_closed` from P4.11.16 fix), 2018-11-06, 2021-03-07
  (91/92 rows == Monday 03-08).
- **Sources present but values conflict**: 2014-09-18, 2015-02-26 —
  both archives have rows but closes/volumes diverge wildly (e.g.
  ADBL 2014-09-18: aa close 500/vol 4308 vs Chukul 485/vol 556);
  consistent with aabishkar2 date mislabeling beyond the ±5-day
  shift window.
- **aabishkar2-only, no Chukul coverage, no shift match**: 2012-12-12,
  2018-11-11/12/13 (Tihar week — likely genuine closures), 2018-12-05,
  2019-09-25 (Chukul 1 symbol only). Single-source data from an archive
  with demonstrated date-integrity defects cannot certify a session.

## Calendar state after adjudication

- `verified_open`: 3,390 (+3)
- `verified_exceptional_open`: 2 (+2, both 2020-05-12/13)
- `verified_closed`: 490; `verified_exceptional_closed`: 1
- `project_accepted_open`: 237 (all pre-2012)
- Ambiguous adjudication: 5 resolved, 14 documented at evidence ceiling

## Artifact

`data/reference/nepse_session_calendar.csv` rows for the five dates
cited above; backup `backups/2026-11-29-pre-p4119/`.
