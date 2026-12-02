# P4.11.16 — Chukul-Corroborated Open-Session Certification 2016–2025 (2026-11-29)

Phase: calendar backlog item 2 continuation — certify `project_accepted_open`
sessions for 2016-01-01 → 2025-11-26 using the pinned 281-symbol Chukul
unadjusted-history archive (the same evidence base used for lifecycle and
holiday corroboration). Branch `p4114/2024-post-boundary-lifecycle-cohort`
(PR #469).

## Method

For every candidate date, counted symbols with positive volume across all
281 Chukul history files (`data/evidence/raw/chukul/historydata/2026-11-29/`,
capture-report SHA256 `41749bce…`). A date was certified `verified_open`
when count ≥ 50% of its year's median symbol count (year medians: 57 in
2016 rising to 245 in 2025, tracking universe growth).

## Extension to Chukul's full reach (2012–2015)

The same method was applied to 2012-01-01 → 2015-12-31 (year medians
31/37/50/53): **895 additional `verified_open`**, 9 ambiguous dates kept
`project_accepted_open` (5 zero-volume: 2012-01-19, 2012-12-12,
2015-02-18, 2015-12-06, 2015-12-27; 4 weak: 2014-09-18, 2015-02-26,
2015-05-24/25).

## Results (combined)

| Outcome | Dates |
|---|---|
| → `verified_open` (Chukul corroborated) | **3,158** (2,263 + 895) |
| → `verified_closed` | 1 (2016-09-03 Saturday, zero volume) |
| remain `project_accepted_open` (ambiguous) | 19 (10 in 2016–2025 + 9 in 2012–2015) |

Calendar now: **3,387 verified_open**, 490 verified_closed,
242 project_accepted_open (all pre-2012), 1 exceptional — covering the
entire Chukul archive window 2012-01-01 → 2026-11-27.

## The 10 ambiguous dates (kept project_accepted, documented)

| Date | Chukul vol | Assessment |
|---|---|---|
| 2018-03-05 | 30 (0.32×) | Partial capture — possible half-day or Chukul gap |
| 2018-11-06 | 0 | Tihar-week edge; holiday API certified 11-07/08/09 but not 06 — possible unlisted closure or gap |
| 2018-11-11/12/13 | 0 | Post-Tihar Sun–Tue all zero while 11-14 normal — likely Chukul gap or extended closure |
| 2018-12-05 | 0 | Isolated zero between normal sessions |
| 2019-09-25 | 1 | Near-zero single symbol |
| 2020-05-12/13 | 63/58 (≈0.45×) | Inside NEPSE COVID closure window (Mar–May 2020); residual bars ambiguous |
| 2021-03-07 | 0 | Sunday zero between normal Mon sessions |

None could be certified open (insufficient volume) nor closed (no official
per-date closure evidence) — correctly left unverified rather than guessed.

## Evidence notes

- Single-archive corroboration (Chukul only); exchange-primary
  `today-price` API cannot reach pre-2025-11-27 dates (retention limit).
- Volume-count method is robust: real sessions show 41–256 symbols
  (year-scaled), closures/ambiguous dates show 0–63 with a clean gap
  between the 0.48× ceiling and 0.5× threshold boundary cases reviewed
  individually.
- Calendar tests: `test_session_calendar`, `test_calendar_evidence_manifest`,
  `test_calendar_coverage_matrix` — 29 tests OK.

## Remaining calendar gap

242 `project_accepted_open` dates, all pre-2012 — below Chukul archive
coverage (starts 2012-01-01). These are the only uncertified opens left;
they need a pre-2012 daily volume source (none identified: aabishkar2
starts ~2009 but per-symbol coverage varies and was not used for
session-level certification).
