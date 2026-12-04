# Agent 2 — P0 Financial Runtime Integrity Audit

Date: 2026-12-04 · Branch: `agent2/p0-financial-runtime-audit`
Baseline runtime: Agent 9 `8156ef95` (last-good, app imports).
Current runtime audited: Agent 9 `bd7eb792`.
Scope: read-only audit. No changes to `main.py`, shared storage, or
Agent 9's implementation. `admitted=0`, `production_eligible=false`,
BUY DISABLED, AI DISABLED, $0.

## T01 — Financial API contract validation (baseline 8156ef95, live TestClient)

| Check | Result |
|---|---|
| Symbol coverage | **260 symbols** via `/v1/research/financial-symbols` (200) |
| EBL revenue_growth | **0.111535** exact, via `/financial-overview` |
 | (valuation metrics) |
| Provenance | `published_dates`, `fetched_at`, `available_at`,
  `source_sha256`, `source_payload_sha256`, `fetch_id`,
  `parser_version`, `finality_status`, `source_validation_status`,
  `manifest_verification.record_export` SHA-256 — all present |
| Missing values | ZZZZ → `no_fundamental_observation_record` /
  `no_valuation_record`; no symbol → `symbol_required`; NABIL
  `revenue_growth` → unavailable with reason; every `unavailable`
  entry carries a machine-readable reason string |
| Periods | Quarterly keys (`"Nth Quarter YYYY/YYZ"`); annual-report
  OCR rejected upstream (no certified period) — no annual figure
  can surface as a quarterly observation |
| Confidence/eligibility | `research_only=true`,
  `production_eligible=false`, `action=RESEARCH_REVIEW_ONLY` on
  every payload; `manifest_verification.all_consumed_verified` |
| KRBL | served with
  `security_identity_status=identity_not_listing_eligible` —
  withheld downstream, never promoted |
| Quarantine surface | EBL: 31 quarantined metrics / 5 prior
  conflicts counted and labelled; dataset totals 3,543 metrics /
  67 symbols / 37 conflicts — counts only, never values |

### FINDING A-1 (informational): `/v1/research/financial-evidence` env binding
The endpoint resolves `evidence_store._database_path(None)` →
`NEPSE_EVIDENCE_DATABASE` (default `backend/data/evidence.duckdb`) —
the **runtime trading evidence catalog**, not the committed
`fundamentals_store.duckdb`. In the default deployment it returns
`422 store_not_found` — fail-closed, no data leak, but the endpoint
serves nothing unless the env var is explicitly pointed at the
fundamentals store (which must then sit adjacent to
`artifact_manifest_f01.json`). Dashboard endpoints
(`/financial-symbols`, `/financial-overview`) are unaffected — they
read committed artifacts directly. Recommend Agent 9/11 decide
whether the endpoint should default to the committed store path;
changing `main.py` is outside this audit's mandate.

## T02 — Adversarial PIT testing

Module-level (immune to HTTP import defects); 14 new tests in
`backend/tests/test_financial_runtime_audit.py`, all PASS:

- **Future-dated observations:** synthetic `available_at=2030` row
  never served at any past as_of.
- **Exact boundary:** `available_at == as_of` IS served (`<=`
  semantics, inclusive) — verified.
- **Missing timestamps:** `available_at NULL` rows never served at
  any as_of — fail-closed.
- **Timezone inconsistencies:** `Z`, `+05:30`, `-05:00`, naive
  date, and naive datetime all normalize correctly; naive treated
  as UTC (documented).
- **Revised statements:** restated record invisible before its own
  `available_at`; no "latest wins" shortcut.
- **Historical as-of:** `as_of=2020` → 0 records on real store;
  per-query re-verification means no cached result leaks across
  PIT boundaries (early=0 / late=2 on same instance).
- **Cache refresh:** store mutation after a successful query fails
  the next query (`store_hash_mismatch`) — covered by existing
  suite and re-verified.
- **Generation activation/rollback:** BLOCKED on current head —
  see FINDING A-2. On baseline the endpoints do not exist yet;
  module inspection shows generation tables live in the runtime
  DuckDB (`generation_imports`/`generation_ohlcv`), disjoint from
  `fundamentals_store.duckdb`.

## T03 — Financial isolation

- `persist_generation`/`activate_generation`/`rollback_generation`
  write only to `app.database` runtime tables and in-memory `DATA`
  — **no code path writes `fundamentals_store.duckdb` or
  `normalized_evidence_records` in the fundamentals store**.
- The financial service opens the store `read_only` and re-hashes
  bytes per query — any external write invalidates the manifest
  binding and fails closed.
- All 37 quarantined conflicts remain quarantined (test-asserted);
  no artificial neutral scores; no unauthorized promotion;
  `production_eligible=false` enforced at every layer.

## FINDING A-2 (CRITICAL, independently confirmed): agent9 head app ImportError

At `bd7eb792` (and since `263bcf79`, already flagged QA-A9-04 by
Agent L6): `backend/app/main.py:31` imports
`consume_release_bundle`, `GenerationEligibilityError`,
`GenerationIntegrityError` from `app.canonical_history_consumer` —
**none of these names exist in that module** (count=0). The
commit `770fb311` replaced the consumer with
`canonical_runtime`/`runtime_generation` without updating the
import. Result: `from app.main import app` raises ImportError →
**the entire FastAPI application fails to start — every endpoint,
including all financial routes, is down** on the current agent9
head. The financial modules themselves (`financial_dashboard`,
`financial_data_service`) import and serve correctly — verified:
260 symbols, EBL revenue_growth=0.111535 at `bd7eb792` via direct
module calls.

Reproduction:
```
cd backend && PYTHONPATH="<nepse-smc-data>" python3 -c \
  "from app.main import app"
# ImportError: cannot import name 'consume_release_bundle'
```

This is Agent 9's defect to fix (main.py is outside my mandate);
financial data integrity is unaffected — the store, manifest,
service and dashboard modules are all intact and hash-verified.

## T04 — Incremental financial evidence

- Register `done=658`; consumed 3 new in-scope docs (HLBSL FY2019-20,
  KBL FY2022-23, MBL FY2024-25 annual reports): 1 extracted / 2
  no_metrics; **0 certified periods → 0 priors, 0 observations**.
- Artifact: **649 capture_ids** (430/178/41). Manifest rehashed,
  19/19 verified. No repeated capture IDs.

## T05 — Regression package

- `backend/tests/test_financial_runtime_audit.py` — 14 tests, all
  PASS on agent2 branch @ audit head; runnable against any runtime
  checkout (module-level, no main.py dependency).
- Baseline verified at `8156ef95` via live TestClient (T01 table).
- Retest against Agent 9's corrected runtime when the ImportError
  is resolved — the suite + T01 checklist are the acceptance gate.

## Blockers / owners

| Item | Owner |
|---|---|
| App ImportError at agent9 head (A-2) | Agent 9 |
| financial-evidence endpoint env binding (A-1) | Agent 9 / Agent 11 decision |
| Agent 4 in-flight payloads | Agent 4 |
| 37 quarantined conflicts (page-level evidence) | Agent 4 evidence, then Agent 2 |
| browser-acceptance regression | Agent 9.1 |
| Independent acceptance | Agent 11 |
