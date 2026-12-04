# Stock-by-stock issue resolution tracker — P1–P10 (2026-11-29)

Scope: 281-equity universe plus the documented cross-source/file-version exceptions. This tracker consolidates the stock-level issues already evidenced in the repo; it does not modify raw data, repair rows, or authorize canonical/training/scanner promotion. All admission flags remain false.

## P1 — HRL 2026-11-19 low-price conflict — RESOLVED (field level)

- Decision: `low = 480.00` certified; project-designated `483.90` was the History Starter **close** value (field misassignment), retained as provenance only.
- Certified row: open 483.00 / high 488.00 / low 480.00 / close 483.90 / volume 49,184 (NEPSE primary today-price EOD).
- Disposition: `resolved_with_nepse_field_evidence`; record stays `HOLD_FIELD_EVIDENCE_ONLY`; `canonical_promotion_allowed=false`.
- Evidence: `Nepse-master-data` P115 APPROVED package; scanner `data/evidence/acquired/ohlcv-project-resolution-2026-11-26.json`; docs updated in commit `3274356e`.

## P2 — SAIL first trade — RESOLVED (2026-11-29)

- Master-data P121 (`3c450e2`): complete floorsheet shows **0 contracts on 2025-11-23**; debut first trade **2025-11-24 @ 301.70**.
- Lifecycle start remains `verified_secondary_notice` 2025-11-23 (listing/commencement); OHLCV/Chukul first positive volume 2025-11-24 is now consistent — no missing candle.
- Calendar `2025-11-23` `verified_open` stands (session open, zero SAIL trades). Discrepancy closed; no date shift.

## P3 — API / RHGCL 2026-11-19 field verification — RESOLVED (field scoped)

- API and RHGCL 2026-11-19: `resolved_with_nepse_field_evidence`; only captured NEPSE fields recorded; omitted `open` is not inferred.
- API supported fields: low, close, volume. RHGCL supported fields: high, low, close, volume (9,054), trades (47).
- The five 2025-07-28 conflicts (BGWT, MEHL, RAWA, RHGCL, ULHC) are `resolved_with_user_authoritative_evidence`.
- All eight conflict keys are now resolved within documented scope; no canonical promotion.

## P4 — Invalid historical OHLC rows — 1,331 quarantined

All 1,331 rows originate in `nepse-smc-data`, remain `quarantined_unresolved`, and are excluded from canonical ingestion/training. Per-symbol counts (from `docs/OHLCV_INVALID_ROW_EVIDENCE_TRIAGE_2026-11-27.md`):

| Symbol | Invalid rows |
|---|---:|
| AHPC | 588 |
| SKBBL | 379 |
| API | 122 |
| MERO | 102 |
| SPDL | 53 |
| CHL | 45 |
| HIDCL | 30 |
| RADHI | 2 |
| RAWA | 2 |
| UAIL | 2 |
| UNHPL | 2 |
| BGWT | 1 |
| HRL | 1 |
| KDBY | 1 |
| KEF | 1 |
| **Total** | **1,331** |

Rule split: high below open/low/close = 796; low above open/high/close = 535. Priority rows (external-invalid, external-missing, external-no-match) are listed in the triage doc; next step is NEPSE/CDSC-origin evidence for those 14 rows, then batch review of Open-only differences starting with AHPC/SKBBL.

### Remaining-8 symbol detail (ledger artifact retrieved 2026-11-29)

The 1,339-record ledger artifact (`ohlcv-row-level-exception-ledger`, latest validated run `46241401302`, artifact `15302102459`, head `effe777b` on `test/issue4-hrl-ledger-validator-ci-20261129`; earlier run `45933953438`/artifact `15169872483` has byte-identical invalid-row set) was downloaded and preserved at `data/reports/ohlcv_exception_ledger_run46241401302.{csv,json}` (CSV SHA-256 `74d2f2af…`, JSON `d85f8db6…`; 1,339 records = 1,331 invalid + 8 conflict keys). Note: the newest artifact reflects the in-flight HRL ledger-validator branch — HRL 2026-11-19 shows `quarantined_unresolved` there pending merge; the 1,331 invalid rows are identical across both artifacts. The 12 remaining invalid rows:

