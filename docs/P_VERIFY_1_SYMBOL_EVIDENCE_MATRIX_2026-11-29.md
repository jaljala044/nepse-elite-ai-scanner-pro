# P-verify.1 — Per-Symbol Evidence Matrix: All 281 Equities (2026-11-29)

Full-population verification of every equity symbol across all evidence
sources. Branch `p4114/2024-post-boundary-lifecycle-cohort` (PR #469).

## Artifacts

- `data/reports/symbol_evidence_matrix_2026-11-29.csv` — one row per symbol
  (281 rows × 20 evidence columns)
- `data/reports/symbol_evidence_summary_2026-11-29.json` — aggregate verdicts

## Coverage results — every stock checked

| Evidence source | Coverage | Notes |
|---|---|---|
| Project OHLCV (`03_stock_charts_ohlcv`) | **281/281** | Window starts 2024-03-04 for most symbols — recent history only, not full-life |
| Chukul full history (unadjusted) | **281/281** | Earliest bar 2012-01-01; raw payloads SHA256-preserved |
| Broker summary archive | **281/281** | Present across 44 daily files |
| Floorsheet transactions | **280/281** | Only NLO absent |
| Sector membership | **281/281** | Official `sectorName`, candidate_unverified |
| Security-ID crosswalk | **281/281** | `snapshot_id_match_active_status_A` |

## Lifecycle evidence cross-check vs Chukul first-volume bar

| Category | Count | Meaning |
|---|---|---|
| Exact match | 154 | Chukul first positive-volume bar == verified start |
| Chukul first bar AFTER start | 6 | Documented release-vs-first-trade gaps (BHPL, SAIL, SMH, SPL, TVCL, UNLB) |
| Chukul first bar BEFORE start | 8 | Documented predecessor-lineage cases (CFCL, GBBL, MLBL, NMB, PRVU, SBL, SHINE, SIFC) |
| Unverified | 113 | Chukul data exists but cannot resolve first trade (pre-2012 coverage gap or ambiguity) |

## Anomaly found

**NLO** is the only symbol stale in *both* OHLCV sources (last bar
2026-09-30) and absent from floorsheets — consistent with a trading
suspension/halt, yet `active_status` remains `A` in the snapshot. Both
independent sources agree, so the data is internally consistent; the
suspension itself is undocumented in any register.

## Evidence for passing — verdict per symbol class

- **168 verified symbols**: lifecycle start + OHLCV + broker + sector +
  Chukul all present and mutually consistent → **pass**
- **113 unverified symbols**: all market/broker/sector/OHLCV evidence
  present, but first-trade date lacks primary or dual-archive evidence →
  **hold** (evidence ceiling: pre-2015 listing notices unavailable via
  current APIs)
- **NLO**: data consistent but trading status ambiguous → **flag for
  review**

`promotion_allowed: false` — matrix is a verification artifact, not an
admission decision.
