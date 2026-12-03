## Agent 3 — QA-A3 Confirmed Defect Patch @ 8c0bb3fb (PR #564, 2026-12-04)

Branch @ `8c0bb3fbec2ce671e9258f0641f15b081ddefb76`. Status: READY_FOR_INDEPENDENT_REVIEW — QA-A3-01/02 closed pending Agent-11 re-acceptance; QA-A3-03 documented INFO.

- QA-A3-01 CLOSED: replay_with_corrections revalidates everything at the boundary (_record_replay_ok): status enum, field, strict date, numeric compatible values, provenance hashes, all restriction dimensions, exclusion marker. Caller flag never sufficient — Agent-11's forged-record bypass now applies nowhere.
- Exact enums: lifecycle={in_scope_2015plus}, calendar={VERIFIED_OPEN}, value_binding={PRIMARY_VALUE_MATCH}; CA restrictions explicit {none,none_known}.
- Staged-only mode: load_staged_corrections requires valid hash-bound exclusion artifact (expected_sha256 verified); missing/malformed/substituted -> BLOCKED.
- Exact equality VERIFIED LIVE: staged key_set == Agent-10 owner package — 1,397==1,397 zero diff (excluded21 sha256 84375d9e...c2430a).
- Revocations: strict schema (64-hex lists, dict/list forms; malformed rejected) + trusted location (regular file under evidence/, symlink rejected).
- Agent-11 adversarial suite vendored (test_agent11_a3_adversarial_regression.py): 11/11 with secure expectations; original run flipped exactly the 6 defect-documenting assertions.
- TZ defect resolved: broker_daily_history SET TimeZone='UTC' — deterministic TIMESTAMPTZ rendering; 28 broker tests green (was the 1 unrelated suite failure).
- Agent-9 handoff: consumer implementation @8c0bb3fb is additive/backward-compatible; re-vendor needed for byte-identity.
- QA-A3-03 documented: hashes presence-only by design; binding strength bounded by Agent-10 upstream verification.

137 targeted tests green. No scoring changes, merges, activation, \$0. Production AI recommendations DISABLED. Frozen pending independent defect closure.

