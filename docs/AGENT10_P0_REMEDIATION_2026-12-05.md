# Agent 10 — P0 security remediation + CA runtime (2026-12-05)

Branch `agent10/p0-runtime-security-audit`, rebased onto Agent 9
`bb9fc358` (PR #566 successor; D1 import defect fixed upstream).
Budget $0. `admitted_records=0`; production AI/BUY disabled.

## T01 — current-head reconciliation (bb9fc358)

ChatGPT's six findings re-checked against `bb9fc358`:

| Finding | Status at bb9fc358 |
|---|---|
| missing `verify_operator_token` | STILL OPEN → remediated here (T02) |
| unprotected generation status | STILL OPEN → remediated here (T02) |
| arbitrary bundle file paths | STILL OPEN → remediated here (T03) |
| raw exception disclosure | STILL OPEN → remediated here (T05) |
| research DATA contamination (D7) | STILL OPEN — Agent 9 owned (T09) |
| rollback ownership (D8) | STILL OPEN — Agent 9 owned (T09) |

Also fixed at this layer: import compared `status != "VERIFIED"` while
`inspect_release_bundle` returns `ADMITTED_FOR_RESEARCH` — every import
would have 422'd even with a valid bundle.

## T02 — authentication (D2/D3)

`app/research_trust.py` now provides `verify_operator_token` /
`issue_operator_token`: HMAC-SHA256 bearer tokens (`kid.payload.sig`)
over the existing operator keyring (`NEPSE_OPERATOR_KEYRING`,
`{"keys":[{key_id,key_hex}]}`, in-repo keyrings refused). Fail closed on
missing/malformed/unknown-signer/bad-signature/expired/wrong-scope/
unconfigured-keyring. Scopes: `consumer:import`, `consumer:status`,
`consumer:activate`, `consumer:rollback` (+`*` wildcard). Status
endpoint now requires `consumer:status`; all mutating endpoints require
their scope.

## T03 — bundle confinement (D4)

`resolve_confined_bundle_path`: candidate must resolve inside
`NEPSE_BUNDLE_ROOT` (required — unset fails closed), optional byte pin
`NEPSE_BUNDLE_SHA256`, symlink components and escapes rejected,
regular-file only. Relative candidates resolve under the root.

## T04 — approval↔bundle binding (D6)

`inspect_release_bundle` now requires the signed p166.v1 payload's
`bundle_id` + `dataset_sha256` to equal the envelope's — the same
contract `canonical_runtime._binding` already enforced. Cross-release
replay, wrong generation/dataset and scope mismatches reject with
`approval_bundle_binding_mismatch`. Revocation/expiry/forgery checks
unchanged. Synthetic test fixtures updated to carry binding fields.

## T05 — error disclosure (D9)

`_sanitized_http_error` returns `"<prefix>: <ExceptionType>"` only;
`_sanitize_reasons` redacts absolute paths/home dirs from consumer
reasons (cap 20, 200 chars). No stack traces, paths or credentials in
responses.

## T06 — PIT cutoffs (D10)

`decision_cutoff` is now **required** on import and activate (422 when
missing). `storage.activate_generation` parses the cutoff and withholds
rows dated after it; invalid cutoffs block. Agent 2 UTC semantics
preserved (ISO-8601, tz-aware).

## T07 — quarantine registry test

`test_unconfigured_registry_blocks_verified_mark` passes locally and in
the full 2,929-test discover run at this head; the hosted failure was
env leakage (`NEPSE_QUARANTINE_*`). The test now scrubs those vars via
`patch.dict(clear=True)` — expected result unchanged (fail-closed
preserved), no production code touched. Coordinated note for Agent 3:
registry resolution itself is unchanged.

## T08 — security regression

`test_agent10_runtime_security_audit.py` rewritten: 38 acceptance tests
— endpoint-level auth (missing/invalid/expired/wrong-scope/
unconfigured-keyring), confinement (unconfigured root, absolute escape,
traversal, symlink within/escape, sha pin), sanitized errors, approval
binding, required cutoffs, PIT withholding, persistence audit-only
contract, plus the original positive controls. D7/D8 kept as
`expectedFailure` (Agent 9 provenance/isolation pending — T09).

## T09 — D5/D7/D8 status

- D5: Agent 8 typed tables exist; `persist_generation` remains
  audit-only (PROVISIONAL/PENDING_REVIEW, admitted_records=0, typed
  OHLCV empty until the typed loader lands). Verified, not re-implemented.
- D7/D8: still open at `bb9fc358` — activate merges generation rows into
  live `DATA` without provenance re-check; rollback deletes by
  symbol+date. Tracked as expectedFailure; Agent 9 owns the fix.

## T10 — PWA private-mode review (Agent 4 `d98413d7`)

Reviewed `_is_public_shell_asset` + `private_deployment_gate` diff:
exempts only GET/HEAD under `/terminal/` resolving to real files inside
`NEPSE_PUBLIC_FRONTEND`; `..` rejected, resolve+relative_to blocks
escapes/symlinks-out. API `/v1/*` still fully gated; private no-store
headers unchanged; shell assets carry no user data; SW scope is
`/terminal/` so `/v1` responses are never cached. **Verdict: acceptable**
— no auth weakening, no private-response leakage, no credential
exposure. Minor note: theoretical TOCTOU between `is_file()` and serve
is negligible for static assets.

## T11 — CA evidence (master-data `6feafccd`, Agent 4 `eaefd03a`)

Incremental clearance rerun: app-CA OCR complete (701 payloads),
PENDING_OCR eliminated; VERIFIED records 86→**155**, PARTIAL 333→464,
zero verified zeros, 0 effective-date mentions. NIMB acquirer direction
verified (NIBL absorbs Mega); ratio direction still
SINGLE_SOURCE_UNVERIFIED. KLBSL 66007 NEEDS_IMAGE_REVIEW; GMFIL
UNRESOLVED. Deliverables on PR #89.

## T12/T13 — CA runtime (`app/ca_runtime.py`)

Standalone read-only service: `event_history` (PIT-filtered),
`approval_status`, `adjustment_eligibility` (wraps
`corporate_action_policy` + approval/effective-date hardening),
`restriction_report` (default restricted → RAW_UNADJUSTED),
`correction_impact` (NOT_COMPUTABLE unless verified inputs),
`service_status` contract for Agents 3/6/8/9. 17 tests. Prices never
mutated; `adjustment_applied=False` everywhere.

## T14 — submission

This branch + PR #571 updated; master-data PR #89 @ `6feafccd`.
Exact-head CI verified below.
