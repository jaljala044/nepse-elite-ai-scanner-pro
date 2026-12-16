# Agent 1 A01–A50 execution register — 2026-12-16

Successor snapshot. The 2026-12-07 register remains unchanged. Original task IDs and the 435-item denominator are preserved. Statuses below are evidence-based; queued workflows and pending independent reviews are not passes.

## Integration evidence

- PR #601 merged at `4b4d840f3ca2dd26356d5dd4f221c9c7c4b48cbc`.
- PR #657 was squash-merged into the existing Agent 9 integration branch at `a5d8893a18e8ccda1dc12be3727255f85299685f`. Its reviewed source head was `e1ceb634f8e741c205418f7e3cddd63fe2610178`; the five individual commit objects are not retained as merge ancestors. The squash merge contains the accepted net change. At the reviewed PR head: four hosted workflows succeeded; backend Linux job ran 3,421 tests; browser 57/57; staging jobs 8/8. Agent 7 retrospective acceptance has been requested and is not yet recorded.
- PR #670 branch `agent1/612-followup-browser-contracts`, base `a5d8893a18e8ccda1dc12be3727255f85299685f`. The reviewed head `ee95681e9d295b64d277e94444ab60361d86be21` exposed actionable review defects; follow-up implementation now reaches `a58faff42219cba23d8c133c0ea3130a67ed1c28` and corrects floorsheet validation, evidence-backed verified-zero handling, strict timestamp validation, timestamp-bound freshness, explicit unavailable/degraded/served-stale quote-feed handling, a shared freshness renderer, financial timestamp mapping and service-worker cache invalidation. Exact-head CI must be rerun after these corrections. The base is materially divergent from current `main`; do not retarget or merge without Agent 9 integration reconciliation.
- Source/public-build Git blob parity was verified for `app.js`, `stock-details.js`, `scanner.js`, `live.js`, `chart.js`, and `financial-dashboard.js` on the successor branch.
- PR #614 remains Agent 2's backend ownership. PR #619 notification/security work remains outside Agent 1 scope. No authentication bypass, backend, notification, storage or producer changes were made.

## Original A01–A50

