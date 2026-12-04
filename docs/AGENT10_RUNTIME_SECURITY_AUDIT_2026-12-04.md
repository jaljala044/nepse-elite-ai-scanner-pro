# Agent 10 — P0 Runtime Security Audit (2026-12-04)

**Target:** `nepse-elite-ai-scanner-pro` Agent 9 PR #566 @
`263bcf79b9ec9ae7cf90e05e6d3728a08db848e6`
("T01: Historical consumer runtime integration")
**Scope:** `POST /v1/research/consumer/import`,
`GET /v1/research/consumer/status` and their call chain
(`canonical_history_consumer`, `storage.persist_generation`,
`runtime_generation`, `research_trust`).
**Method:** independent static + executable audit; synthetic
fixtures only; no real bundles, keys or data.
**Regression suite:** `backend/tests/test_agent10_runtime_security_audit.py`
(11 tests — defect demonstrations + positive controls).

## Verdict

**The audited head cannot start.** `backend/app/main.py` fails at
import time; both endpoints are unreachable. All runtime-layer
security properties are therefore UNVERIFIED at this commit —
the findings below are the defects that would remain (or appear)
once the import is repaired, plus one live bundle-layer replay
gap.

## Severity-ranked findings

### D1 — CRITICAL — service fails to boot (both endpoints dead)
`main.py:31` imports `consume_release_bundle`,
`GenerationEligibilityError`, `GenerationIntegrityError` from
`app.canonical_history_consumer` — **none of these names exist
anywhere in the repository** (verified by repo-wide grep).
Repro:
```
cd backend && python3 -c "import app.main"
# ImportError: cannot import name 'consume_release_bundle'
```
Impact: every route in `main.py` is down, not just the two new
ones. Commit message claims the integration was performed; the
symbols were never added.

### D2 — HIGH (latent) — operator auth does not exist
`main.py:325` does `from .research_trust import
verify_operator_token` — the function is absent from
`research_trust.py` (97 lines, no such symbol) and from the whole
backend. Once D1 is fixed naively, every import call 500s at the
import statement — i.e. **no operator authentication is actually
implemented**. There is no token format, no keyring binding, no
scope check anywhere in the tree.
Repro: `python3 -c "from app import research_trust as r;
hasattr(r,'verify_operator_token')"` → `False`.

### D3 — MEDIUM — status endpoint unauthenticated
`GET /v1/research/consumer/status` takes no credentials and (per
source) returns `runtime_generation` detail (manifest path-derived
status strings), `database.generation_summary()` (import counts,
latest import timestamp) and policy flags. Low-sensitivity but
unnecessary unauthenticated operational disclosure; inconsistent
with the import endpoint's stated operator-auth requirement.

### D4 — MEDIUM — arbitrary bundle_dir (path traversal /
unauthorized bundle location)
`Path(request.bundle_dir).expanduser().resolve()` accepts ANY
absolute or `~`-relative directory readable by the process; no
allowlist, no confinement to a bundle root, no check that the
resolved path is a directory *before* use beyond `is_dir()`.
Combined with D2 (no auth), a remote caller could attempt imports
from arbitrary filesystem locations. Bundle-content verification
is strong, but the *location* trust boundary is absent — e.g.
`/etc`, other agents' workspaces, or attacker-planted trees are
all equally acceptable inputs.

### D5 — MEDIUM — persistence is a stub; import reports success
while storing nothing
`storage.persist_generation()` inserts exactly one row into
`generation_ohlcv` with `symbol='__GENERATION_PAYLOAD__'`, zeroed
OHLCV and `datetime.now().date()`; the validated `records` list is
only hashed, never written. Executable proof:
`test_defect_persist_generation_stores_no_records`. The endpoint
would return `"status":"imported","records":N` while the research
store gains nothing — a false-success audit trail.

### D6 — MEDIUM — approval not bound to bundle identity
(replay across releases)
`verify_release_gate_approval` validates signature, decision,
reviewer, revocation and expiry, but the signed payload's
`request_sha256` is only format-checked — it is never reconciled
with the bundle's `dataset_sha256`/`release_id`/`generation_id`.
Executable proof: `test_defect_approval_not_bound_to_bundle` —
the same signed approval admits two different bundles.
Consequence once reachable: an approval minted for release request
A authorizes bundle B (cross-release replay). This is a
consumer-layer defect independent of the endpoint outage.

