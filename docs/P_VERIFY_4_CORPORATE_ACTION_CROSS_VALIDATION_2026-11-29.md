# P-verify.4 — Corporate-Action Detector Cross-Validation (2026-11-29)

Validated the P4.11.12 corporate-action candidate detector (80 overnight
discontinuities >20% from unadjusted Chukul archive) against the curated
`nepse-history-starter/scanner_inputs/corporate_actions.csv` — 3 events
with ShareSansar/MeroLagani references.

## Results

| Symbol | Curated event | Detector result | Match |
|---|---|---|---|
| DORDI | RIGHTS 2025-02-27 (−35.8% expected) | Caught: −35.83% on 2025-02-27 | ✅ |
| BNHC | RIGHTS 2026-02-16 (−34.6% expected) | Caught: −34.55% on 2026-02-16 | ✅ |
| LBBL | BONUS 3% 2025-01-05 | Correctly below 20% threshold | ✅ (small action) |

The detector reproduces both documented rights issues at the exact event
dates and correctly ignores the small bonus. The 77 remaining
`candidate_unverified` rows still require dated NEPSE/SEBON notices before
any price-factor adjustment — unchanged guardrail.

## Artifact

`data/reports/corporate_action_cross_validation_2026-11-29.json`
