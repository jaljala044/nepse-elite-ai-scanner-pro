# P4.11.18 — OHLCV Cross-Source Validation 2016–2024 (2026-11-29)

Phase: independent cross-check of the Chukul unadjusted OHLCV archive
against `Aabishkar2/nepse-data` (`data/company-wise/*.csv`, pinned ref
`b5d75c0830e3aa151a7615590044662a61651690`).

## Scope

- 102 symbols present in both sources (of 281 lifecycle equities; aabishkar2
  covers 124 files total, 102 overlapping).
- All common symbol-dates ≥ 2016-01-01: **160,715 observations**.

## Results

| Metric | Match | Rate |
|---|---|---|
| Close price exact (<0.01) | 154,988 | 96.4% |
| Close within 1% | +4,458 | 99.2% total |
| Hard price mismatch (>1%) | 1,269 | 0.79% |
| Volume match | 157,995 | 98.3% |

## Mismatch assessment

Hard mismatches are small and non-systematic (typical 1–5% price deltas,
e.g. UNHPL 56 vs 57, SCB 1932 vs 1900). Consistent with corporate-action
adjustment differences or isolated source errors — no evidence of Chukul
systematic distortion. Per-symbol worst cases remain ≥93% agreement.

## Verdict

The Chukul archive — now the backbone of calendar open-session
certification (P4.11.16), lifecycle corroboration (P4.11.6/14), and
corporate-action detection (P4.11.12) — is **independently validated**
against a second source at 99.2% price / 98.3% volume agreement over
160K observations spanning 2016–2024.

## Artifact

`data/reports/ohlcv_cross_source_validation_2016_2024.json`
(Aabishkar2 files fetched at pinned ref; external source, not committed.)