| ID | Status | Current evidence / remaining requirement |
|---|---|---|
| A01 | PASS | PR #599/#600/#601 baselines and current integration retrieved. |
| A02 | PASS | Agent 9 integration ancestry reconciled; PR #657 successor is based on its merge commit. |
| A03 | PASS | PR #657 squash merge verified at `a5d8893a`; reviewed PR head `e1ceb634` and its exact-head qualification are the evidence basis. Individual commit ancestry was not retained by squash merge. |
| A04 | PARTIAL | Combined compatibility still depends on Agent 6 RB01–RB08 and exact-head qualification. |
| A05 | PASS | Original exact-head workflow logs were retrieved and classified; run IDs and hashes: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md). |
| A06 | PASS | Corrected legacy release-status assertion previously qualified; commit: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md). |
| A07 | PASS | Original twelve release-status/readiness regressions previously qualified; evidence: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md). |
| A08 | DEPENDENCY | Agent 6 owns RB01–RB08 typed-readback integration. |
| A09 | IMPLEMENTED_PENDING_INTEGRATION | PR #685 exact head `28518ceb91e0ae09e8c9df5022430ed5cd80d4a5` separates loaded/observed dates from explicitly eligible sessions and prevents legacy upload dates from implying eligibility; physical DuckDB regressions added. Exact-head PR workflows passed: backend contract 49785027025, backend suite 49785027051, integrated evidence audit 49785027006, Docker persistence 49785026952, frontend 49785026992, staging 49785027183 (8/8). Agent 7/9 integration acceptance pending. |
| A10 | PASS | Latest observed/loaded/eligible/admitted semantics and response regressions previously qualified; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A11 | PASS | Physical candidate membership intersection previously qualified; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A12 | PASS | Unsupported generic history-count fallback removed and qualified; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A13 | PASS | Invalid readiness population counts rejected and qualified; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A14 | PASS | `trade_date` / `trading_date` compatibility qualified; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A15 | PASS | Physical malformed DuckDB date-schema fixtures qualified; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A16 | PASS | Missing active-generation history remains fail-closed; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A17 | IMPLEMENTED_PENDING_INTEGRATION | PR #685 exact head `28518ceb91e0ae09e8c9df5022430ed5cd80d4a5` selects the most recently activated generation and tests rollback to the prior active generation without legacy fallback. Exact-head backend/evidence/persistence/staging workflows passed (runs 49785027025, 49785027051, 49785027006, 49785026952, 49785027183). Agent 7/9 integration acceptance pending. |
| A18 | PASS | Real failing-connection sanitization previously qualified; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A19 | PASS | Historical-reader direct execution/discovery equivalence committed and included in later backend qualification; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A20 | PASS | Canonical-history direct execution/discovery equivalence committed and included in later backend qualification; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A21 | PASS | Multiple suite-order qualification committed and included in later backend qualification; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A22 | IMPLEMENTED_PENDING_INTEGRATION | PR #685 exact head `28518ceb91e0ae09e8c9df5022430ed5cd80d4a5` adds concurrent read-only DuckDB reads with before/after SHA-256 preservation and environment restoration. Exact-head backend/evidence/persistence/staging workflows passed (runs 49785027025, 49785027051, 49785027006, 49785026952, 49785027183). Agent 7/9 integration acceptance pending. |
| A23 | PARTIAL | Environment restoration success/failure regression previously qualified; the additional cross-suite test recorded as pending in the [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) remains open. |
| A24 | PASS | Adversarial late-publication exclusion tests qualified; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A25 | PASS | Cold-reload PIT enforcement qualified; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A26 | PASS | Rollback/reactivation look-ahead exclusion qualified; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A27 | PASS | Exact cutoff and timezone boundary tests qualified; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A28 | IMPLEMENTED_PENDING_INTEGRATION | PR #685 exact head `28518ceb91e9d295b64d277e94444ab60361d86be21` excludes blocked/restricted rows from eligible candidate history and latest eligible session; physical fixtures include a restricted-only symbol. Exact-head backend/evidence/persistence/staging workflows passed (runs 49785027025, 49785027051, 49785027006, 49785026952, 49785027183). Agent 7/9 integration acceptance pending; historical reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md). |
| A29 | DEPENDENCY | Agent 6 RB01 typed-readback receipt implementation; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A30 | DEPENDENCY | Agent 6 RB02–RB03 release/generation identity checks; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A31 | DEPENDENCY | Agent 6 RB04–RB05 bundle/row-count checks; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A32 | DEPENDENCY | Agent 6 RB06–RB07 digest and readback verification; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A33 | DEPENDENCY | Agent 6 RB08 authenticated receipt exposure; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A34 | IMPLEMENTED_PENDING_INTEGRATION | Agent 1 consumer contract tests for idempotent import/receipt are committed in existing PR #593 (`test_generation_consumer_api.py`); exact integration acceptance remains pending. Do not duplicate; historical commit/run reference: [2026-12-07 evidence register](A01_A50_execution_register_2026-12-07.md) |
| A35 | IMPLEMENTED_PENDING_INTEGRATION | Verified in PR #593 head `565cae8eae28c452d95fee2493a028a6443b8236`: `test_failed_typed_readback_rolls_back_import` patches `_typed_generation_readback` to raise, then asserts both `generation_imports` and `gen_historical_ohlcv` are empty after the failed import; `persist_generation` executes ROLLBACK on the readback exception. Exact-head CI after the base refresh and Agent 9/11 integration acceptance remain pending; no duplicate test or storage implementation created. |
| A36 | IMPLEMENTED_PENDING_INTEGRATION | PR #593 consumer tests assert `admitted_records=0` and `production_activation=false`; combined exact-head qualification remains pending. Do not duplicate. |
| A37 | PARTIAL | PR #657 CodeRabbit review had no actionable inline threads; PR #670 review is pending. |
| A38 | PARTIAL | Historical 277-thread classification remains incomplete. |
| A39 | PARTIAL | Prior corrections are committed; residual assigned-finding audit remains incomplete. |
| A40 | PARTIAL | New adversarial frontend regressions are committed in PR #670; exact-head CI is queued. |
| A41 | PARTIAL | INT-001 baseline reconciled; complete evidence crosswalk still pending. |
| A42 | DEPENDENCY | INT-002 typed-readback requirements RB01–RB08 belong to Agent 6. |
| A43 | PARTIAL | INT-004 readiness rollback acceptance remains pending. |
| A44 | OPEN | INT-005 corporate-action consumer qualification remains outstanding; do not duplicate Agent 2 producer/authentication work. |
| A45 | OPEN | Original 435-item register reconciliation remains with central owner; denominator unchanged. |
| A46 | PASS | Agent 2 PR #601 merged at the verified integration commit above. |
| A47 | PASS | Existing market-schedule correction is in the integration ancestry. |
| A48 | PENDING | PR #670 exact-head hosted CI is queued; no pass claimed. |
| A49 | PARTIAL | PR #657 handoff exists; PR #670 qualified patch handoff awaits CI and Agent 7 review. |
| A50 | PENDING | Agent 7 independent acceptance has been requested; no acceptance receipt yet. |

