# Stock-by-stock issue resolution tracker — P1–P10 (2026-11-29)

Scope: 281-equity universe plus the documented cross-source/file-version exceptions. This tracker consolidates the stock-level issues already evidenced in the repo; it does not modify raw data, repair rows, or authorize canonical/training/scanner promotion. All admission flags remain false.

## P1 — HRL 2026-11-19 low-price conflict — RESOLVED (field level)

- Decision: `low = 480.00` certified; project-designated `483.90` was the History Starter **close** value (field misassignment), retained as provenance only.
- Certified row: open 483.00 / high 488.00 / low 480.00 / close 483.90 / volume 49,184 (NEPSE primary today-price EOD).
- Disposition: `resolved_with_nepse_field_evidence`; record stays `HOLD_FIELD_EVIDENCE_ONLY`; `canonical_promotion_allowed=false`.
- Evidence: `Nepse-master-data` P115 APPROVED package; scanner `data/evidence/acquired/ohlcv-project-resolution-2026-11-26.json`; docs updated in commit `3274356e`.

## P2 — SAIL 2025-11-23 first-trade candle — BLOCKED (external floorsheet)

- Lifecycle: `verified_secondary_notice`, official trading start `2025-11-23`.
- OHLCV archive / Chukul first positive volume: `2025-11-24` (306 rows, range `2025-11-24..2026-11-20`).
- Calendar: `2025-11-23` is `verified_open`.
- Adjudication: `later_within_chukul_coverage` — discrepancy preserved; date **not** shifted to fit archive.
- Required next evidence: complete NEPSE floorsheet for 2025-11-23 (external acquisition).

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
| Remaining 8 symbols | 12 (ledger artifact needed for names) |
| **Total** | **1,331** |

Rule split: high below open/low/close = 796; low above open/high/close = 535. Priority rows (external-invalid, external-missing, external-no-match) are listed in the triage doc; next step is NEPSE/CDSC-origin evidence for those 14 rows, then batch review of Open-only differences starting with AHPC/SKBBL.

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
| SAIL | — | — | — | — | verified start 2025-11-23; archive starts 2025-11-24 (P2 blocker) |

File-version differences (25 instruments, `nepse-smc-data` vs `nepse-history-starter`): API, ULHC, RAWA, AHPC, KEF*, MERO, SPDL, SMJC, HLI, CHL, HDHPC, HIDCL, UNHPL, RADHI, UAIL, MEHL, HRL, BGWT, SOHL, KDBY*, SKBBL, NRIC, NIFRA, RHGCL, MEL. (*KEF/KDBY are mutual funds — secondary priority.)

## Status summary

- Resolved at field level (no canonical promotion): HRL, API, RHGCL (2026-11-19); five 2025-07-28 conflicts user-authoritative.
- Blocked on external evidence: SAIL floorsheet (P2); 81 unverified lifecycle equities; pre-2012 session calendar.
- Quarantined unresolved: 1,331 invalid OHLC rows; 3,121 gap keys; repeated-candle review flags.
- Pending quantification: per-stock repeated candles, floorsheet exceptions, broker mismatches.
- Release: `admitted=0` / `canonical_promotion_allowed=false` until human release-gate approval.
