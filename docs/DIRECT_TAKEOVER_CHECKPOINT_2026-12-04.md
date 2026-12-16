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

## Extended history — chart-only
- Source Agent6 commit 756f4b8001213f3f8de89c9f2e35d7589b85bbd4; identity Agent1 commit 05eeadeeb36497727d6e0147acbbd70f1e0b3fda. Exact original CSV split into 20 ordered fragments and calendar into nine; concatenate without newline insertion. Source pins in agent6_history_runtime.py. Raw per-symbol upstream files are not independently available here; provenance hashes bind producer claims only.
- Previous checkpoint 4aa0f0c3: all 7 workflows green, 2,909 backend tests executed; preceding 14d5f9f0 browser 49/49 passed.
- Preliminary full-row audit: 159442 original rows, 77 symbols; 151560 displayable, 3623 identity/listing, 236 calendar, 4023 invalid geometry/volume after prior filters. NABIL 1672 / ADBL 2629. These counts are assertions for CI, not certification. Explicit config still reads selected canonical bundle; no combining sources.
- Current identity snapshot, calendar and geometry do not certify historical lifecycle, suspensions, corporate actions, or PIT. No filling, scaling or correction. No source rows enter scanner or certified replay. Full canonical generation, external broker-symbol archive and owner staging deployment still pending.

## T17 candle consumer — restricted integration
- b7c894153f2f45849ad5b89f15aef3f018698b96: 7/7 CI workflows green, backend 2912 tests (3 skipped), browser 49/49. Full Agent6 display audit assertions passed.
- Source Agent7 035db3c1e2297026d9b27510aaaf693c1c2878bf. Exact current manifest SHA-256 19b0ed7e1959215621b5aa62d492eba48e766c9d463c2a1647778f360591a455 differs from T29's stale ea69bfd0... reference; use exact-head manifest, retain discrepancy for producer acceptance. Ledger checkpoint pin 6be957f5b7b41532cbeea2ab5b7c4f0f97b3f7e3616eedc81c5746da53f56cf2. Packaged 2026-11-27 yonepse_tail candle file and ledger, source Git blob identity verified; other 206 pairs require server-owned NEPSE_T17_EVIDENCE_ROOT pointing to producer evidence directory. No automatic download or promotion.
- Expose /v1/research/intraday/{symbol}, explicit session, interval and source. Verify paired hashes, ledger identity, current master, calendar, geometry, bucket boundaries and totals. Ambiguous timestamp buckets withheld; SESSION ties derived from 5m because producer hardcodes SESSION tie field zero. 1m unsupported. No filling or official-price claims.
- New head tests pending; no full producer archive validation or independent QA asserted.

- Frontend follow-up adds distinct historical intraday chart, source/session/interval controls, 1m explicit unavailability, stale-response abort and two browser cases against the real pinned archive endpoint. CI must verify this exact head.
