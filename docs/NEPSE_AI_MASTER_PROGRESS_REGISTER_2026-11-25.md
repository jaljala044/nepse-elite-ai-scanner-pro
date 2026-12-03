## Agent 3 — Acceptance Defect Patch @ 06fc76f2 (PR #564, 2026-12-03)

Branch `agent3/l5-historical-portfolio-validation` @ `06fc76f2f359ac0651b4c8dc1f6e165bffc56871`. Status: READY_FOR_INDEPENDENT_REVIEW. Defect-only patch; implementation frozen after this.

Findings resolved (correction_impact.py + F01 doc):
1. F01 counts corrected — population dispositions sum to 1,489 ledger rows; 1,423 accepted = 1,418 replay-eligible + 5 inventory-only (SKBBL 2014-09-18 pre_2015_reference + REBIND_SINGLE_SOURCE).
2. Inventory-visible vs replay-eligible split in loader summary + records.
3. Replay eligibility enforces chronology/scope/calendar/CA-restriction/price-basis/value-binding/replacement-verified allowlists — real v5 ledger re-run: replay_eligible=1,418 == Agent-10 staged impact corrections exactly.
4. Bar value must equal ledger original_value (Decimal) before replacement; mismatches reported, never overwritten.
5. Resulting OHLC geometry + nonnegative volume validated; violations revert all of a bar's corrections.
6. Invalid dates, missing provenance hashes, non-PROPOSED status, non-numeric/incompatible values rejected.
7. +16 adversarial tests; 22 correction-impact tests green, 59 targeted suite green.
8. Agent-9 consumer integration: correction_impact remains a standalone research module (no in-repo consumer wired); compatible by construction — additive, research-only labels, admitted_records=0.
9. This entry + head SHA is the Agent-11 submission.

Research-only labels, immutable originals, zero admissions preserved. No merges, no activation, $0 spend. Production AI recommendations DISABLED.

