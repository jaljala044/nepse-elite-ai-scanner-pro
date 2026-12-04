# Agent 10 — P0 Runtime Security Audit (2026-12-04)

**Target:** `nepse-elite-ai-scanner-pro` Agent 9 PR #566 —
verified successor **`bd7eb79264f3123382c0cd566da11702345c8ccd`**
(base `770fb311` runtime activation/rollback + `bd7eb792` Agent-8
schema contracts; superset of originally referenced `263bcf79`).
**Scope:** `POST /v1/research/consumer/import`,
`GET /v1/research/consumer/status`,
`POST /v1/research/consumer/activate`,
`POST /v1/research/consumer/rollback` and their call chain
(`canonical_history_consumer`, `storage`, `runtime_generation`,
`research_trust`).
**Method:** independent static + executable audit; synthetic
fixtures only; no real bundles, keys or data.
**Regression suite:** `backend/tests/test_agent10_runtime_security_audit.py`
(14 tests — defect demonstrations + positive controls; all pass at
audited head).

## Verdict

**The audited head cannot start.** `backend/app/main.py` fails at
import time; all four consumer endpoints are unreachable. Runtime
security properties are UNVERIFIED at this commit. Findings below
are live defects plus latent defects that surface on naive repair.

## Severity-ranked findings

### D1 — CRITICAL — service fails to boot (all endpoints dead)
`main.py:31` imports `consume_release_bundle`,
`GenerationEligibilityError`, `GenerationIntegrityError` from
`app.canonical_history_consumer` — **none exist anywhere in the
repo** (repo-wide grep at `bd7eb792`). CI run `47384458323`
independently confirms: 25+ test modules ERROR with this
ImportError on the merge ref.
Repro: `cd backend && python3 -c "import app.main"`.

### D2 — HIGH (latent) — operator authentication is not implemented
All three mutating endpoints call
`from .research_trust import verify_operator_token` — the symbol
is absent from `research_trust.py` and the entire backend. After a
naive D1 fix every call 500s; there is no token format, keyring
binding, expiry or scope check anywhere. Status endpoint has no
auth parameter at all.

### D3 — MEDIUM — status endpoint unauthenticated
`GET /v1/research/consumer/status` returns generation-manifest
status detail, DB import counts and latest-import timestamps with
no credential. Inconsistent with the stated operator-auth model.

### D4 — MEDIUM — arbitrary `bundle_dir` (unauthorized bundle
location / path traversal surface)
`Path(request.bundle_dir).expanduser().resolve()` accepts any
process-readable directory; no allowlist or repo confinement.
Payload-level traversal inside bundles IS rejected, but the
bundle *location* trust boundary is absent.

### D5 — MEDIUM — persistence stores placeholders, not records
`persist_generation()` (successor version) writes one zeroed
OHLCV row per record keyed by `security_id`, with
`trading_date = datetime.now().date()` — submitted values and
dates are discarded. Executable proof:
`test_defect_persist_generation_stores_no_real_records`. Import
would report `records: N` while persisting nothing real.

### D6 — MEDIUM — approval not bound to bundle identity (replay)
`verify_release_gate_approval` never reconciles the signed
`request_sha256` with the bundle's `dataset_sha256`/`release_id`/
`generation_id`. Executable proof:
`test_defect_approval_not_bound_to_bundle` — one signed approval
admits two different bundles (cross-release replay).

### D7 — MEDIUM — activation mutates live DATA without re-verification
`activate_generation(release_id, generation_id)` reads
`generation_ohlcv` and merges rows into the module-global `DATA`
dict — the same store served by the research API — with **no**
integrity, approval, eligibility or geometry re-check. Proven:
`test_defect_activate_merges_unverified_rows_into_data` injects a
zero-OHLCV, year-2099 row straight into DATA. Since D5 means only
placeholder rows exist today, the blast radius is currently a
bogus `__GENERATION_PAYLOAD__`/symbol-keyed zero row — but the
moment D5 is "fixed" without binding, unverified rows flow live.
The "research-only, separate from certified" comment is inaccurate:
DATA is the app's primary serving store.

