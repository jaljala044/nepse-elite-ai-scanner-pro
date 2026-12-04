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
