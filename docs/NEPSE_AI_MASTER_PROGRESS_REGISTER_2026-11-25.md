## Agent 3 — Final Backtesting & Security Integration @ 39086bee (PR #564, 2026-12-04)

Branch `agent3/l5-historical-portfolio-validation` @ `39086beecf26cc6a4fdcb7a041a6082c1bbd2476` — rebased onto maintainer acceptance commits (3531701f..15e55c65: strict YYYY-MM-DD dates, JSON root fixes, bar-date alias rejection). Status: READY_FOR_INDEPENDENT_REVIEW.

- 1/3 Revocation + trust boundary: canonical_history_consumer now verifies evidence/release_gate_revocations.json consumer-side (Agent-10 C03) — approval-file sha256, payload sha256 (producer encoding), request_sha256, item-form revocations; unreadable fails closed. correction_impact: replay requires replay_eligible=True (missing=ineligible), mandatory source hashes, strict status enums, EXPLICIT CA restrictions (missing blocks replay).
- 4 Excluded-21: load_excluded_geometry_keys() consumes agent10_l5_excluded_21_keys @3fad0e9c. Real v5 ledger: 1,489 -> 1,423 accepted = 1,397 replay-eligible (== owner package exactly) + 26 inventory-only (5 pre-2015 + 21 invalid-geometry) + 66 rejected.
- 5 Agent-8 bundle rel-2026-12-02n_2026-12-03w @c3e68300 consumed: BLOCKED — eligible_records=0, unsigned approval, PLUS payload_sha256 mismatches: payload_roots binds canonical/* to releases/generations/rel-2026-12-02n but expected hashes match rel-2026-12-03w bytes — manifest binding discrepancy reported to Agent-8.
- 6 Agent-7 @d9eb6c06 instrument restrictions: adopted by construction (upstream t13 ledger -> certification dimensions; no instrument_type column in cert schema; eligible=0 regardless).
- 7 Ablation: +3 cluster-interaction tests (co-cluster removal drops cluster once at cap 15, partial removal keeps own weight, 4-horizon determinism). Agent-2 awaiting-deliverable now satisfied @39086bee.
- 8 Four-horizon costs/liquidity/settlement: L4 robustness suite verified — 4 horizons x 15 scenarios, cost/slippage monotonicity, OOS isolation, walk-forward purge+embargo, T+2 settlement-aware ledger.
- 9 Agent-4 CA @e1c55a9a: NEW agent4_ca_evidence.py adapter — VERIFIED-status + required-dates gate; real artifact 983 entries -> 0 usable events (all UNVERIFIED_OCR_REVIEW), all excluded with reasons. +8 tests.
- 10 Agent-9: all changes additive/backward-compatible; consumer revocation check fires only when revocations file exists. Re-vendor needed for byte-identity (Agent-10 recorded consumer heads; scanner PR #563 c73ef4bc, this PR #564).
- 11 This entry + head SHA = Agent-11 submission. Full suite: 1,764 tests, 1 unrelated pre-existing TZ failure (test_broker_batch_manifest, fails on clean baseline too).

BACKTEST_BLOCKED_DATA retained — real certified backtesting still blocked. No scoring-weight changes, no merges, no activation, $0 spend. Production AI recommendations DISABLED.

