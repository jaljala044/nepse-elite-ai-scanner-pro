# Agent 1 A01–A50 execution register — 2026-12-16

Successor snapshot. The 2026-12-07 register remains unchanged. Original task IDs and the 435-item denominator are preserved. Statuses below are evidence-based; queued workflows and pending independent reviews are not passes.

## Integration evidence

- PR #601 merged at `4b4d840f3ca2dd26356d5dd4f221c9c7c4b48cbc`.
- PR #657 merged into the existing Agent 9 integration branch at `a5d8893a18e8ccda1dc12be3727255f85299685f`; all five implementation commits remain in its ancestry. PR #657 exact head `e1ceb634f8e741c205418f7e3cddd63fe2610178`: four hosted workflows succeeded; backend Linux job ran 3,421 tests; browser 57/57; staging jobs 8/8. Agent 7 retrospective acceptance has been requested and is not yet recorded.
- Successor PR #670 branch `agent1/612-followup-browser-contracts`, base `a5d8893a18e8ccda1dc12be3727255f85299685f`, implementation snapshot head `cc6514a6b97783c10df2184693c2221e94183344` before the register/review follow-ups. Exact-head push, PR, backend and staging workflows are queued. An earlier push attempt exposed two test defects; the intraday credential assertion was removed after identifying Agent 6 PR #583 as the owner of both chart consumers; the company-profile timestamp defect was corrected.. The current head has not yet passed hosted CI.
- Source/public-build Git blob parity was verified for `app.js`, `stock-details.js`, `scanner.js`, `live.js`, `chart.js`, and `financial-dashboard.js` on the successor branch.
- PR #614 remains Agent 2's backend ownership. PR #619 notification/security work remains outside Agent 1 scope. No authentication bypass, backend, notification, storage or producer changes were made.

## Original A01–A50

| ID | Status | Current evidence / remaining requirement |
|---|---|---|
| A01 | PASS | PR #599/#600/#601 baselines and current integration retrieved. |
| A02 | PASS | Agent 9 integration ancestry reconciled; PR #657 successor is based on its merge commit. |
| A03 | PASS | Prior corrective ancestry preserved; PR #657's five commits preserved in merge ancestry. |
| A04 | PARTIAL | Combined compatibility still depends on Agent 6 RB01–RB08 and exact-head qualification. |
| A05 | PASS | Original exact-head workflow logs were retrieved and classified. |
| A06 | PASS | Corrected legacy release-status assertion previously qualified. |
| A07 | PASS | Original twelve release-status/readiness regressions previously qualified. |
| A08 | DEPENDENCY | Agent 6 owns RB01–RB08 typed-readback integration. |
| A09 | PARTIAL | Legacy readiness date semantics still require full qualification. |
| A10 | PASS | Latest observed/loaded/eligible/admitted semantics and response regressions previously qualified. |
| A11 | PASS | Physical candidate membership intersection previously qualified. |
| A12 | PASS | Unsupported generic history-count fallback removed and qualified. |
| A13 | PASS | Invalid readiness population counts rejected and qualified. |
| A14 | PASS | `trade_date` / `trading_date` compatibility qualified. |
| A15 | PASS | Physical malformed DuckDB date-schema fixtures qualified. |
| A16 | PASS | Missing active-generation history remains fail-closed. |
| A17 | PARTIAL | Metadata rollback tested; readiness-specific physical rollback acceptance still pending. |
| A18 | PASS | Real failing-connection sanitization previously qualified. |
| A19 | PASS | Historical-reader direct execution/discovery equivalence committed and included in later backend qualification. |
| A20 | PASS | Canonical-history direct execution/discovery equivalence committed and included in later backend qualification. |
| A21 | PASS | Multiple suite-order qualification committed and included in later backend qualification. |
| A22 | PARTIAL | Environment/database isolation coverage exists; full concurrent physical byte-preservation qualification remains pending. |
| A23 | PASS | Environment restoration success/failure regression previously qualified. |
| A24 | PASS | Adversarial late-publication exclusion tests qualified. |
| A25 | PASS | Cold-reload PIT enforcement qualified. |
| A26 | PASS | Rollback/reactivation look-ahead exclusion qualified. |
| A27 | PASS | Exact cutoff and timezone boundary tests qualified. |
| A28 | PARTIAL | Concurrent certification isolation exists; readiness-specific restricted-row isolation still requires physical acceptance. |
| A29 | DEPENDENCY | Agent 6 RB01 typed-readback receipt implementation. |
| A30 | DEPENDENCY | Agent 6 RB02–RB03 release/generation identity checks. |
| A31 | DEPENDENCY | Agent 6 RB04–RB05 bundle/row-count checks. |
| A32 | DEPENDENCY | Agent 6 RB06–RB07 digest and readback verification. |
| A33 | DEPENDENCY | Agent 6 RB08 authenticated receipt exposure. |
| A34 | IMPLEMENTED_PENDING_INTEGRATION | Agent 1 consumer contract tests for idempotent import/receipt are committed in existing PR #593 (`test_generation_consumer_api.py`); exact integration acceptance remains pending. Do not duplicate. |
| A35 | IMPLEMENTED_PENDING_INTEGRATION | Agent 1 failed-readback transaction rollback regression is committed in existing PR #593 (`test_generation_consumer_api.py` and `test_generation_import_level5_contract.py`); integration acceptance remains pending. Do not duplicate. |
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
| FE17 authenticated chart requests | DEPENDENCY | Agent 6 PR #583 owns the generation-bound candidate-history/main-chart consumers; Agent 2 owns the authenticated backend contract. Authenticated success/expired/revoked staging verification remains pending. |
| FE18 six tabs | IMPLEMENTED_PENDING_CI | Accessible exclusive selection and keyboard navigation regression covers all six tabs. |
| FE19 four horizons | IMPLEMENTED_PENDING_CI | T+2, swing, positional and investment actions render independently; cross-horizon fallback removed. |
| FE20 stale/upstream errors | IMPLEMENTED_PENDING_CI | Source timestamp age, stale quote state, missing timestamp and HTTP upstream failure are distinguished. |
| FE21 forming sector records | IMPLEMENTED_PENDING_CI | `intraday_forming` rows are labelled FORMING; current-session return is withheld. |
| FE22 financial availability/units/provenance | PARTIAL | Missing-vs-zero counts merged in #657. PR #670 adds reporting period, unit-status/hint (unverified and not applied), figures basis, large-number formatting and provenance display; backend source mapping remains Agent 2. |
| FE23 floorsheet evidence | IMPLEMENTED_PENDING_CI | Verified zero, partial/rejected/truncated, malformed and unavailable states are distinguished. |
| FE24 dashboard freshness | IMPLEMENTED_PENDING_CI | Live source timestamp freshness is separate from decision session and payload assembly time; unknown remains unknown. |
| FE25 browser regressions | IMPLEMENTED_PENDING_CI | Deterministic tests added for auth states, tabs, horizons, quote freshness, forming sectors, floorsheet and source/build parity. Hosted browser qualification pending. |

## Outstanding dependencies and controls

- Agent 9: explicit independent acceptance of the effective PR #610/#615 authentication baseline remains a prerequisite in issue #612.
- Agent 2: trusted-proxy staging evidence for FE16/FE17 and backend financial/corporate-action contracts.
- Agent 6: RB01–RB08 typed readback.
- Agent 7: independent acceptance of PR #657 and PR #670.
- No merge/deployment authorization is inferred from CI or mergeability.
- Production HOLD; AI/BUY disabled; canonical admissions unchanged/zero; additional expenditure $0.
