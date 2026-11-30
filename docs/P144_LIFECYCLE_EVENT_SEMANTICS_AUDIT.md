# P144 — PR #469 lifecycle event semantics audit — 2026-12-01

Audit of the 2026-11-28 review findings against current head
`e86b94de5bdd` (branch `p4114/2024-post-boundary-lifecycle-cohort`).

## Finding 1 — tradingStartDate encoded as first_executed_trade — RESOLVED

Post-review commits `01e47879` ("Correct lifecycle event semantics and
source attribution") and `fa5f8361` retyped the 119 NEPSE
`tradingStartDate`-derived rows:

- `nepse_security_lifecycle_events_2026-11-26.csv` now contains
  **52 `exchange_reported_trading_start_reference`** events
  (`primary_nepse_notice` / `primary_exchange_reference_verified`) whose
  notes state explicitly: *"This event records the exchange-reported
  trading-start reference only; first_executed_trade remains
  unverified."*
- **0** `first_executed_trade` events carry a primary tier — verified by
  scanning all 127 event rows at `e86b94de`:
  - 67 × `secondary_market_data_archive` / `corroborated_not_exchange_primary`
    (Chukul earliest-positive-volume matches with exact request URLs,
    raw paths and SHA-256);
  - 2 × `secondary_nepse_listing_report` / `corroborated_not_exchange_primary`
    (NMLBBL 2024-05-19, SMPDA 2024-08-18, floorsheet-corroborated).
- The coverage-input `valid_from` semantics remain "reported trading
  start" (exchange eligibility), distinct from first execution — e.g.
  AHL `valid_from=2023-03-23` is `verified_primary_notice` for the
  classification-API reference field, while its first executed trade
  stays unverified.

Residual caveat (documented, not a defect): the 67 archive-corroborated
`first_executed_trade` events rest on single-lineage OHLCV earliest bars
(P139). They are labeled secondary/corroborated and do not feed
`verified_primary` status; per P139 they remain floorsheet-unverifiable
until contract-level tape evidence exists. No action taken — the
classification is honest.

## Finding 2 — fresh-IPO cohort heuristic — RESOLVED (as cohort filter)

The heuristic (tradingStartDate ≥ 2023, listing gap ≤ 45d, outside the
2007 window) is now used only to populate
`exchange_reported_trading_start_reference` events — explicitly *not* as
proof of execution. Every such event note states "Fresh-IPO cohort
filter is not proof of an executed contract." The 44 promoted rows no
longer claim first-execution status; `first_executed_trade` requires
separate corroboration.

## Finding 3 — NMLBBL/SMPDA overlap with PR #471 — DOCUMENTED, OWNER ACTION PENDING

Both PRs contain identical event IDs (`EVT-NMLBBL-20240519`,
`EVT-SMPDA-20240818`) and equivalent coverage rows; #471 targets an older
main (`2024592d`) while #469 contains the same changes plus the corrected
event semantics. A coordination comment on #471 (2026-11-30) already
recommends treating #471 as superseded by #469. See
`P144_STACKED_PR_LANDING_PLAN.md` for the landing order. No code change
required in #469; #471 must not be merged independently — closing it is
an owner decision I cannot perform.

## Finding 4 — capture pagination/response integrity — RESOLVED

`backend/capture_nepse_security_classification.py` at `e86b94de`
implements `_capture_integrity_errors`: complete page sequence
(`range(total_pages)` exactly once), HTTP 200 per page, official HTTPS
origin verification, non-empty parseable bodies, consistent
`totalPages`, unique security IDs and symbols, and non-empty row set.
Partial captures are retained but the command exits non-zero. Regression
tests in `backend/tests/test_nepse_security_classification_capture.py`
cover missing pages, non-200, page-limit truncation, inconsistent
pagination, duplicate IDs/symbols and network failure (commits
`f2a0b96f`, `18a8da24`; CI runs 46236300914, 46236914974+).

## Verification commands run

- `git show e86b94de:data/reference/nepse_security_lifecycle_events_2026-11-26.csv`
  → Counter scan: 127 events; type/tier/status matrix as above.
- `git log e86b94de -- <events csv>` → post-review commits identified.
- GitHub API reviews/comments on PRs #469/#471/#529 (2026-12-01).

## Status summary

| Finding | Status |
|---|---|
| 1. tradingStartDate ≠ first_executed_trade | Resolved at `fa5f8361`/`01e47879` |
| 2. cohort heuristic scope | Resolved — cohort filter only |
| 3. #471 overlap | Documented; #469 authoritative; #471 close = owner action |
| 4. capture integrity | Resolved at `f2a0b96f`/`18a8da24` |

Promotion/admission remain disabled: `promotion_allowed=False`,
`admitted=0`, no scanner-eligibility change.
