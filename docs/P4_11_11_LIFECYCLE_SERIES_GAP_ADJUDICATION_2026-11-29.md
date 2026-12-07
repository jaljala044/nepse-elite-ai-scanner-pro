# P4.11.11 — Lifecycle Lineage Adjudication: Symbol-Series Gap Analysis (2026-11-29)

Continuation of priority-queue item 1 on branch
`p4114/2024-post-boundary-lifecycle-cohort` (PR #469). Targets the 17
"Chukul predates tradingStartDate" unverified symbols identified in P4.11.6
(plus NIMB): CFCL, CZBIL, GBBL, GBIME, JBBL, KBL, MLBL, MNBBL, NIMB, NMB,
PCBL, PRVU, SADBL, SANIMA, SBL, SHINE, SIFC.

## Method

For each symbol, the Chukul unadjusted daily series
(`data/evidence/raw/chukul/historydata/2026-11-29/`, NPT-midnight timestamps)
was analyzed for **series continuity around the official `tradingStartDate`**:

- bars in the 60 days before `tradingStartDate`
- first bar on/after `tradingStartDate`
- the largest gap anywhere in the series

## Finding — two distinct populations

### Group A: gap ends exactly at tradingStartDate (8 symbols) — PROMOTED

CFCL, GBBL, MLBL, NMB, PRVU, SBL, SHINE, SIFC. Each shows **zero bars in the
~60 days before `tradingStartDate`** and a multi-month-to-413-day gap whose
end coincides exactly with the official date; the first post-gap bar is dated
`tradingStartDate` itself. The pre-gap bars belong to a **predecessor
instrument under a reused ticker** (e.g., NMB: bars through 2014-09-29, then
nothing until 2015-11-16 = official ts). Either interpretation — predecessor
instrument or long suspension — means `tradingStartDate` is the first executed
trade of the **current security record**.

Promoted to `verified_primary_notice` with `valid_from = tradingStartDate`,
matching the P4.11.6 convention (official primary date + archive series-boundary
corroboration). 8 new `first_executed_trade` ledger events added
(`primary_nepse_notice` / `primary_notice_verified`).

| Symbol | tradingStartDate | Pre-gap end | Gap |
|---|---|---|---|
| CFCL | 2017-06-15 | (series boundary) | years |
| GBBL | 2016-11-14 | 2016-04-20 | 208d |
| MLBL | 2017-08-13 | 2017-03-14 | 152d |
| NMB | 2015-11-16 | 2014-09-29 | 413d |
| PRVU | 2017-01-15 | 2015-09-30 | 369d |
| SBL | 2016-07-11 | 2016-01-06 | 187d |
| SHINE | 2016-08-24 | 2015-10-08 | 321d |
| SIFC | 2017-04-24 | 2015-12-13 | 498d |

### Group B: continuous trading through tradingStartDate (9 symbols) — documented, unverified

CZBIL, GBIME, JBBL, KBL, MNBBL, NIMB, PCBL, SADBL, SANIMA. Chukul shows
positive-volume bars on **both sides** of `tradingStartDate` with no gap — the
security genuinely traded before the official date, so the official field
marks a later record event (re-registration/merger), not first execution.

However, every series' earliest positive bar sits at the **Chukul coverage
boundary (~2012-01)** — a coverage artifact, not a verified first trade (same
trap as NLO in P4.11.4). Floorsheet archives begin 2015 and ShareSansar 2024,
so the true first-trade date is unreachable with current sources. Rows remain
`unverified` with updated notes documenting the continuous pre-ts trading.

## Register state

| Status | Count |
|---|---|
| verified_primary_notice | 119 |
| verified_secondary_notice | 16 |
| verified_secondary_first_trade_archive_match | 33 |
| unverified | 113 |
| **Total verified** | **168 / 281 (60%)** |

Ledger: 127 events (was 119). Validators: 0 errors; lifecycle + ledger unit
tests pass (expected-count updated 119→127).

## Remaining unverified (113)

- 9 Group-B continuous-series symbols (need pre-2015 listing evidence)
- ~15 large-gap/merger suspects from P4.11.6
- 5 Chukul-only candidates awaiting listing notices
- ~58 pre-2012 symbols beyond Chukul reach
- remainder: gap cases without two-archive agreement