| Symbol | Date | Rule violated | SMC O/H/L/C | External O/H/L/C | External class |
|---|---|---|---|---|---|
| BGWT | 2026-04-29 | high below open | 740.0/731.0/718.0/730.0 | 720.0/731.0/718.0/730.0 | partial_or_conflicting |
| HRL | 2026-04-29 | high below open | 685.5/685.0/676.1/679.2 | 685.0/685.0/676.4/679.2 | partial_or_conflicting |
| KDBY | 2026-04-29 | high below open | 11.54/11.5/11.25/11.38 | 11.25/11.5/11.25/11.38 | partial_or_conflicting |
| KEF | 2026-04-28 | high below open | 10.89/10.8/10.7/10.79 | 10.7/10.8/10.7/10.79 | partial_or_conflicting |
| RADHI | 2018-06-19 | high below open | 262.0/257.0/243.0/250.0 | 257.0/257.0/243.0/250.0 | partial_or_conflicting |
| RADHI | 2026-04-29 | high below open | 780.0/775.0/755.0/764.8 | 775.0/775.0/755.0/764.8 | partial_or_conflicting |
| RAWA | 2026-04-27 | high below open | 648.7/645.0/625.0/630.0 | 640.0/645.0/625.0/630.0 | partial_or_conflicting |
| RAWA | 2026-04-29 | high below open | 615.0/610.0/587.0/610.0 | 610.0/610.0/587.0/610.0 | partial_or_conflicting |
| UAIL | 2026-04-24 | high below open | 449.9/449.8/440.5/445.1 | 445.0/449.8/440.5/445.1 | partial_or_conflicting |
| UAIL | 2026-04-29 | high below open | 446.0/444.9/438.0/438.0 | 442.6/444.9/438.0/438.0 | partial_or_conflicting |
| UNHPL | 2020-06-29 | low above open/high/close | 51.0/51.0/51.0/50.0 | — (symbol absent) | symbol_not_in_external_file |
| UNHPL | 2026-04-29 | high below open | 487.9/487.0/475.0/475.4 | 480.2/487.0/475.0/475.4 | partial_or_conflicting |

Pattern: 11/12 rows have SMC `Open` above `High` while the external row's
open sits at/below high — consistent with an Open-field capture defect,
not a true price-range violation. All remain `quarantined_unresolved`;
external agreement is corroboration only, never a repair.

## P5 — Repeated candles — review flags, not deletions

- Scanner archive audit: **196,542** repeated-adjacent-calendar flags (review flags; not automatically deleted).
- Master-data repeat adjudication: **196,784** candidate pairs → 31,269 suspect current non-session, 17,661 both-non-session, 147,452 calendar-coverage gap, 32 suspect previous, 370 unresolved.
- Per-stock repeated-candle matrix is not yet produced; next step is joining the repeats inventory to `symbol_evidence_matrix`.

## P6 — Missing OHLCV dates — 3,121 unresolved gap keys

`data/reports/issue5_gap_keys_recalculation_2026-11-29.csv`: 3,121 unique keys across 278 symbols, all `UNRESOLVED_NO_TRADE_OR_MISSING_OR_LIFECYCLE`; `canonical_promotion_allowed=False`. Overlap: both-sources gap 1,640; SMC-only 1,436; History-Starter-only 45.

Top gap-key symbols:

| Symbol | Gap keys | Dominant overlap |
|---|---:|---|
| AHPC | 557 | smc_only (555) |
| NLO | 544 | both_sources (544) |
| SKBBL | 443 | smc_only (441) |
| BNL | 223 | both_sources (223) |
| API | 126 | smc_only (123) |
| CHL | 103 | smc_only (101) |
| SPDL | 76 | smc_only (73) |
| UNL | 70 | both_sources (70) |
| MERO | 67 | mixed |
| PFL | 48 | — |
| SLBSL | 48 | — |
| GBLBS | 43 | — |
| UNHPL | 40 | smc_only (37) |
| HIDCL | 30 | smc_only (28) |
| BNT | 17 | — |

Unblocking requires the pre-2012 session-calendar extension (HF `urekmazino69` index files are the queued evidence source) plus lifecycle classification of each gap.

## P7 — Incomplete floorsheets — coverage quantified, transaction audit pending

