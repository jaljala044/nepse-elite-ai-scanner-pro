# P4.11.6 — Chukul cross-source lifecycle adjudication — 2026-11-29

Third increment on priority-queue item 1 (P1 lifecycle first-trade recovery),
following P4.11.4 (post-boundary cohort) and P4.11.5 (official classification
API). This phase cross-checks every coverage row against an independent
secondary daily-history source and adjudicates the remaining unverified cohort.

## Source acquisition

Chukul (`https://chukul.com`) is a recognized secondary provider
(`secondary_collection` tier in `app/historical_market_data_policy.py`). Its
frontend bundle exposes `GET /api/data/historydata/data/?symbol={SYM}&from=&to=`
returning TradingView-style columnar OHLCV (`{t,o,h,l,c,vol,amt}`) covering each
symbol's available history back to a ~2012-01-01 coverage boundary.

`backend/capture_chukul_security_history.py` retrieved all 281 classification
symbols on 2026-11-28 UTC (281/281 HTTP 200, 0 request errors, 0.35 s spacing).
Raw per-symbol response bytes are preserved under
`data/evidence/raw/chukul/historydata/2026-11-29/symbols/` with SHA-256
(`SHA256SUMS`, `capture-report.json`, `parsed-history-summary.json`).
Bar timestamps (~18:15 UTC) are converted to NPT dates; first-trade analysis
uses the earliest **positive-volume** bar.

Other requested sources were probed and are unavailable for this purpose:
NEPSE Alpha returns HTTP 403 (bot-blocked), sharehub.com.np is unreachable,
ShareSansar equity history only covers 2024-03 onward (already archived and
blob-verified), and NEPSE official `security/profile`/`security-detail`
endpoints return contact/market fields only — no additional date evidence.

## Cross-check of already-verified rows

Of 90 previously verified rows, 84 have Chukul first positive-volume bar ==
register `valid_from` (exact agreement). Six rows show the Chukul first
positive-volume bar **later** than `valid_from`:

| Symbol | Register valid_from | Chukul first +vol bar | Note |
|---|---|---|---|
| BHPL | 2023-01-03 | 2023-01-04 | 1 session |
| SAIL | 2025-11-23 | 2025-11-24 | Pinned OHLCV + ShareSansar also start 2025-11-24; register note already documents the one-session archive discrepancy |
| SMH | 2023-03-22 | 2023-03-27 | 3 sessions |
| SPL | 2023-03-05 | 2023-03-07 | official tradingStartDate falls on a Sunday; first trade likely 2023-03-07 |
| TVCL | 2023-11-29 | 2023-12-07 | 6 sessions |
| UNLB | 2023-02-20 | 2023-02-28 | 6 sessions |

These are **not** changed: `tradingStartDate` is the exchange's trading-release
record and may precede the first executed contract (the SAIL case shows the
same pattern already adjudicated via listing notices). The discrepancies are
recorded in `data/reports/lifecycle_chukul_adjudication_2026-11-29.csv` and
warrant floorsheet-level review before any correction. No verified row was
downgraded on secondary evidence alone.

## Promotions applied — 67 symbols

An unverified row was promoted to `verified_primary_notice` only when **all**
held:

1. Official `tradingStartDate` ≥ 2008-01-01 (outside the 2007 migration-artifact
   window).
2. Chukul first positive-volume bar date **exactly equals** `tradingStartDate`
   (independent secondary archive agreement on the symbol's trading debut —
   predecessor record reuse would show earlier Chukul bars).
3. `listingDate` within 45 days before `tradingStartDate` (fresh-listing
   pattern).

`valid_from` = official `tradingStartDate`; the evidence note records both
official field values, the security id, the Chukul raw-file path/SHA-256 and
the bar count. Matching `first_executed_trade` events
(`primary_nepse_notice` / `primary_notice_verified`) were appended to the
ledger (52 → 119 events).

Promoted cohort: AKPL, ALBSL, API, AVYAN, BARUN, BHDC, BHL, CGH, CHDC, CHL,
CYCL, DHPL, DLBS, DORDI, EHPL, ENL, FMDBL, GHL, GLH, GRDBL, HDHPC, HURJA,
ILBS, JBLB, JOSHI, KPCL, KSBBL, LBBL, LEC, MBJC, MEN, MHL, MKJC, MLBSL, NADEP,
NGPL, NHDL, NICLBSL, NIFRA, NRN, PHCL, PMHPL, PPCL, PPL, RADHI, RFPL, RHGCL,
RHPL, RURU, SAHAS, SGHC, SHEL, SIKLES, SINDU, SJCL, SKBBL, SLBBL, SLBSL, SPC,
SPDL, TPC, UHEWA, UMHL, UMRH, UNHPL, UPPER, USHEC.

SLBSL is a merger *predecessor-side* symbol (original listing 2019-01-21; the
2024 BPW merger is a later event) — its debut date is unaffected.

## Intentionally not promoted — 124 rows remain unverified

- **17 `chukul_history_predates_trading_start` conflicts**: Chukul shows
  positive-volume bars *before* the official `tradingStartDate` (e.g. CFCL,
  CZBIL, GBBL, GBIME, JBBL, KBL, MNBBL, MLBL, NIMB, PCBL, PRVU, SADBL, SANIMA,
  SBL, SHINE, SIFC). These are the strongest record-reuse/predecessor-data
  suspects and need symbol-lineage adjudication.
- **49 `later_within_chukul_coverage`**: first Chukul bar after
  `tradingStartDate` despite post-2012 dates — suspensions, trading halts,
  release-vs-first-trade gaps or Chukul series gaps; needs floorsheet review.
- **58 `later_but_trading_start_predates_chukul_coverage`**: `tradingStartDate`
  before the ~2012-01-01 Chukul boundary (includes the 47 migration-artifact
  rows); Chukul cannot confirm or refute.

Full row-level detail: `data/reports/lifecycle_chukul_adjudication_2026-11-29.csv`
(gitignored reports dir; regenerate via
`backend/adjudicate_lifecycle_chukul_first_trade.py`).

## Validation

- `validate_equity_lifecycle_input.py`: 281 rows, 0 errors — **157 verified**
  (44+67 primary, 46 secondary), **124 unverified**. Promotion still disabled.
- `validate_security_lifecycle_event_ledger.py`: 119 events, 0 errors.
- `audit_historical_identity_readiness.py`: `dated_start_count` 157,
  `primary_start_evidence_count` 111, review-only, no promotions.
- Unit tests: ledger count updated 52→119; new
  `tests/test_capture_chukul_security_history.py` (5 tests); 23 related tests
  pass locally.

## Limits and next work

- Chukul is secondary aggregator evidence; it corroborates but does not
  replace exchange-primary first-trade documents. Exact-match agreement with
  the official `tradingStartDate` is what resolves the lineage ambiguity.
- The 6 verified-row discrepancies and the 17 Chukul-earlier conflicts are
  the top candidates for the next phase: floorsheet/notice-level adjudication
  of symbol lineage (P4.44 in `nepse-smc-data` tracks the related
  effective-dated identity work).
- `tradingStartDate` semantics (trading release vs first executed contract)
  need an official definition or floorsheet sampling to close the
  release-vs-first-trade gap seen in SAIL/BHPL/SMH/SPL/TVCL/UNLB.
