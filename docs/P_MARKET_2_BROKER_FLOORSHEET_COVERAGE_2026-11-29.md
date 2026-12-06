# P-market.2 — Broker Floorsheet Code Coverage Validation (2026-11-29)

Priority-queue item 7 (P2 market/broker intelligence): validate broker code
coverage against actual floorsheet archives before promotion. Branch
`p4114/2024-post-boundary-lifecycle-cohort` (PR #469).

## Scope

All locally archived floorsheet CSVs in this repo — 3 sessions:

| Date | Transactions | Symbols | Distinct broker codes |
|---|---|---|---|
| 2015-01-04 | 2,343 | 126 | 49 |
| 2026-11-18 | 41,594 | 344 | 91 |
| 2026-11-19 | 40,818 | 346 | 91 |

## Results

- **100% directory coverage**: every buyer/seller code observed across all
  three sessions exists in the CDSC current clearing-member directory
  (92 numbers, captured 2026-11-25, SHA256 `feb4597d…`). Zero orphan codes.
- **Clean data**: all codes strictly numeric; no name strings, blanks, or
  sentinel values in buyer/seller fields.
- **Activity concentration**: top codes by share volume — 2015: #56, #49,
  #44; 2026-11-18/19: #58, #34, #17, #42/44/45 (broker rankings shifted
  over the decade, as expected).
- 2015 session shows 49 active codes vs 91 in 2026 — consistent with market
  growth and broker entry over 11 years.

## Artifacts

- `data/reports/broker_floorsheet_coverage_2026-11-29.json` — per-session
  metrics + coverage verdict.

## Limitations (fail-closed)

- CDSC directory is **current-state** — it proves code *existence* today,
  not historical effective-dated identity. Codes retired before 2026-11-25
  would appear as orphans; none did, so the 3 sampled sessions are clean.
- Floorsheet archive is **sparse**: only 3 sessions locally. The
  `nepse-history-starter` repo holds a larger `broker_summary` candidate
  archive (per `data/reference/broker_archive_candidate_manifest.json`)
  that has NOT been cross-validated here — that remains open work.
- Per-symbol broker identity verification requires dated floorsheet rows;
  coverage ≠ identity.

## Sector membership (companion finding, same phase)

`/api/nots/company/list` (652 records, all with `sectorName`) was captured
as `data/evidence/raw/nepse/company-list/2026-11-29/` (SHA256 `0d353d75…`).
All 281/281 equity symbols matched → `nepse_sector_membership_candidates_
2026-11-29.csv` (all `candidate_unverified`; point-in-time only). See
`docs/P_MARKET_1_SECTOR_MEMBERSHIP_COVERAGE_2026-11-29.md`.