### D7 — LOW — error detail disclosure
`raise HTTPException(500, f"Import failed: {exc}")` and
`f"Persistence failed: {exc}"` return raw exception text (paths,
DuckDB errors, OS errors) to the caller.

### D8 — LOW — optional decision_cutoff at the endpoint
`GenerationImportRequest.decision_cutoff` defaults to `None`.
The downstream `load_certified_ohlcv_bars` correctly *requires* a
cutoff, but the import wrapper's contract is undefined because
`consume_release_bundle` does not exist — the PIT guarantee for
imports cannot be verified at this head.

## Positive controls that DO hold (bundle layer)

Verified by the existing suite (33 tests) and re-verified here:
payload sha256 + dataset digest recompute, path-traversal and
symlink-escape rejection, undeclared-payload rejection,
certification-ledger sha binding, per-dimension VERIFIED gating,
`RAW_UNADJUSTED`-only price basis, `available_at <= decision_cutoff`
PIT enforcement, geometry/volume validation, duplicate-key
rejection, unsigned/forged/missing approval rejection, in-repo
keyring refusal, revocation-file semantics, and
`production_promotion_allowed=false` throughout.
Restricted corporate-action clearance is enforced as a
certification dimension (`ca_clearance` must be VERIFIED) — no
path for unresolved CA events into bars was found in code.

## Items 1–14 coverage map

| # | Item | Result |
|---|---|---|
| 1 | Operator auth | FAIL — verifier symbol absent (D2) |
| 2 | Missing/invalid creds | UNTESTABLE — endpoint dead (D1) |
| 3 | Path traversal / bundle location | DEFECT — arbitrary dir (D4); payload-level traversal IS rejected |
| 4 | Forged manifests/payload hashes | HOLD — sha256+dataset digest enforced |
| 5 | Unsigned approval artifacts | HOLD — `unsigned_approval`/`invalid_signature` reject |
| 6 | Replayed/duplicate imports | PARTIAL — approval replay gap (D6); duplicate OHLCV keys rejected; import idempotency UNTESTABLE (D1) |
| 7 | Research-only isolation | HOLD in code — `research_only`/`staging_only`/`production_activation=false` enforced; no production path found |
| 8 | Future-dated PIT bypass | HOLD in code — `available_at` must be tz-aware ≤ cutoff; cutoff requirement downstream, optional at endpoint (D8) |
| 9 | Restricted CA into pipelines | HOLD in code — `ca_clearance` dimension must be VERIFIED per record |
| 10 | Production activation | HOLD — no activation path; flags enforced false |
| 11 | Dependency/secret exposure | PARTIAL — no secrets in new code; error-detail leak (D7); deps unpinned-check deferred |
| 12 | Adversarial suite | DELIVERED — 11 tests, all pass at audited head |
| 13 | Severity-ranked findings | THIS DOCUMENT |
| 14 | Handoff | Agent 9 (remediation owner), Agent 11 (acceptance) |

## Reproduction commands

```
# D1 — service dead
git checkout 263bcf79 && cd backend
python3 -c "import app.main"          # ImportError

# D2 — auth missing
python3 -c "from app import research_trust as r; \
  print(hasattr(r,'verify_operator_token'))"   # False

# D5 — persistence stub
NEPSE_API_DATABASE=/tmp/audit.duckdb python3 - <<'PY'
from app import storage
storage.persist_generation({"records":[{"a":1}],
  "release_id":"r","generation_id":"g"})
import duckdb; c=duckdb.connect("/tmp/audit.duckdb")
print(c.execute("select * from generation_ohlcv").fetchall())
# -> [('__GENERATION_PAYLOAD__', ..., 0,0,0,0,0, ...)] only
PY

# D6 — approval replay (inside tests)
cd backend && python3 -m unittest \
  tests.test_agent10_runtime_security_audit -v
```

## Handoff

- **Agent 9** owns remediation: add `consume_release_bundle` (or
  wire the real consumer), implement `verify_operator_token`
  (keyring-bound, scope-limited), confine `bundle_dir` to an
  operator-configured root, persist actual records or fail,
  bind approval `request_sha256` to bundle identity, require
  `decision_cutoff`, redact exception details, authenticate or
  minimize status output.
- **Agent 11**: independent qualification — this audit is
  read-only; no runtime was mutated, no real approvals created.
- CA freeze `caf43aae` (master-data PR #89) untouched.