### D8 — MEDIUM — rollback deletes rows it did not add (data loss)
`rollback_generation` removes every DATA row matching
(symbol, trading_date) for the generation's keys — DATA rows carry
no generation provenance, so pre-existing legitimate rows sharing
a symbol+date are deleted too. Proven:
`test_defect_rollback_deletes_rows_it_did_not_add` — a CSV-imported
row is destroyed by rolling back an unrelated generation. Two
generations sharing symbol+date also cannot be distinguished.

### D9 — LOW — exception detail disclosure
`Import failed: {exc}`, `Persistence failed: {exc}`,
`Activation failed: {exc}`, `Rollback failed: {exc}` return raw
exception text to callers.

### D10 — LOW — `decision_cutoff` optional at import endpoint
`GenerationImportRequest.decision_cutoff` defaults to `None`;
downstream `load_certified_ohlcv_bars` requires one, but the
import path's PIT contract is undefined while
`consume_release_bundle` is missing.

## Positive controls that DO hold (bundle layer)

Re-verified at `bd7eb792`: payload sha256 + dataset-digest
recompute, path-traversal/symlink-escape rejection,
undeclared-payload rejection, certification-ledger sha binding,
per-dimension VERIFIED gating, `RAW_UNADJUSTED`-only basis,
`available_at <= decision_cutoff` PIT enforcement,
geometry/volume validation, duplicate-key rejection,
unsigned/forged/missing approval rejection, in-repo keyring
refusal, revocation semantics, `production_promotion_allowed=false`.
Restricted CA clearance is a per-record certification dimension —
no code path admits CA-unverified bars.

## Coverage map (tasks 1–14)

| # | Item | Result |
|---|---|---|
| 1 | Operator auth | FAIL — verifier absent (D2) |
| 2 | Missing/invalid creds | UNTESTABLE — service dead (D1) |
| 3 | Path traversal / bundle location | DEFECT — arbitrary dir (D4); in-bundle traversal rejected |
| 4 | Forged manifests/payload hashes | HOLD — sha256 + dataset digest enforced |
| 5 | Unsigned approval artifacts | HOLD — rejected |
| 6 | Replayed/duplicate imports | DEFECT — approval replay gap (D6); OHLCV dup keys rejected; endpoint idempotency untestable (D1) |
| 7 | Research-only isolation | PARTIAL — flags enforced, but activate writes into live DATA (D7) |
| 8 | Future-dated PIT bypass | HOLD in bundle layer (`available_at<=cutoff`); activate path has NO date check (D7) |
| 9 | Restricted CA into pipelines | HOLD in bundle layer (`ca_clearance` dimension VERIFIED required) |
| 10 | Production activation | DEFECT — activate/rollback endpoints exist, unauthenticated-in-practice (D2), merge unverified rows (D7), over-delete on rollback (D8) |
| 11 | Dependency/secret exposure | PARTIAL — deps pinned (requirements-lock); no secrets in diff; error leak (D9) |
| 12 | Adversarial suite | DELIVERED — 14 tests pass at head |
| 13 | Severity findings | THIS DOCUMENT |
| 14 | Handoff | Agent 9 (remediation), Agent 11 (acceptance) |

## Reproduction

```
cd backend
python3 -c "import app.main"           # D1 ImportError
python3 -c "from app import research_trust as r; \
  print(hasattr(r,'verify_operator_token'))"   # D2 -> False
python3 -m unittest tests.test_agent10_runtime_security_audit -v
```

## Handoff

- **Agent 9** owns remediation: supply `consume_release_bundle` +
  error types (or remove endpoints), implement real
  `verify_operator_token`, confine `bundle_dir`, persist actual
  OHLCV or fail, bind approval to bundle identity, gate
  activate/rollback behind verified generation state + provenance
  tracking (tag DATA rows with release/generation; rollback only
  removes tagged rows), require `decision_cutoff`, validate
  geometry/dates at activation, redact exceptions, authenticate
  or minimize status.
- **Agent 11**: independent qualification — audit was read-only;
  no runtime mutated, no real approvals created.
- master-data CA freeze `caf43aae` untouched.
