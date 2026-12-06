# Issue #20 — segment eligibility evidence now available

The lifecycle-aware eligibility inputs this issue requires are now pinned
in the sibling master-data repo:

- **Session calendar**: 6,969 rows through 1997-07-20, 6,475
  `verified_open` (HF index adjudication + 5 promoted real sessions,
  upstream `855013e7`).
- **Lifecycle register**: 204 verified / 77 unverified equities
  (`security_identity_lifecycle_master_2026-11-29.csv`).
- **Segment eligibility scan**: `Nepse-master-data/evidence/
  segment_eligibility_2026-11-29.{csv,json}` — per-security eligible
  sessions (verified_open >= lifecycle start), admitted Tier-A OHLCV
  coverage inside the window, and longest verified streak.
  Median coverage 85.5%; 154/204 verified equities below 90% (expected —
  no-trade/suspension sessions and non-Tier-A records).

Remaining for #20 closure: reviewer selection of the first 120-session
audit segments, per-segment continuity classification, and the
reconciliation of all OHLCV fields/adjustment basis per segment — the
latter now has the P129 floorsheet-VWAP arbitration method available for
close-field disputes.
