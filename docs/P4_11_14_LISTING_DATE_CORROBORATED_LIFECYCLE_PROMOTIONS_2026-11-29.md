# P4.11.14 — Listing-Date Corroborated Lifecycle Promotions (2026-11-29)

Phase: lifecycle backlog item 1 continuation. Branch
`p4114/2024-post-boundary-lifecycle-cohort` (PR #469). Backup:
`backups/2026-11-29-pre-pverify5/lifecycle.csv`.

## Discovery

The official NEPSE `security/classification` capture already contained
`listingDate` — the exchange listing/IPO date — distinct from the
`tradingStartDate` field that carries the 2007-07-2x migration artifact
for old listings. Cross-referencing `listingDate` against the Chukul
first-positive-volume bar for the 113 unverified symbols:

| Cohort | Count | Evidence |
|---|---|---|
| listingDate 2012–2023, Chukul first bar 1–10 days later | **25** | Official listingDate + independent archive first bar agreeing within days |
| listingDate 2012–2023, Chukul bar far from listingDate | 29 | Lineage conflicts / predecessor instruments / archive-boundary artifacts — stays unverified |
| listingDate pre-2012 (before Chukul coverage) | 59 | Official listingDate only, no archive reach — stays unverified |

## Promotions — 25 symbols → `verified_secondary_notice`

AKJCL, BNHC, FOWAD, GLBSL, GUFL, GVL, HHL, HPPL, KKHC, KMCDB, LLBS,
MFIL, MHNL, MLBS, MSLB, NLG, NYADI, SAPDBL, SHIVM, SHLB, SHPC, SMFBS,
SPHL, SSHL, UPCL.

- `valid_from` = Chukul first positive-volume bar (first *provable*
  executed trade; listingDate precedes it by 1–10 days and likely falls
  on non-trading days or record dates).
- Evidence URI = Chukul historydata endpoint; raw JSON SHA256-preserved.
- Register-only tier (no ledger events), matching the convention for
  `verified_secondary_notice`/`archive_match` rows — ledger events are
  reserved for `verified_primary_notice` promotions.

## Register state

| Status | Before | After |
|---|---|---|
| verified_primary_notice | 119 | 119 |
| verified_secondary_notice | 16 | **41** |
| verified_secondary_first_trade_archive_match | 33 | 33 |
| unverified | 113 | **88** |
| **Total verified** | 168 (60%) | **193 (69%)** |

Validator: `validate_equity_lifecycle_input.py` — **0 errors**,
`valid_input_with_unverified_lifecycle`. Ledger unchanged at 127 events
(0 errors on last validation).

## Remaining 88 unverified

- 59 pre-2012 listingDates — official date exists but zero archive
  coverage to corroborate first trade.
- 29 in-range conflicts — Chukul volume predates or postdates
  listingDate by months–years; predecessor-instrument or halt cases
  needing per-symbol lineage adjudication.
