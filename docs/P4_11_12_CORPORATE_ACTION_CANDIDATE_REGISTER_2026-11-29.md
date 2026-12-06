# P4.11.12 — Corporate-Action Candidate Register from Unadjusted Archive (2026-11-29)

Priority-queue item 4 (P1 corporate actions): "verify effective dates and
raw/adjusted price basis; do not assume absence of actions." Branch
`p4114/2024-post-boundary-lifecycle-cohort` (PR #469).

## Method

The Chukul capture is **unadjusted** daily OHLCV. Corporate actions
(bonus, rights, splits, dividends-in-kind) produce overnight price
discontinuities far beyond NEPSE's daily price bands. Detector:

- consecutive **positive-volume** bars ≤5 calendar days apart
- |overnight close-to-close return| > 20%
- event date ≥ 2020-01-01 (modern circuit-limit era)

Applied to all 281 symbols → **80 candidates** written to
`data/reports/corporate_action_candidates_2026-11-29.csv` (gitignored report;
method fully reproducible from the pinned Chukul raw payloads).

## Validation of the detector

- **DORDI 2025-02-27** (−35.8%) and **BNHC 2026-02-16** (−34.6%) detected —
  both match the confirmed rights issues in
  `nepse-history-starter/scanner_inputs/corporate_actions.csv`.
- **LBBL 2025-01-05** 3% bonus correctly *not* flagged (−2.9% < threshold).
- **NRN 2025-11-27** cross-checked against the official NEPSE
  `today-price?businessDate=` capture: official closePrice 1515.2 equals the
  Chukul event close, but official `previousDayClosePrice` 1382.21 contradicts
  Chukul's prior close 1935.1 → Chukul prior-day bar is anomalous; classified
  `chukul_anomaly_official_mismatch`, **not** a corporate action. This is the
  first documented case of Chukul-vs-official price divergence.

## Register summary

| Classification | Count |
|---|---|
| candidate_unverified | 77 |
| rights_issue_confirmed (history-starter) | 2 |
| chukul_anomaly_official_mismatch | 1 |

Price-ratio buckets: 17 near 0.75, 1 near 0.5, 62 nonstandard (consistent with
rights issues whose ex-price depends on subscription price, or unadjusted
series stitching).

## Known limitation

Pre-2020 candidates (203 additional |ret|>20% events in 2012–2019) were
excluded: early-era NEPSE had wider bands and multi-month data gaps make
consecutive-bar returns unreliable. A second pass could restrict to gap≤5d
pre-2020 as well — deferred pending notice-level verification capacity.

## Next step for this item

Each `candidate_unverified` row needs dated NEPSE/SEBON corporate-action
notice (bonus/right/split announcement) or Merolagani/ShareSansar event
confirmation before entering `corporate_actions.csv` as an adjusted-basis
factor. The register prevents silently assuming price continuity.
