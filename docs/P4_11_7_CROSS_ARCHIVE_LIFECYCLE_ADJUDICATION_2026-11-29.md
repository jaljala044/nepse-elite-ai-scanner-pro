# P4.11.7 — Cross-Archive Adjudication of P4.11.6 Gap Cases (2026-11-29)

Continuation of priority-queue item 1 (lifecycle first-trade recovery) on branch
`p4114/2024-post-boundary-lifecycle-cohort` (PR #469). P4.11.6 produced 124
unverified symbols; this phase adjudicates the subset where independent price
archives allow a two-source comparison beyond Chukul alone.

## Scope and method

The 124 unverified rows were bucketed by P4.11.6:

- 17 Chukul-predates-`tradingStartDate` lineage conflicts (record-reuse suspects)
- 49 Chukul-later-in-coverage (release date precedes first positive-volume bar)
- 58 pre-2012 (beyond Chukul history reach)

For the 49 gap cases, each symbol's pinned project OHLCV archive
(`data/evidence/raw/...` daily-security-prices and per-symbol OHLCV files) was
compared against the Chukul unadjusted-history capture
(`data/evidence/raw/chukul/historydata/2026-11-29/`, 281 symbols, SHA256
preserved). Promotion requires:

1. `tradingStartDate` on a non-session or pre-first-bar date (release record,
   not an executed trade), AND
2. **two independent archives** (project OHLCV + Chukul) agreeing exactly on the
   same first positive-volume date.

## Results — 3 promotions

| Symbol | tradingStartDate | First executed trade | Evidence |
|---|---|---|---|
| HIDCL | 2016-07-10 (Sunday) | 2016-07-12 | Project OHLCV + Chukul first positive-volume bar agree |
| MERO | 2016-07-05 | 2016-09-05 | Project OHLCV + Chukul agree; 62-day post-release gap consistent with trading halt |
| NRIC | 2020-06-15 (market-closed) | 2020-06-29 | Project OHLCV + Chukul agree |

All three promoted to `verified_secondary_first_trade_archive_match` with
`valid_from` set to the corroborated first executed-trade date. Per the
established convention for this tier, no `first_executed_trade` ledger events
were added (the 30 pre-existing archive-match rows likewise have no ledger
events); the coverage-input note carries the full evidence trail.

## Held cases (documented, not promoted)

- **5 Chukul-only candidates** (GUFL, HHL, HPPL, SHPC, SPHL): official release
  date on a non-trading day + independent Chukul first positive-volume bar a
  few sessions later, but only ONE archive corroborates. Existing
  archive-match rows all had a dated listing notice plus archive agreement;
  these lack the notice, so they remain `unverified` pending a secondary
  listing notice or a second archive.
- **~15 large-gap suspects** (MATRI, SMPDA already verified, RIDI, SWMF, LSL,
  etc., gaps of months to years): consistent with security-record reuse or
  post-merger relisting, not first-trade ambiguity. Need lineage/notice-level
  adjudication.
- **Weekend/holiday `tradingStartDate` rows without archive agreement**:
  remain unverified.
- **17 Chukul-earlier lineage conflicts** (mostly banks: CFCL, CZBIL, GBBL,
  GBIME, JBBL, KBL, MLBL, MNBBL, NIMB, NMB, PCBL, PRVU, SADBL, SANIMA, SBL,
  SHINE, SIFC): Chukul shows positive volume BEFORE the official
  `tradingStartDate`, indicating the official field tracks a later record
  event (relisting/capital change) while Chukul tracks the older instrument's
  trading. Fail-closed: not promoted; flagged for symbol-lineage adjudication.
- **58 pre-2012 rows**: outside Chukul reach; need NEPSE notice archives or
  ShareSansar pre-2024 floorsheet data (currently unavailable — ShareSansar
  archive begins 2024, nepsealpha bot-blocked, sharehub unreachable).

## Register state after P4.11.7

| Status | Count |
|---|---|
| verified_primary_notice | 111 |
| verified_secondary_notice | 16 |
| verified_secondary_first_trade_archive_match | 33 |
| unverified | 121 |
| **Total verified** | **160 / 281 (57%)** |

## Validation

- `validate_equity_lifecycle_input.py`: 0 errors (160 verified / 121 unverified)
- `validate_security_lifecycle_event_ledger.py`: 0 errors (119 events, unchanged)
- Related unit tests pass; no new code added this phase (data-only
  adjudication, same convention as P4.11.4).

## Cross-source status

- NEPSE official `security/classification`: ✅ used (P4.11.5)
- Chukul `historydata`: ✅ used (P4.11.6)
- Project OHLCV archive: ✅ used (this phase)
- ShareSansar: ✅ archived 2024+ (not needed for these 2016–2020 dates)
- NEPSE Alpha: ❌ 403 bot-blocked; ShareHub: ❌ unreachable
- Floorsheet archives: HF `urekmazino69/Nepse-floorsheet-and-indices` covers
  2024-01-02→2026-08-26 only; too late for the promoted 2016–2020 dates
