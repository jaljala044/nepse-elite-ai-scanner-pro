# Phase 4 reconciliation with Agent 9's `6ffac5a8`

During Phase 4, PR #599's head advanced from `aa5e079e` to `6ffac5a8`
("P0 Phase-3 runtime defect closure: PIT, TOCTOU, ownership, identity guards").
The Phase 4 baseline branch `agent12/p0-on-pr599` remains at `245d887b`
(based on `aa5e079e`) and is preserved unchanged.

A separate branch `agent12/p0-on-pr599-v2` integrates the same 19 patches onto
`6ffac5a8`.

## What Agent 9 changed

* **T14 — verify+fetch in one snapshot.** `_research_read_guard_tx` runs inside
  the caller's transaction; `get_generation_data`, `activate_generation` and
  `historical_reader` fetch rows in the same snapshot that was verified.
  This closes the Phase 4 open defect (write landing between guard and load).
* T12/T13 exact-UTC `available_at`, mandatory decision cutoff, NULL receipts.
* T15/T16/T17/T18/T19 fingerprint coverage, rollback ownership, identity
  rejection, per-generation persistence serialization.
* `test_live_market.py` made deterministic by patching `_npt_now`.

## Integration

* 19 patches applied onto `6ffac5a8` with `git am -3`.
* One conflict: `test_live_market.py` (both sides made the Friday test
  deterministic). Resolved by taking the Phase 3 suite, which is a superset:
  explicit timestamps for Friday boundaries, Saturday/Sunday, holidays,
  exceptional-open override, naive and UTC input. None of Agent 9's assertion
  intent was dropped — their Friday 16:00 CLOSED case is covered.
* No other conflicts; `main.py`, `private_paths.py`, `private_accounts.py`,
  `portfolio_service.py` and the new adversarial suite applied cleanly.

## Re-verification on v2

| Check | Result |
| --- | --- |
| Full backend suite | **3252 tests, OK, 0 failures, 3 skipped** (65 s) |
| Phase 4 probe | **11/11 PASS** — including `T02 storage verify-then-load TOCTOU — no tampered row served` |
| Private-store swap | refused by revalidation (our commit) |
| Replay | v2 series replays onto `6ffac5a8` (see v2 evidence) |

## Status of the Phase 4 open defect

**CLOSED UPSTREAM** by Agent 9's T14 change, confirmed by the same
deterministic probe that reproduced it on `95741a34`. No storage code was
modified by Agent 12.

## Recommendation

Publish the v2 branch (`6ffac5a8` + 19 patches) rather than the
`aa5e079e`-based branch; the older branch remains for reproducibility and
audit of the Phase 2/3 evidence.
