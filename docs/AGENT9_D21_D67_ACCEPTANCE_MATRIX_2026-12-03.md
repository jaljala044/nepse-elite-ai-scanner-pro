# Agent 9 — D21–D67 Final Acceptance Matrix (2026-12-03)

Branch: `agent9/final-application-integration` — PR #546
Candidate head: `3670b9ea420a1f7536555b3b02d3bf70008a5fb5`

Statuses: INTEGRATION_PASS = implemented and executed against real/synthetic
evidence by Agent 9; PENDING_INDEPENDENT_ACCEPTANCE = awaiting Agent 11 /
ChatGPT Work independent verification. No item is self-approved
VERIFIED_COMPLETE.

| ID | Requirement | Implementation | Test status | Evidence | Commit | Blocker / note | Independent acceptance |
|----|-------------|----------------|-------------|----------|--------|----------------|------------------------|
| D21 | Exact release-manifest schema and required fields enforced | `scripts/staging_release_refresh.py` manifest contract (`nepse-release-manifest/2`) | 41/41 consumer tests | `tests/test_staging_release_refresh.py` | `8a998386` | — | PENDING_INDEPENDENT_ACCEPTANCE |
| D22 | Aggregate dataset digest recomputed (Agent 8 canonical algorithm) | Consumer recomputes `dataset_sha256` = sha256 over sorted `path:sha256` of verified payloads | adversarial tests A/UA | same | `8a998386` | — | PENDING |
| D23 | Payload + certification-ledger/summary bindings verified | files[] sha binding, `canonical_files_sha256`, generation identity, `eligible_records=0` | tests B/UB | same | `8a998386` | — | PENDING |
| D24 | Path traversal, escaping symlinks, duplicate normalized paths rejected | SAFE_REL/SAFE_IDENT guards; payload-root symlink rejection | traversal/symlink tests | same | `8a998386` | — | PENDING |
| D25 | Cryptographically authenticated release approvals; unsigned/forged rejected | No approval flow exists → all nonzero `admitted_records` rejected; arbitrary approval files rejected | test H-class | same | `8a998386` | Authenticated approval integration remains external | PENDING |
| D26 | Transactional DB import; row-count + logical validation; atomic generation switch/rollback; no production activation | `--import-db` transactional; `--verify-db`; `--rollback`; production flags banned | 41/41 + real import | `deploy/staging/evidence/agent9_release_integration_2026-12-02q.json` | `8a998386` | — | PENDING |
| D27 | Unsafe SQL string interpolation eliminated | Parameterized/quoted identifiers + SAFE_IDENT | identifier tests | consumer tests | `14f297af` | — | PENDING |
| D28 | Logical imported data validated, not only row counts | Per-file row counts + `--verify-db` schema/type/logical digests + live view-definition audit | verify-db tests | consumer tests | `8a998386` | — | PENDING |
| D29 | Transactional generation selection; previous generation preserved | Immutable `staging_release_generations`; per-generation view→table manifests | switch/rollback tests B/I | consumer tests | `14f297af` | — | PENDING |
| D30 | Actual database rollback | `--rollback` restores views from previous generation's stored manifest; integrity-gated | real rollback on 549,804 rows | integration evidence JSON | `14f297af`,`8a998386` | — | PENDING |
| D31 | Nonzero admissions rejected until authenticated approval | `admitted_records != 0` → reject | test | consumer tests | `8a998386` | — | PENDING |
| D32 | Complete payload-hash coverage required | Every manifest file hash-verified; missing entries rejected | adversarial tests | consumer tests | `8a998386` | — | PENDING |
| D33 | Mandatory certification-ledger bindings; actual release manifest verified | Summary mandatory; generation identity + canonical binding | test UB | consumer tests | `8a998386` | — | PENDING |
| D34 | Sanitized table-name collisions prevented | Case-insensitive collision detection (`seen_views`); views AND tables | tests D/E | consumer tests | `14f297af` | — | PENDING |
| D35 | Logical contents verified (values, types, row multiplicity); active-generation pointer; immutable generations | Typed schemas + stored manifests + `--expected-state-digest` | tests F/E-class, UD | consumer tests | `14f297af`,`8a998386` | — | PENDING |
| D36 | Frontend/DOM reconciliation; browser acceptance all sections | `e2e/staging-sections.spec.mjs`: 12 sections × 3 viewports, state-transition assertions | browser-acceptance job GREEN | CI run on `79843ef1` | `84bbf89c` | PR #532 DOM reconciliation owned by Agent 2 | PENDING |
| D37 | Application-level load tests (scanner/chart/portfolio/market/sectors/evidence) | CI load job: 11 endpoints × 10/50/100 users × 60 reqs; per-endpoint ok/err + p50/p95/p99/max + docker stats | load-test job GREEN on `79843ef1` | workflow `staging-deployment.yml` | `84bbf89c`,`79843ef1` | Staging-only; no production capacity claim | PENDING |
| D38 | Independently authenticated expected release digests | `--expected-digest` mandatory for `--import-db`; `--expected-aggregate` | test TH | consumer tests | `14f297af` | — | PENDING |
| D39 | Complete payload digest incl. certification ledger + summary | Aggregate digest covers verified payload hashes + ledger + admission states | tests A/UA | consumer tests | `14f297af`,`8a998386` | — | PENDING |
| D40 | Immutable per-generation table mappings | `staging_release_generations` stored manifest per generation | tests | consumer tests | `14f297af` | — | PENDING |
| D41 | Exact dataset schemas + expected logical digests stored | Column names+types stored; type digests verified | schema/type tests | consumer tests | `14f297af`,`8a998386` | — | PENDING |
| D42 | No overwrite of accepted generations; conflicting content same ID rejected | Conflicting resubmit rejected; identical resubmit idempotent | tests C/D/H | consumer tests | `14f297af` | — | PENDING |
| D43 | Case-insensitive SQL identifier collisions; unsafe column identifiers rejected | `seen_views` fix; column-name safety pre-read | tests D/E | consumer tests | `14f297af`,`8a998386` | — | PENDING |
| D44 | Obsolete views removed on switch; rollback uses previous gen's own manifest | View lifecycle drop/restore; stored-manifest rollback | tests B/I + real switch | consumer tests + evidence JSON | `14f297af` | — | PENDING |
| D45 | Actual browser acceptance: 1440×900, 768×1024, 390×844; all implemented sections; failure/stale/empty/disabled states | 12 sections × 3 viewports; nav, interactions, API-failure honest states, `production=disabled` | browser-acceptance GREEN `79843ef1` (13/13 tests) | `e2e/staging-sections.spec.mjs`, CI artifacts | `84bbf89c` | Sections not implemented are reported, not counted | PENDING |
| D46 | Branch isolation; no unrelated agent files committed; isolated worktree | All Agent-9 work in `/private/tmp/agent9-wt`; `AGENT11_PROGRESS.md` incident documented; staged-file verification before each commit | git history audit | commits `bda0c10d`..`4b2ffe7c` | all | — | PENDING |
| D47 | Producer `dataset_sha256` independently recomputed from verified payload bytes | Exact Agent-8 formula recomputed and compared to manifest | real `12-02q` manifest passes; tamper tests | consumer code + evidence JSON | `8a998386` | — | PENDING |
| D48 | Independently trusted expected digests; manifest never self-authenticates | `--expected-digest` external binding mandatory | test TH/UA | consumer tests | `8a998386` | — | PENDING |
| D49 | Certification ledger+summary mandatory; generation identity; canonical bindings; complete coverage | Mandatory summary; `canonical_files_sha256`; `eligible_records=0` | tests UB/UC | consumer tests | `8a998386` | — | PENDING |
| D50 | Live view definitions and target generation tables verified; missing/substituted/obsolete views detected | `--verify-db` audits live `sqlite_master`/information_schema view SQL vs stored manifest (active gen only) | test UC + real VERIFY-OK | consumer tests | `8a998386` | — | PENDING |
| D51 | Previous-generation integrity verified before rollback; generation metadata tamper protection | Rollback refuses on failed prev-gen audit; `--expected-state-digest` | tests UE/UF + real tamper reject | consumer tests + evidence JSON | `8a998386` | — | PENDING |
| D52 | Explicit column schemas; Decimal precision; identifiers never numeric | Two-pass typed read: `security_id` VARCHAR, prices DECIMAL(38,9), volume BIGINT | real import: NIMB close=191.800000000 exact | evidence JSON + DB inspection | `8a998386` | — | PENDING |
| D53 | Payload-root symlink escapes rejected; payload changes between verify and import detected | Symlink rejection + in-transaction re-hash (TOCTOU) | tests + real tamper (1-row UPDATE rejected) | consumer tests + evidence JSON | `8a998386` | — | PENDING |
| D54 | Authenticated expected digest to importer; actual exit status consumed; no checkpoint advance on failure | Orchestrator passes `--expected-digest`; `set -e` + explicit rc handling; checkpoint committed only after all gates | cases B/C verified live in `/tmp/orch-*` fixtures | `scripts/staging_refresh_orchestrator.sh` | `73dbba6e`,`6c85524f` | — | PENDING |
| D55 | Application readback before success; content-digest idempotency; atomic checkpoint+freshness | `--verify-db` + optional `--app-url` HTTP readback gate; bundle+digest idempotent skip; freshness written before final commit | cases A/I verified | orchestrator + fixtures | `73dbba6e`,`6c85524f` | — | PENDING |
| D56 | Certified trading-session freshness; acquisition vs availability distinguished; stale calendar detected; unknown-session restrictions preserved | Calendar file/`--calendar-through` basis; `freshness_basis` flag; `calendar_state=UNKNOWN` → `production_recommendation=BLOCKED` | cases D/E/F/G verified; real run reported `data_as_of=2026-11-27 stale=true` | orchestrator freshness.json output | `6c85524f` | — | PENDING |
| D57 | Interrupted imports/restarts; concurrent refresh conflicts; unsafe shell interpolation removed; previous generation preserved | flock + fallback lock; committed-only `checkpoint.json`; failures → `last_failure.json`; input validation | cases F/H/K verified live | orchestrator fixtures | `6c85524f` | — | PENDING |
| D58 | Actual application readback from imported store; restricted records cannot authorize production BUY | Real `12-02q` import → view counts 549,804 rows; NIMB parity vs Agent 8 readback; `admitted_records=0` enforced; production recommendations OFF | real readback executed | `deploy/staging/evidence/agent9_release_integration_2026-12-02q.json` | `8a998386` | — | PENDING |
| D59 | Case A: failed_generation checkpoint with same bundle+digest never idempotent-skips | Failures recorded only in `last_failure.json`; checkpoint stores committed generations only | verified live | orchestrator fixtures | `6c85524f` | — | PENDING |
| D60 | Case B: committed checkpoint + corrupted active DB → integrity failure, not skip | Skip path runs `--verify-db` on live DB; corruption → `integrity_mismatch` | verified live (tampered DB) | orchestrator fixtures | `6c85524f` | — | PENDING |
| D61 | Case C: new generation fails manifest validation → previous committed checkpoint unchanged | Checkpoint write only after all gates; immutable committed record | verified live | orchestrator fixtures | `6c85524f` | — | PENDING |
| D62 | Case D: post-import app-endpoint readback fails → rollback to verified previous gen or failed-generation state | `--rollback` attempted on readback failure; else `failed_generation` state | verified live | orchestrator fixtures | `6c85524f` | — | PENDING |
| D63 | Case E: SQL readback OK but application endpoint fails → acceptance fails | `--app-url`/`--app-readback-path` HTTP gate distinct from SQL verify | implemented + fixture | orchestrator | `6c85524f` | — | PENDING |
| D64 | Case F: weekend/holiday after last completed session → freshness vs certified sessions | Certified-calendar freshness basis; wall-clock fallback flagged | verified live | orchestrator freshness.json | `6c85524f` | — | PENDING |
| D65 | Case G: calendar unavailable → UNKNOWN eligibility; production recommendation blocked | `calendar_state=UNKNOWN` → `production_recommendation=BLOCKED` | verified live | orchestrator freshness.json | `6c85524f` | — | PENDING |
| D66 | Case H+K: simultaneous refreshes → single owner; interrupted refresh restarts safely | flock exclusive execution; committed checkpoint verified on restart | verified live | orchestrator fixtures | `6c85524f` | — | PENDING |
| D67 | Case I+J: freshness-write failure → no committed checkpoint; altered stored state digest rejected | Freshness write before final commit; `--expected-state-digest` external binding | verified live | orchestrator fixtures | `6c85524f` | — | PENDING |

## Cross-agent integration (TASK 04)

| PR | Head merged | Content | Status |
|----|-------------|---------|--------|
| #542 | `336fcff4` (merge `cfaf0410`) | V3.1 progress records | merged, tests green |
| #547 | `86a3c6f2` (merge `7fde8b63`) | Fundamentals acquisition + valuation producer | merged, tests green |
| #545 | `b9c93a73` (merge `3ab03f99`) | Agent 3 backtesting engine | merged; `session_evidence` forwarded to canonical gate; fixtures rebuilt with hash-bound primary evidence (`4b2ffe7c`); 64/64 engine tests pass |

## Hosted CI

- `79843ef1`: 14/14 jobs SUCCESS (incl. browser-acceptance, load-test).
- `3670b9ea` (final candidate head, includes all cross-agent merges + matrix): **14/14 jobs SUCCESS** — exact-head hosted CI verified.

## Remaining blockers

- Authenticated admission/approval flow does not exist → all nonzero
  `admitted_records` remain rejected (by design; D25/D31).
- `nepse_shared_validation` pip package required by 3 backend test modules;
  installed in CI, absent locally (environment-only).
- Production activation prohibited; production AI recommendations OFF.
