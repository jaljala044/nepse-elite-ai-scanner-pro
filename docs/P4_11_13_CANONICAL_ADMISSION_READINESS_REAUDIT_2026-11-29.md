# P4.11.13 — Canonical Admission Readiness Re-Audit (2026-11-29)

Priority-queue item 5 (P1 canonical admission): "combine independently
reviewed evidence and exact values, prevent duplicates and quarantine
conflicts. No promotion without authority." Branch
`p4114/2024-post-boundary-lifecycle-cohort` (PR #469).

This phase re-ran the existing admission gates against the registers modified
by P4.11.7–P4.11.12. No canonical promotions were made or are permitted —
the audits confirm the fail-closed state is intact.

## 1. Historical identity readiness audit

`backend/audit_historical_identity_readiness.py` over the updated lifecycle
register, event ledger, identity evidence, crosswalk, ID snapshot, and pinned
BENH official history window:

| Check | Result |
|---|---|
| Lifecycle rows | 281 (168 dated starts, 113 undated) |
| Primary start evidence | 119 (`verified_primary_notice`) |
| Secondary start evidence | 49 (16 notice + 33 archive-match) |
| Unverified | 113 |
| Event ledger | 127 events; tiers: 121 primary_nepse_notice, 3 secondary_nepse_listing_report, 2 secondary_notice, 1 secondary_company_metadata |
| Snapshot ID matches | 281/281 |
| BENH first-trade reconciliation | PASS — first positive activity 2026-10-15, lifecycle date is secondary-tier, contract floorsheet not verified |
| `historical_identity_admission_allowed` | **false** — 0 effective-date-verified identities, predecessor IDs unresolved |
| `historical_join_admission_allowed` | **false** |
| `corporate_action_adjustment_admission_allowed` | **false** — no dated primary corporate-action dataset supplied (consistent with P4.11.12 candidate register awaiting notice-level verification) |
| `canonical_universe_promotion_allowed` | **false** |

Report: `data/reports/identity_readiness_2026-11-29.json`.

## 2. OHLCV session-integrity gate

`backend/app/session_calendar.py --input
…/2026-11-19-derived-ohlcv.csv` against the upgraded calendar:

- 346/346 rows accepted, 0 quarantined
- **`gate_pass: true`** — and materially stronger than before: every audited
  row date now resolves to `verified_open` (exchange-certified via P4.11.9)
  rather than `project_accepted_open` baseline.
- Calendar totals in report: 719 verified dates / 4,120 explicit dates.

Report: `data/reports/ohlcv-session-integrity-2026-11-29.json`.

## 3. Duplicate/conflict checks inherent in the gates

- `load_calendar` rejects duplicate dates — 4,120 unique dates enforced.
- Ledger validator rejects duplicate event IDs — 127 unique events.
- Lifecycle validator enforces date/evidence consistency — 0 errors.
- Identity audit cross-checks every event's `security_id` against the current
  snapshot — all match.

## Verdict

The evidence stack is internally consistent and admission gates remain
correctly closed pending human authority. The blocking items are evidence
*gaps*, not inconsistencies: 113 undated lifecycle starts, unresolved
predecessor identities, and unverified corporate-action candidates.
