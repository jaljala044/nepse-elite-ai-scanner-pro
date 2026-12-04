# Direct takeover checkpoint — 2026-12-04
Working branch: agent9/l3-final-application-qualification. Prior browser checkpoint 7e265b9a74f7f8a33615c69648684bd230924617: 43/43 browser tests, 7/7 CI workflows (staging run 47328271782).
## P0 runtime integration
- Vendor Agent 3 203717ff644b6aa7afdf94530c4d6ce0dc29f9c8 certified consumer, scanner replay and historical runner; add suspension forwarding.
- New server-owned read-only status, candidate history, administrator replay endpoints. No mutation or admission. No arbitrary client file paths.
- Environment: NEPSE_CANONICAL_BUNDLE_ROOT (operator-mounted master-data root), NEPSE_CANONICAL_BUNDLE_MANIFEST (relative path), NEPSE_CANONICAL_BUNDLE_SHA256 (trusted manifest byte pin). Example manifest: evidence/staging_bundle_rel-2026-12-04a_2026-12-04a.json. Dataset digest is NOT the manifest byte pin.
- Replay also requires NEPSE_OPERATOR_KEYRING outside the master-data root, signed approval with exact bundle_id and dataset_sha256 (additional runtime binding; legacy request-only approvals remain blocked), NEPSE_HISTORICAL_REPLAY_INPUTS and NEPSE_HISTORICAL_REPLAY_INPUTS_SHA256. Pinned input object includes bundle_id, dataset_sha256, signals and suspension intervals; provenance remains an external qualification requirement.
- Positive replay path is not real-data qualified; requires authenticated inputs, correct approval binding and eligible rows. Current 04a has zero eligible.
- Test command from backend: python -m unittest discover -s tests -p test_canonical_runtime.py
- No real runtime deployment or payload transfer performed. 04a Git tree includes 3 certification payloads; 24 other payloads not committed at expected generation paths. Operator host data access required for actual mounting.
- Next: independent adversarial runtime review, candidate chart/UI wiring, producer P346/Agent6/7 payload integration, current daily ingestion, OCR/CA, acceptance matrix.
- Budget $0 additional spend; no production activation, no protected branch merges. CI for this new commit must be checked before acceptance.

## Runtime checkpoint result
- 4142828867abc5b6e3766b64a4342a0818abecac: 7/7 hosted workflows SUCCESS, backend 2906 tests (3 skipped), staging 43/43 browser tests, run 47330288164. All four runtime unit tests passed.
- Follow-up company hub replaces nonfunctional recursive controller, keeps actual profile and candidate chart separate, prevents stale symbol responses, uses correct financial contract, never substitutes LTP for missing open. Synthetic browser tests are now included in staging CI. Verify new head before acceptance.

## Packaged research data
- P346 source f3ef4208f2bc63b28dc9ddab003671373ffc6d98: vendored exact window CSV, restriction matrix, validation JSON; SHA-256 pins independently recomputed and matched handoff. Market-wide only; full broker-symbol archive remains external. 2Y participation is 99.8502%, not normalized. Inactive lists can be truncated by producer, missing counts preserved. No score or identity clearance.
- Agent8 8889ca95319b1226aeca6d69badb1fb07c2cbddd: packaged exact D04 lifecycle_unverified_history payload (8467 rows, 77 symbols, NABIL/ADBL 112 each) and exact original 04a manifest; both byte digests independently recomputed. This is ONE payload subset of 27, not a full generation or new admission. Explicit operator configuration supersedes package; incomplete explicit config fails closed. Other payloads unavailable unless mounted.
- Remaining: full 159442 Agent6 population (non-session bars need calendar handling), P346 per-symbol archive, latest sessions, immutable unified generation, independent acceptance. CI for new head pending.
