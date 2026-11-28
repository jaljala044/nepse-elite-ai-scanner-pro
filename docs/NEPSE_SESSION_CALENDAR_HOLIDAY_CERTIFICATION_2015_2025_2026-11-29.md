# NEPSE Session Calendar — Holiday-API Closure Certification 2015–2025 (2026-11-29)

Priority-queue item 2 (P1 calendar): certify closed sessions. Phase P4.11.8 on
branch `p4114/2024-post-boundary-lifecycle-cohort` (PR #469).

## Prior state

- `data/reference/nepse_session_calendar.csv`: 3,671 rows — 3,630
  `project_accepted_open` (ShareSansar-derived baseline, not exchange-certified),
  40 `verified_closed` + 1 `verified_exceptional_closed`, all from the 2026
  holiday API capture only.
- Official holiday API raw evidence already captured for **every year
  2015–2026** (`data/evidence/raw/nepse/holiday-api-authenticated/YYYY-11-25/`,
  response bytes + SHA256 preserved, retrieved 2026-11-25) but deliberately
  not promoted: holiday listings alone do not prove exchange closure (the API
  includes gazetted holidays on which NEPSE historically traded).

## Method — two-source agreement

For each unique `holidayDate` in the 2015–2025 holiday API captures:

1. Count symbols with **positive volume** on that date across the pinned
   281-symbol Chukul unadjusted daily archive
   (`data/evidence/raw/chukul/historydata/2026-11-29/`, timestamps verified as
   NPT midnights, +05:45).
2. Promote to `verified_closed` only when **zero** symbols show positive
   volume — i.e., the official holiday listing AND an independent full-market
   archive agree there was no trading.

## Results

| Outcome | Count |
|---|---|
| Holiday records 2015–2025 (unique dates) | 457 |
| Promoted `verified_closed` | **449** |
| Excluded — observed trading (Chukul >50 symbols with volume) | 8 |
| Already present in calendar | 0 net new conflicts |

Calendar after this phase: **4,120 rows — 489 `verified_closed`,
1 `verified_exceptional_closed`, 3,630 `project_accepted_open`.**

### Holidays where the market was OPEN (correctly not closed)

| Date | Description | Chukul symbols w/ volume |
|---|---|---|
| 2015-02-19 | Democracy Day | 59 |
| 2015-12-25 | Christmas Day | 53 |
| 2017-09-26 | Chhath Parva | 89 |
| 2018-09-27 | for settlement test | 100 |
| 2018-10-01 | For settlement | 99 |
| 2018-10-02 | For settlment | 99 |
| 2018-10-03 | For settlment | 97 |
| 2021-03-08 | International Womens Day | 137 |

Five of these already existed as `project_accepted_open`; all eight are
consistent with observed trading and remain open/candidate — the holiday API
is a closure *candidate* source, not authority, exactly as the original
capture policy intended.

## Evidence fields

Each new row carries: `source_id=NEPSE_OFFICIAL_HOLIDAY_API_<year>`,
`evidence_uri` = the per-year holiday API URL,
`raw_evidence_sha256` = the preserved response hash, per-year
`retrieved_at_utc` from the capture report, `verified_at_utc` = promotion
timestamp, `scope=all_securities`, and a note recording the holiday
description plus the Chukul zero-volume corroboration.

## Validation

- `app.session_calendar.load_calendar`: 4,120 entries, all verified-row
  constraints pass (hash format, UTC timestamps, verified ≥ retrieved).
- Calendar-related unit tests: 29 pass; `test_historical_market_data_policy`:
  23 pass; snapshot/feature/readiness/trusted-artifact suites pass.
- `test_source_collector_policy` fails on `import httpx` — pre-existing
  environment issue (missing dependency in system Python), unrelated; fails
  identically on the pre-change tree.

## Backup

`backups/2026-11-29-pre-p4118/nepse_session_calendar.csv` (3,671-row prior
state) taken before modification.

## Remaining calendar work

- 3,630 `project_accepted_open` rows still ShareSansar-derived, not
  exchange-certified — certifying opens needs primary open-session evidence
  (e.g., official floorsheet/market-summary archives per date).
- 19 `unverified_closure_candidate` leads in
  `nepse_calendar_evidence_leads_2026.csv` (2026 exceptional closures:
  Dashain week, Tihar week, Chhath, Bakar Eid, Sep-21 suspension, etc.) need
  primary NEPSE notice PDFs archived.
- 198-row `nepse-session-calendar-candidates-2026.csv` candidate register
  remains unverified.