`symbol_evidence_matrix_2026-11-29.csv`: `in_floorsheet=True` for 280/281; the only symbol without floorsheet coverage is **NLO**. `in_broker_summary=True` and `in_chukul=True` for all 281. Local floorsheet archives are limited (3 files: 2015-01-04, 2026-11-18, 2026-11-19 per `broker_floorsheet_coverage_2026-11-29.json`), so floorsheet quantity/rate/amount exceptions are **not yet quantified** — next step is a transaction-level floorsheet-vs-OHLCV reconciliation once more floorsheet dates are captured.

## P8 — Broker-code / quantity / transaction mismatches — no mismatches in validated scope

`broker_summary_cross_validation_2026-11-29.json`: 22,591 symbol-broker pairs across 2026-11-18/19 reconciled with **0 quantity mismatches and 0 value mismatches**; `broker_summary_market_total_reconciliation_2026-11-29.json`: all 44 broker_summary dates match published market traded shares exactly (0 mismatches). Coverage is limited to the broker_summary 44-date window (2026-07-24..2026-11-25) and 2 row-level floorsheet dates; per-symbol broker exceptions outside that window remain unenumerated.

## P9 — Two-website verification rule — documented gate

Rule: no OHLCV/admission decision from a single source; require ≥2 independent observations (scanner Module 22 OHLCV Verification Engine) plus exchange-origin evidence where available. Currently enforced as: all resolutions above are field-scoped and `canonical_promotion_allowed=false`; SocrateAI/ShareHub/Chukul are corroboration, not exchange truth.

## P10 — Release verified / quarantine unresolved — gate pending

- Master-data tiered admission: 509,277 candidates classified; **`admitted=0`** until human-signed `release_gate_approval.json`.
- Scanner: `canonical_promotion_allowed=false` on all exception dispositions; invalid OHLC rows remain quarantined.
- No verified record is released and no unresolved record is promoted by this tracker.

## Cross-cutting stock issue matrix (top issue symbols)

| Symbol | Invalid OHLC rows | Gap keys | Conflict | File-version diff | Lifecycle / other |
|---|---:|---:|---|---|---|
| AHPC | 588 | 557 | — | yes | unverified; archive boundary |
| SKBBL | 379 | 443 | — | yes | unverified |
| API | 122 | 126 | 2026-11-19 resolved (NEPSE) | yes | unverified |
| NLO | — | 544 | — | — | unverified; no floorsheet flag |
| MERO | 102 | 67 | — | yes | unverified |
| SPDL | 53 | 76 | — | yes | unverified |
| CHL | 45 | 103 | — | yes | unverified |
| HIDCL | 30 | 30 | — | yes | unverified |
| BNL | — | 223 | — | — | unverified |
| UNHPL | — | 40 | — | yes | unverified |
| HRL | — | — | 2026-11-19 resolved (NEPSE, low=480) | — | unverified |
| RHGCL | — | — | 2025-07-28 + 2026-11-19 resolved | yes | unverified |
| BGWT / MEHL / RAWA / ULHC | — | — | 2025-07-28 resolved (user) | ULHC yes | unverified |
| SAIL | — | — | — | — | verified start 2025-11-23; debut 2025-11-24 @301.70 (P121 resolved) |

File-version differences (25 instruments, `nepse-smc-data` vs `nepse-history-starter`): API, ULHC, RAWA, AHPC, KEF*, MERO, SPDL, SMJC, HLI, CHL, HDHPC, HIDCL, UNHPL, RADHI, UAIL, MEHL, HRL, BGWT, SOHL, KDBY*, SKBBL, NRIC, NIFRA, RHGCL, MEL. (*KEF/KDBY are mutual funds — secondary priority.)

## Status summary

- Resolved at field level (no canonical promotion): HRL, API, RHGCL (2026-11-19); five 2025-07-28 conflicts user-authoritative.
- Blocked on external evidence: 81 unverified lifecycle equities; pre-2012 session calendar adjudication.
- Quarantined unresolved: 1,331 invalid OHLC rows; 3,121 gap keys; repeated-candle review flags.
- Pending quantification: per-stock repeated candles, floorsheet exceptions, broker mismatches.
- Release: `admitted=0` / `canonical_promotion_allowed=false` until human release-gate approval.