## Issue #612 FE16–FE25 crosswalk

| Requirement | Status | Evidence / blocker |
|---|---|---|
| FE16 NABIL candidate-history 401 | BLOCKED | Agent 2 owns authenticated route/proxy contract; actual NABIL success requires Agent 9 acceptance and trusted-proxy staging evidence. No Agent 1 auth bypass or forged identity headers. |
| FE17 authenticated chart requests | DEPENDENCY | Agent 6 PR #583 owns generation-bound chart consumers. The client currently collapses HTTP 401/403/timeout into `transport_error` and its tests do not cover expired/revoked sessions; Agent 6 was asked to classify safe errors and add source/public-build regressions. Agent 2 proxy CI must also include the new `/v1/research/historical/{symbol}` route (not only the superseded candidate-history/daily/intraday routes). Integration and staging verification pending. |
| FE18 six tabs | IMPLEMENTED_PENDING_CI | Accessible exclusive selection and keyboard navigation regression covers all six tabs. |
| FE19 four horizons | IMPLEMENTED_PENDING_CI | T+2, swing, positional and investment actions render independently; cross-horizon fallback removed. |
| FE20 stale/upstream errors | PARTIAL | Frontend handles a metadata-only `live` envelope (`status`, `served_stale`, `degraded`, `reason`) separately from HTTP request failure and age aggregates. Current API omits that envelope and `freshness.observed_at_utc`, so source/freshness remains UNKNOWN rather than inferring success from assembly time. Agent 2 producer contract is required. |
| FE21 forming sector records | IMPLEMENTED_PENDING_CI | `intraday_forming` rows are labelled FORMING; current-session return is withheld. |
| FE22 financial availability/units/provenance | PARTIAL | Missing-vs-zero counts merged in #657. PR #670 adds reporting period, unit-status/hint (unverified and not applied), figures basis, large-number formatting and provenance display; backend source mapping remains Agent 2. |
| FE23 floorsheet evidence | PARTIAL | Verified zero now requires `status=no_contracts`, zero symbol trades, complete source-market trade count, accepted count equality, and zero rejected rows; partial/rejected/truncated and unavailable states remain distinct. Source and public-build behavior tests now run separately; exact-head CI and producer-contract qualification pending. |
| FE24 dashboard freshness | PARTIAL | Decision session, payload assembly time and freshness-observation time are separate. Cached freshness metrics without a valid observation timestamp remain UNKNOWN. Producer observation timestamp and exact-head CI pending. |
| FE25 browser regressions | IMPLEMENTED_PENDING_CI | Deterministic tests cover tabs, horizons, quote timestamp validity, freshness observation, forming sectors, floorsheet and source/build parity. Authentication outcomes are not asserted by these tests; hosted browser qualification pending. |

## Outstanding dependencies and controls

- Agent 9: explicit independent acceptance of the effective PR #610/#615 authentication baseline remains a prerequisite in issue #612.
- Agent 2: trusted-proxy staging evidence for FE16/FE17 and backend financial/corporate-action contracts.
- Agent 6: RB01–RB08 typed readback.
- Agent 7: independent acceptance of PR #657 and PR #670.
- No merge/deployment authorization is inferred from CI or mergeability.
- Production HOLD; AI/BUY disabled; canonical admissions unchanged/zero; additional expenditure $0.
