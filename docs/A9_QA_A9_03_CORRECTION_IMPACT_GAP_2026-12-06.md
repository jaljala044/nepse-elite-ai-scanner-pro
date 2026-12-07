# QA-A9-03 — Corporate-action / correction-impact runtime gap (2026-12-06)

Integrated runtime: `agent9/l3-integrated-qualification` @ 34c71407
(PR #566 + PR #595 + PR #596). Finding verified by direct code search on
the integrated head. **Reported for ChatGPT correction — not implemented
here (domain ownership).**

## Finding

The corporate-action correction-impact stack exists only as library code.
It has **zero runtime call sites**: nothing in `backend/app/main.py`
imports `ca_runtime`, `correction_impact`, `corporate_action_ledger`,
`corporate_action_policy`, or `agent4_ca_evidence`, and no HTTP route
serves corporate actions, CA clearance, or correction-impact results.

## Exact call sites

- `backend/app/ca_runtime.py` — `event_history()`, `approval_status()`,
  `adjustment_eligibility()`, `restriction_report()`,
  `correction_impact()`, `service_status()`. **Callers: none outside
  `backend/tests/test_agent10_ca_runtime.py`.**
- `backend/app/correction_impact.py` — `load_correction_ledger()`,
  `replay_with_corrections()`. **Callers: `ca_runtime.py` only.**
- `backend/app/corporate_action_ledger.py`,
  `backend/app/corporate_action_policy.py`,
  `backend/app/agent4_ca_evidence.py` — **no callers in `app/main.py` or
  any route module.**
- Typed data IS persisted but unserved: `gen_corporate_actions`,
  `staging_gen_rel_2026_12_05a_2026_12_05a_corporate_actions`,
  `..._ca_clearance_events`, `..._ca_clearance_records` are imported by
  `scripts/staging_release_refresh.py` and counted in readiness, yet no
  endpoint exposes them.

## Consequence

The T19 "correction-impact consumer" cannot be exercised through the
running application: there is no authenticated route that reaches
`ca_runtime.correction_impact`, so correction proposals cannot be
queried, replayed or reported at runtime. Scanner/historical paths also
cannot consume CA restrictions because no reader wires
`restriction_report`/`adjustment_eligibility` into bar assembly.

## Suggested correction scope (for owner)

1. Authenticated routes (e.g. `/v1/research/corporate-actions/...`) that
   bind `generation_id`/`release_id`, enforce `decision_cutoff`, and
   call `ca_runtime` functions with verified-store evidence.
2. Wire `adjustment_eligibility`/`restriction_report` into
   `historical_reader`/`canonical_runtime` so CA-restricted observations
   stay withheld rather than silently raw.
3. Regression tests proving restricted CA records cannot enter scanner
   rankings, signals, backtests or portfolio valuations.

Restrictions unchanged: admitted_records=0, research-only, no
production promotion.
