# Issue #5 — repeated adjacent OHLCV candidate classification status

The 196,784-candidate classification requested by this issue has been
executed in the sibling master-data repo against the extended verified
session calendar (6,969 rows through 1997, upstream pin `855013e7`).

Artifact: `Nepse-master-data/evidence/repeat_pair_adjudication_2026-11-29.{csv,json}`
- Input pairs: `data/artifacts/repeat_14985599288/repeated_adjacent_ohlcv_candidates.csv`
  (sha `9fd35b2a…`), exactly 196,784 rows / 483 symbols — matches the issue baseline.
- Per-pair verdicts:
  - CALENDAR_COVERAGE_GAP_REVIEW: 147,452
  - SUSPECT_CURRENT_NON_SESSION: 31,269
  - BOTH_NON_SESSION_REVIEW: 17,661
  - UNRESOLVED_REVIEW: 370
  - SUSPECT_PREVIOUS_NON_SESSION: 32

Companion per-symbol rollup: `repeat_pair_adjudication_per_symbol_2026-11-29.{csv,json}`.

Review-only: no quarantine feeds were modified; `admitted_records=0`.
Remaining work for closure: reviewer sign-off on verdict semantics and
decision on whether SUSPECT_* pairs feed upstream row-level repair.
