## November 30 portfolio web and evidence replay

Base reviewed: `e2e28960cddcd58c2ab759737a5739c46f16ee3f`.

- Issue #85: the private web view exposes create, rename and removal through the existing owner-scoped API. The browser uses same-origin credentials, suppresses duplicate in-flight actions and reloads from the ledger after each mutation. The account gateway and deployment approval are still required for live use.
- Issue #5: replayed the pinned archives and current project calendar. 196,784 candidate rows and two invalid-OHLC bounds findings reproduced. Ledger SHA-256 `c6700f20e20679a73bc5c64e2f1ef634dfa8531b69626553716237fa570f2d93`. All remain in review. The changed calendar join must not be compared by hash against the older artifact as though its inputs were identical.
- Lifecycle: the 281-row input structurally matches its pinned security-ID crosswalk. 237 trading starts remain unverified in this input. No first trade or valid-from date was promoted.
- P01: #518's independent Saturday recommendation is on main. Calendar application awaits authorization. April 5, March 6 and October 17 still require stronger exact-date evidence for unresolved claims. September 4's floorsheet shortfall remains separate.
- Deployment: #81 precedes #82, and #83 branches from #81. #84 is merged into the #82 branch. Local backend acceptance passed. Container persistence needs an environment with Docker.

## Portfolio evidence hardening and runtime acceptance (PR #522)

- Evidence boundary hardened fail-closed: point-in-time `as_of` cutoffs
  (Asia/Kathmandu), observation/available_at/session-date enforcement,
  approved-rights allow-list, pinned quarantine overlay with SHA-256,
  effective-dated security-master identity (reused symbols resolve per
  session date), effective-dated sector membership, review-only
  corporate-action status, crossing-event breakout alerts.
- Notification outbox: atomic `BEGIN IMMEDIATE` claim leases, crash
  recovery, retry/backoff, dead-letter, destination cancellation on
  disable/delete, provider idempotency keys, sanitized errors. Real SMTP
  and webhook transports implemented and tested against controlled
  servers; log transports report `simulated`, never delivered.
- Valuation honesty: dashboard reports explicit `valuation_status`
  tiers; partial verified sums are `partial_market_value` /
  `partial_unrealized_pnl`, never presented as complete market value.
- Runtime provisioning diagnostics: `evidence_runtime_config` validates
  evidence DB, quarantine pin, security master, corporate actions and
  transports; exposed at authenticated `GET /v1/portfolios/
  evidence-runtime` and logged at startup. Ops CLI:
  `python -m app.evidence_runtime_config`.
- Verified locally: 2,004 backend tests, frontend portfolio suites.
  PR #533 confirmed unavailable (GitHub 404); removed from backlog.
- Remaining external dependencies: production provisioning of
  `NEPSE_SECURITY_MASTER_JSON`, quarantine ledger, corporate actions and
  sector membership; provider credentials; independent review/merge.

## Release engineering addendum (PR #522, head 79057f1f)

- Integrated staging acceptance: `test_portfolio_staging_acceptance.py`
  exercises the full synthetic pipeline (seeded OHLCV + sector membership,
  pinned quarantine, security master, corporate actions, simulated SMS
  transport) — 5/5 tests.
- Deployment provisioning: `deploy/evidence-runtime/` templates (env,
  security master, corporate actions, quarantine ledger) + README with
  provisioning order, validation and rollback.
- Release manifest: `docs/RELEASE_MANIFEST_PR522.md` — scope, exact-head
  verification, runtime dependencies, rollback, reviewer checklist.
- Cross-repo status: master-data PR #3 open/mergeable (P131 sweep,
  independent); scanner PRs #469/#471/#523/#525/#526/#527/#529 all open
  and mergeable, no file conflicts with #522. PR #533 remains 404.
- Local: 2,009 backend tests OK; hosted CI 8/8 success on `79057f1f`.
- Outstanding: P144+ lifecycle evidence is master-data agent scope
  (primary NEPSE docs required); production artifact provisioning and
  independent review remain external.

## Completion register — PR #522 release handoff (head pending this commit)

| Item | Status |
|---|---|
| Portfolio CRUD, analytics, alerts, notifications, evidence boundary (A01–A20) | COMPLETED_PREVIOUSLY — SKIPPED (verified at `06681c23`/`cc2a878c`) |
| Runtime provisioning diagnostics + deploy templates | COMPLETED_THIS_SESSION |
| Integrated staging acceptance (synthetic fixtures) | COMPLETED_THIS_SESSION — explicitly NOT evidence admission or production certification |
| Release manifest + PR dependency matrix | COMPLETED_THIS_SESSION (`docs/RELEASE_MANIFEST_PR522.md`) |
| P144–P149 lifecycle/primary-evidence work | IN_PROGRESS_BY_CONCURRENT_AGENT (master-data repo; P148 committed, P149 in flight) |
| Security-master / CA / sector runtime artifacts | EXTERNALLY_BLOCKED — require post-admission pipeline output; fail-closed until pinned |
| Notification provider credentials | EXTERNALLY_BLOCKED — transports implemented and synthetically verified |
| Independent technical review + merge authorization | INDEPENDENT_REVIEW_PENDING |
| Production activation | EXTERNALLY_BLOCKED — requires the above plus ops authorization |
| PR #533 | EXTERNALLY_BLOCKED — confirmed 404, removed from backlog unless it appears |

## Provisioning automation addendum (PR #522)

- `backend/build_security_master_runtime_config.py`: converts the
  master-data `security_master.csv` artifact into
  `NEPSE_SECURITY_MASTER_JSON`. Verified against the real 281-row
  artifact: 119 primary-verified identities, 44+41 secondary, 77
  snapshot-only; NABIL correctly stays unverified (sparse/relisted).
  Any unmapped row aborts export; secondary/unverified rows can never
  set verification flags.
- `backend/build_runtime_quarantine_ledger.py`: converts the schema-1.1
  OHLCV exception ledger into the strict schema-1.0 pinned runtime
  ledger (only `quarantined_unresolved` carried; resolved dispositions
  counted and reported). Emits the SHA-256 to pin as
  `NEPSE_QUARANTINE_LEDGER_SHA256`.
- Blocked producers (documented in deploy README): corporate actions
  (zeuton BS-year dates unresolved, UNVERIFIED_SOURCE_ONLY) and per-symbol
  sector membership (no approved source artifact exists).
- Backend suite: 2,026 tests OK locally.

## P150 adapter-hardening addendum (PA-01–PA-08)

Corrections applied to both provisioning adapters and the runtime
loaders; each has dedicated regression coverage.

- PA-01: security-master verification flags now require an independent
  admission manifest (`--admission {"admitted_security_ids": [...]}`);
  CSV `verified_primary_notice` assertions alone set no flags. Verified
  on the real 281-row artifact: 119 primary rows, only manifest-admitted
  IDs receive `stable_id_verified`/`effective_date_verified`.
- PA-02: malformed lifecycle dates (`lifecycle_valid_from/to`,
  `classification_trading_start_date`, `first_executed_trade_date`)
  are rejected per-row; nothing falls back to unrestricted validity.
- PA-03: duplicate `security_id`s abort the export; emitted snapshots
  are validated with `temporal_registry.validate_security_master_snapshot`
  (conflicting overlapping identities rejected). `_load_security_master`
  applies the same validation at runtime — invalid snapshots resolve to
  an unusable empty master (fail-closed), and
  `check_security_master` diagnostics route through it.
- PA-04: quarantine exclusions limited to the two authorized resolved
  dispositions (`resolved_with_nepse_field_evidence`,
  `resolved_with_user_authoritative_evidence`); every other disposition
  aborts the export. Verified on the real 1,339-row ledger: 1,332
  carried, 7 authorized exclusions.
- PA-05: both adapters require `--expected-sha256` matching the exact
  input bytes before conversion; mismatch exits 2.
- PA-06: both adapters publish via same-directory temp + `os.replace`;
  failures leave any previous valid artifact untouched.
- PA-07: empty security-master exports rejected.
- PA-08: `security_id` must be a canonical positive integer
  (`"131"` ok; `"007"`, `"+131"`, `"131.0"`, `"0"`, `"-5"` rejected;
  surrounding whitespace normalized).
- Backend suite: 2,040 tests OK locally.

## P150 reference-bundle consumer (Agent 2 scope)

- `backend/consume_scanner_reference_bundle.py`: fail-closed consumer for
  the master-data PR #8 `scanner_reference_bundle.v1` export (commit
  `c331be7`). Validates envelope scope (`admitted_records=0`,
  `production_activation=false`), verifies all 26 pinned artifact
  SHA-256 digests, enforces adapter contracts, and emits only
  `security_master.review-only.json` (281 records, all verification
  flags false) plus `consumer_report.json` — atomically.
- Verified end-to-end on the real bundle: digest verification, contract
  enforcement, emitted artifact loads through `_load_security_master`,
  and a flag-injection tamper test is rejected.
- Contract coordination with Agent 1: bundle v1 carries no admission
  binding, so `--admission` manifests are validated/reported but cannot
  upgrade review-only records; verified identities still require the
  CSV-pipeline adapter. Quarantine resolution dispositions remain the
  two authorized statuses implemented in
  `build_runtime_quarantine_ledger.py`.
- Tests: `test_consume_scanner_reference_bundle.py` 13/13 OK.

## P150 authorization-consumer hardening + real integration record

- Immutable-input fix (all three provisioning tools): verified inputs are
  now parsed from the exact bytes that were hashed — the security-master
  CSV adapter parses via `io.StringIO(raw)`, the quarantine adapter and
  bundle consumer parse stored verified bytes; the previous
  hash-then-reopen substitution window is eliminated. Regression tests
  assert each input file is read exactly once.
- Admission-manifest authentication: `--admission` now requires
  `--admission-sha256` (64-hex) in both the CSV adapter and the bundle
  consumer; `load_admission` verifies manifest bytes before parsing.
- Artifact verification count corrected: all 26 bundle artifact entries
  (including every quarantine partition) are counted.
- Real producer-consumer integration record (unmodified producer
  artifacts):
  - Producer commit: `c331be741a741b9029c154a3218a86ac62c0c22e`
    (master-data PR #8 head, unchanged at consumption time)
  - Consumer commit: this branch head (see git log)
  - Bundle SHA-256: `d40588d25aa0e8f301eba85fb2eb5f515c886ef447b783ae9dbf801f0c594f8a`
  - Artifacts verified: 26/26 pinned digests
  - Security-master records: 281 emitted, all verification flags false
  - Corporate-action candidates: 6,501 validated fully ineligible;
    none emitted for runtime
  - Authorization status: review-only; no admission manifest applied
  - Integration result: PASS (consumer exit 0; emitted artifact loads
    through `_load_security_master`)
- Agents 3/4 (yagya18124): no overlapping branches or PRs found in this
  repository; no work duplicated.

## Authorization acceptance infrastructure

- Runtime authorization boundary: `NEPSE_SECURITY_MASTER_PROVENANCE_JSON`
  + `_SHA256` optional pin — when configured, the
  `artifact_provenance.v1` sidecar (emitted by
  `build_security_master_runtime_config.py` next to every artifact) must
  digest-match, its `artifact_sha256` must equal the master file's
  SHA-256, and any record carrying verification flags requires a bound
  `admission_sha256`. Unset envs preserve the legacy pinned-file trust
  model; incomplete pins or mismatches fail closed to an unusable
  master. Diagnostics now report `authorization` ∈
  {review_only, independently_authorized, flags_without_provenance_pin}
  plus `verified_flag_count`.
- `tests/test_authorization_acceptance.py` (9 tests): proves hash
  integrity ≠ admission, unauthenticated assertions cannot verify,
  scope mismatch rejected, research-only dispositions rejected,
  missing authorization disables verification, and diagnostics tier
  classification — all with synthetic fixtures.
- `backend/authorization_acceptance.py`: reusable cross-repo acceptance
  runner recording producer/consumer commits, bundle + artifact digests,
  schema compatibility, evidence classification, authorization status,
  accepted/rejected counts and integration result. Real run against
  producer `c331be7` artifacts: 26/26 digests, 281 review-only records,
  6,501 CA candidates rejected for runtime — PASS (record written to
  acceptance JSON; synthetic-fixture tests in
  `test_authorization_acceptance_runner.py`).
- Agents 3/4 (yagya18124): no overlapping branches found; nothing
  duplicated.

## Authenticated runtime integration (20-priority assignment)

Producer head consumed: master-data PR #8 `3cff71d5474edbe2de67515fc31daf905f43460e`
(includes `535221c3` authorization producers; fetched
`refs/pull/8/head`). Consumer commit: `5f5c3f67`.

- **T01/T03 — admission manifest v1 consumer**:
  `build_security_master_runtime_config.py` now auto-detects
  `authenticated_admission_manifest.v1` from digest-verified bytes and
  validates every binding field (canonical security_id, approved
  lifecycle interval, evidence_ids, source-artifact digest, decision id,
  reviewer, aware non-future `decided_at`, `p150.authorization.v1`,
  identity-authorizing `permitted_use`, `APPROVED` + `independent_review`,
  no revocation/supersession). `convert_row` emits verification flags
  only when a grant interval covers the row lifecycle interval;
  `admission_decision_ids` recorded per record.
- **T05 — quarantine resolution manifest v1 consumer**:
  `build_runtime_quarantine_ledger.py --resolutions/--resolutions-sha256`
  validates `quarantine_resolution_manifest.v1` entries bound to
  `exception_id` + quarantine key + supporting evidence + source digest
  + decision/reviewer/timestamp/policy/permitted_use +
  `RELEASE_FROM_QUARANTINE`. Claimed-resolved dispositions are **held
  quarantined** without a matching grant — verified on the real ledger:
  1,339 carried, 7 claimed-resolved held, 0 excluded.
- **T08 — bundle consumer**: accepts the corrected bundle's
  `authenticated_admission`/`quarantine_resolution` adapters and CA
  identity fields; real run: 28/28 artifact digests, 281 review-only
  records, manifests `NO_AUTHORIZED_ADMISSIONS`/`NO_AUTHORIZED_RESOLUTIONS`.
- **T02 AC-01**: `_load_security_master` refuses any artifact carrying
  verification flags unless the pinned `artifact_provenance.v1` sidecar
  validates (digest, artifact binding, admission_sha256 when flagged).
  Flagged-without-provenance now fails closed everywhere.
- **T04 AC-03**: `_security_master_provenance_check` returns precise
  rejection reasons; diagnostics report `authorization` ∈
  {review_only, independently_authorized, authorization_unavailable,
  authorization_rejected} + `authorization_reason`
  (e.g. `revoked_or_superseded`, `authorization_expired`,
  `missing_admission_binding`, `generation_mismatch`).
- **T06**: sidecar `revoked_at`/`superseded_by`/`status` REVOKED|
  SUPERSEDED and `valid_until` expiry invalidate authorization
  immediately; manifest-side revocation rejected at load.
- **T09**: `app/runtime_generation.py` +
  `verify_runtime_generation.py` — `runtime_generation_manifest.v1`
  pins all tracked runtime artifacts; enforcement via
  `NEPSE_RUNTIME_GENERATION_JSON`/`_SHA256` fails closed on mixed
  generations; atomic `active_generation.json` pointer with
  check/activate/status; rollback = re-activate prior manifest.
  `diagnose()` exposes `runtime_generation`.
- **T07 acceptance (real artifacts, unmodified)**:
  producer `3cff71d`, consumer `5f5c3f67`, bundle SHA-256
  `67bdc48b97fb2bab5feb4a9459d87149f65565c2359a81f2ecbbdb394450cbf3`,
  admission manifest `94bce6009cc821b6751a31f9eb81d9e4c1814e71cfd7e9e311dd27a3ce46eaad`,
  resolution manifest `e656c603c83163a4b0fdefdbb0dcccd57038dc9935f13928a238c4656a23be24`,
  28/28 artifacts verified, 281 SM records, 6,501 CA candidates rejected,
  authorization `review_only`, integration `passed`.
- **T10/T15–T18**: `deploy/evidence-runtime/README.md` + `env.example`
  document v1 manifests, provenance revocation/expiry, generation
  pinning, provisioning diagnostics and backup/rollback of
  authorization artifacts; `compose.yaml` accepts optional
  `deploy/evidence-runtime/env` (fail-closed when absent). No DB
  migrations required — authorization is file/env-based; portfolio
  schema unchanged (T16).
- **T11–T14**: verified propagation — portfolio valuation/identity
  resolution flows through `_load_security_master` (AC-01 gating
  applies to holdings valuation, acquisition identity, P&L, exposure,
  risk); `EVIDENCE_ALERT_TYPES` gate evidence-dependent notifications
  on verified marks only; API `evidence-runtime` endpoint + startup
  diagnostics expose authorization tiers; frontend already renders
  unavailable/UNKNOWN states (scanner UI owned by main agent).
- **T19**: new tests — 8 admission-manifest cases (forged entries,
  research scope, interval coverage, sha mismatch, v1 detection),
  4 quarantine-manifest cases, 12 generation cases, 4 revocation/
  expiry/diagnostics cases. Suite: 2,090+ tests green.

## Final application acceptance (10-priority assignment)

- **T01 release dependencies**: re-verified all open scanner/master-data
  PR heads via GitHub API; #522 has no hard dependency; manifest table
  refreshed (#530–#532 added, #533 confirmed absent).
- **T02 trusted authorization**: consumer-side enforcement complete
  (digest pinning + full binding validation + provenance boundary).
  The trusted approval *authority* remains external — real manifests
  carry `NO_AUTHORIZED_ADMISSIONS`/`NO_AUTHORIZED_RESOLUTIONS`; exact
  dependency: independent human approval producing signed admission /
  resolution decisions (master-data release gate). Production denial
  retained.
- **T03 generation security**: verified — manifest substitution blocked
  by `_SHA256` pin, stale approvals blocked by `valid_until`/revocation
  checks evaluated per call (no stale cache), mixed generations rejected
  per-artifact, activation pointer atomic with prior pointer preserved.
  No defects found.
- **T04 config completeness**: `diagnose()` now includes
  `evidence_coverage` (admitted record counts for sector_membership /
  broker / broker_observation / corporate_action with explicit
  `unavailable_types`) and `admission_binding` on the security-master
  check; `runtime_generation` status already present.
- **T05 e2e acceptance**: added diagnose-level generation-integration
  test; reused existing staging/portfolio/e2e suites.
- **T06 security readiness**: no new gaps — owner isolation, secret
  hygiene (transports never expose secrets), artifact pinning and
  fail-closed boundaries already covered by existing suites.
- **T07 deployment/recovery**: covered last session — authorization
  artifacts backed up by digest, recovery cannot reactivate revoked
  approvals, generation rollback via atomic pointer.
- **T08 release manifest**: dependency table refreshed to current PR
  heads; #522 remains `INDEPENDENT_REVIEW_PENDING`.
- **T09 Agent 1 artifacts**: producer head unchanged at `3cff71d` —
  acceptance already run against exact head; `COMPLETED_PREVIOUSLY —
  SKIPPED`. Agent 1's in-flight P158 work is uncommitted; will re-run
  `authorization_acceptance.py` when a new PR #8 head lands.
- **T10 backlog**: no unowned executable application tasks remain.

## Final HMAC authorization integration + producer handoff

- **HMAC trust anchor (`bb2f8efc`)**: `backend/p150_approval.py`
  verifies `p150.approval.v1` attestations (HMAC-SHA256 over canonical
  JSON of `{approval_schema, decision_kind, authority_id, key_id,
  decision}`) against a digest-pinned `p150.approval_authorities.v1`
  registry + external key (`--approval-key-file`/`NEPSE_APPROVAL_KEY`).
  Wired into `load_admission_manifest`, `load_resolutions`,
  `_check_pinned_manifest` (bundle consumer) and
  `authorization_acceptance.py`. Asserted APPROVED/reviewer fields
  never authorize; empty registry or missing key fails closed.
- **Adversarial coverage**: `test_p150_approval.py` (19 tests) —
  forged signatures, wrong keys, missing/untrusted/revoked/expired/
  not-yet-valid/wrong-scope authorities, modified decisions, superseded
  ids, key-inside-repo rejection. Cross-implementation check: producer
  `sign_approval` ↔ consumer `verify_approval` verify both directions.
- **Producer handoff `e1502788`** (PR #8 final head; HMAC impl
  `4fcaddca`): all 10 handoff artifact digests verified byte-identical.
  Agent 1's `tools/p150_synthetic_approval_fixtures.py` output fed
  through the consumer loaders: signed admission + quarantine
  resolutions **accepted**; wrong key / empty registry / missing key
  all rejected. Acceptance re-run vs `e1502788`: 28/28 digests, 281
  records, 6,501 CA rejected, `review_only`, `integration_result:
  passed` (consumer `1aee6488`). Committed registry remains
  `authorities: []` — production authorization still impossible by
  design. Status: `INDEPENDENT_REVIEW_PENDING`.

## Historical-scope migration (2011-2014 exclusion)

- **Scope predicates** (`historical_scope.py`): `EXCLUDED_SCOPE_START/
  END` (2011-01-01..2014-12-31), `is_excluded_market_date`,
  `market_scope_status` (pre_2011_archive / excluded_2011_2014 /
  analytical_2015_plus / unparseable). Pre-2011 preserved separately;
  2015-01-01 boundary exact (T05).
- **Consumer enforcement (T02)**: `feature_pipeline` rejects in-window
  OHLCV + broker rows from score inputs and descriptive series with
  `excluded_historical_period_2011_2014` + `scope_excluded_rows`
  counts; `portfolio_evidence.resolve_price_mark` rejects in-window
  session dates as unavailable (T08 — no fabricated acquisition
  prices); legacy `daily_ohlcv` ingest (`persist_import`) rejects
  in-window rows and `load_state` filters pre-existing rows without
  deleting them (user/audit data preserved).
- **API coverage (T06/T07)**: `/v1/data/{symbol}` now declares the
  excluded window and that filtered rows are not confirmed no-trade
  sessions; chart/feature series cannot bridge the excluded period.
- **Completed previously**: rolling 3y/5y windows
  (`historical_scope.rolling_start`, `audit_historical_windows`,
  `historical_market_data_policy`), generation-manifest digest
  pinning (T03), versioned feature store derives through the filtered
  pipeline (T04), CA/broker/quarantine restrictions unchanged (T13).
- **Externally blocked**: P306/P307 chronology + consolidated
  eligibility contracts — producer decision `PARTIAL_RESEARCH_ONLY`
  (`admitted_records: 0`, open/close HOLD for 431,665 rows,
  `backtest_eligibility: false`); no finalized consumer-facing
  contract in the scanner reference bundle yet (T11/T12).
- Tests: `test_historical_scope_enforcement.py` (10 tests) — boundary
  dates, mixed datasets, ingest rejection, read filtering, price-mark
  rejection, feature-pipeline exclusion. Suite: 2,129 tests OK.

## 2026-12-02 — V3.1 core engines (Agent 2, draft PR #542)

Branch `feat/v31-core-engines`, based on verified checkpoint `be72b708`
(PRs #538/#539/#540 head). Draft PR:
https://github.com/jaljala044/nepse-elite-ai-scanner-pro/pull/542
(base `fix/legacy-primary-scanner-20261202`).

### Implemented this session

- `app/trade_plan.py` + `POST /v1/research/trade-plan` (T09):
  evidence-bound research plan — entry/add-on zones, structural stop,
  invalidation, T1–T3 objectives, S/R, buy/sell-side liquidity,
  demand/supply zones, gross + cost-adjusted reward/risk (>=2:1 gate),
  optional liquidity-capped sizing. Unavailable inputs → unavailable
  outputs; `research_only`, `production_eligible: false`.
- `app/risk_gates.py` + `POST /v1/research/risk-gates` (T10): 15
  horizon-level gates (illiquidity, regime, sector, distribution,
  late-stage, false breakout, RS, reward/risk, concentration, CA
  uncertainty, freshness, chronology, quarantine, broker identity,
  execution). Unverified gate = unavailable = eligibility blocked.
- `app/investment_horizon.py` + `POST /v1/research/investment-review`
  (T08 investment horizon): requires verified fundamentals + valuation;
  technical momentum alone insufficient; never BUY.
- `POST /v1/research/market-health` (T03 API gap): wires existing
  `build_market_health_snapshot` to caller-supplied PIT evidence;
  GET stub stays `insufficient_evidence` until trusted store exists.

### Reused / completed previously

- T02 scoring: `scoring_engine.py` already implements the exact
  8-component weights, V3.1 bands, complete-coverage BUY gating, SMC
  exclusion; `feature_pipeline` produces component bundles.
- T03 calculator: `market_health_pipeline.py` + 5 component adapters
  already verified-component gated; regime withheld on insufficient
  evidence. Only the API surface was missing (added above).
- T04 sector rotation: `verified_sector_rotation.py`,
  `broker_sector_rotation.py`, `/v1/research/sector-rotation` +
  `sector-confluence` endpoints exist with effective-dated membership.
- T05 broker footprint: broker intelligence/concentration/rotation
  modules + `/v1/research/broker-*` endpoints exist.
- T06 Wyckoff/Minervini, T07 RS/VSA/SMC: feature modules exist
  (`wyckoff_features`, trend/RS/VSA/SMC modules) with tests; SMC stays
  excluded until `status=="observed"` from a reviewed producer.

### Verification

- New tests: `test_trade_plan_risk_gates.py` (14),
  `test_v31_research_endpoints.py` (7).
- Local suite: 2,150 tests OK.
- Hosted CI on head `b69c55c0`: 9/9 check-runs success.

### Remaining external dependencies

- Trusted persistent evidence store for production `/v1/market-health`.
- Fundamental/valuation evidence producers for investment horizon.
- P306/P307 finalized consumer contracts (unchanged).
- Approval-owner HMAC authority activation (unchanged).
- Independent review/merge; no production BUY activation.

## 2026-12-02 — V3.1 engine hardening + E2E orchestration (PR #542)

Head `e39c88a8` on `feat/v31-core-engines`.

- **T01 trust tiers**: `research_trust.py` — inline evidence is always
  `caller_attested`; only `authenticated_store` (evidence_store record
  IDs) or `producer_manifest` tiers support `trusted_eligible`.
  `/v1/research/risk-gates` accepts `evidence_record_ids`,
  `require_authenticated`, `requires_broker_evidence`, `as_of`.
- **T02 PIT**: explicit `as_of` cutoff everywhere; future-dated evidence
  rejected; horizon freshness windows 7/14/45/180 days replace
  wall-clock `date.today()`.
- **T03 typed gates**: strict bool/enum/decimal validation; malformed
  values are `unavailable`, never pass; broker-dependent signals can
  require verified broker identity.
- **T04 plan math**: R:R at worst supported entry (add-on top when
  present); buy/sell cost fractions with per-component bounds; invalid
  supplied costs fail closed.
- **T05 sizing**: risk budget + per-position/exposure concentration caps
  + cumulative add-on stop risk + liquidity participation; nothing
  actionable without valid inputs.
- **T06 completeness**: exit zones, strictly increasing targets, level
  provenance, malformed optional levels dropped with counts, investment
  plans need verified fundamental+valuation+risk evidence.
- **T07 fundamentals**: `fundamental_evidence.py` producer contract —
  verified status, sources, coverage, reporting period, publication
  <= cutoff, non-empty numeric metrics, payload hash, recognized
  valuation multiple. Empty containers insufficient; missing producers
  reported via `dependencies`, never fabricated.
- **T08 orchestration**: `v31_orchestrator.py` +
  `POST /v1/research/horizon-screen` — independent per-horizon
  evaluation, ranked Top-20 / Top-10 watchlist / Top-5 profiles,
  withheld symbols never imputed.
- **T09 simulation**: `strategy_research.HORIZONS` gains investment
  (126–504 sessions); settlement/price-band/cost constraints already
  enforced by `historical_trade_simulation`.
- **T10**: new endpoints follow PR #535 contract semantics
  (caller-supplied research POSTs, explicit research_only); frontend
  wiring owned by PRs #541/#532.
- **T11**: consumers verified — bundle adapters (Agent 1/3), CA policy,
  broker aggregates, sector rotation; chronology-eligibility and
  OHLCV-correction contracts not yet delivered by producers
  (externally blocked, consumer gate defined).
- Tests: `test_trade_plan_risk_gates.py` 34 tests incl. adversarial
  cases; endpoint + strategy-research tests updated. Suite: 2,172 tests.

## 2026-12-02 — V3.1 final fixes, financial-report intake (commit d199d649)

Third assignment on PR #542 (baseline b8f5ae59). Backend suite: 2,187 tests OK.

- **T01 trust boundary**: `research_trust.stamp_trust` now overwrites any
  caller-supplied `trust_tier`; forged `authenticated_store` and
  `producer_manifest` labels cannot reach `trusted_eligible`. Forged-tier
  regression tests added.
- **T02 final calc**: net reward/risk used for eligibility when costs are
  required; strict bool validation retained; horizon evaluation is
  crash-safe — a failed horizon reports `unavailable` instead of raising
  (V14–V21 resolved); composite score clamped so withheld stage inputs
  cannot produce a BUY.
- **T03 independent horizons**: `horizon_inputs` lets callers supply
  separate feature bundles/lookbacks per horizon inside
  `evaluate_candidate`; market/sector context flows per horizon rather
  than evaluating identical inputs four times.
- **T04/T05/T07 financial acquisition + integrity**:
  `financial_report_evidence.py` consumer-side acquisition contract —
  permitted official hosts only (sebon.gov.np, nepse.com.np, mof.gov.np),
  SHA-256 payload verification against preserved bytes, acquisition +
  publication timestamps, reporting period, non-empty metrics; emitted
  items must still pass `validate_fundamental_item`. Bulk 2015+ report
  acquisition itself remains producer-side (isolated branch required by
  assignment; no real report bytes acquired in this commit).
- **T06 valuation**: recognized multiples continue through
  `validate_fundamental_item`; no valuation fabricated from missing
  inputs.
- **T08 investment scanner**: `POST /v1/research/investment-review`
  resolves fundamentals/valuation through authenticated evidence-store
  record IDs (`fundamentals_record_ids`, `valuation_record_ids`).
- **T10 signal tracking**: `POST /v1/research/signal-freeze` and
  `POST /v1/research/signal-outcome` expose the existing immutable
  DuckDB store (`signal_store.py`); BUY-class actions can never be
  frozen; outcomes never rewrite original signals.
- **T09 frontend / T11 acceptance**: no competing shell built; contract
  semantics follow PRs #541/#535/#532. Remaining external blockers:
  bulk financial-report acquisition branch, trusted evidence-store
  population, chronology/OHLCV-correction producer contracts, approval
  HMAC authority, independent review/merge. Production BUY remains
  disabled; all outputs research-only.

## 2026-12-02 — Agent 2 actual acquisition & integration update

- **T03/T04/T05 actual acquisition**: isolated branch
  `agent2/historical-fundamental-acquisition` (draft PR #547). ShareSansar
  disclosures acquired for 499 symbols (552 artifacts, exact bytes +
  SHA-256 + timestamps); 260 symbols yielded quarterly reports across
  FY2081/82–2083/84. Extractor produced 260 fundamental observations
  (revenue proxies, EPS, BVPS, assets, liabilities, equity, ROE/ROA,
  bank NPL/CAR/NII, microfinance metrics), 1,232 dividend rows and
  8,117 announcement rows after a paginated backfill (length=200 is
  silently emptied by the endpoint).
- **T07 valuation producer**: 239 computed records (P/E, P/B, earnings
  yield, D/E, ROE, ROA) against PIT OHLCV closes; unsupported inputs
  reported unavailable.
- **T08 store population**: 260 `fundamental_observation` + 239
  `valuation` records persisted via `persist_evidence_batch`
  (review_required/provisional, admitted_records=0).
- **T09 investment reviews**: 201 review candidates, 59 withheld, 0
  production-eligible via `run_investment_reviews.py` on the isolated
  branch.
- **T10 frontend**: `frontend/v31-research.js` + `#v31-research`
  section wire horizon-screen, market-health, investment-review,
  sector-rotation, risk-gates, trade-plan and signal history into the
  existing shell; all DOM ids verified; unavailable data renders as
  unavailable.
- **T11 signals**: `GET /v1/research/signals` added; 38 NO TRADE
  investment signals frozen on the acquisition branch; 0 outcomes
  (no forward sessions). No backtest run — insufficient eligible data.
- **T12 delivery**: PR #542 head `fffa7166` (CI green); acquisition
  branch head `d1de1670` (PR #547, CI pending at time of writing).
  Remaining gaps: 2015–2020 multi-period history (only latest reported
  quarters acquired), P167 security-reference handoff not found,
  chronology/OHLCV-correction producer contracts external, dividend
  yield not computed (source unit ambiguity), independent review pending.

## 2026-12-02 (pm) — V31–V43 acceptance pass

- **T01 correctness (V31–V40)**: valuation_producer rewritten — Decimal
  ratios, pct→fraction normalization with negative preservation,
  interest-bearing-debt vs total-liabilities separation, comparable-
  period/unit growth gating, post-close PIT price rule, published/
  acquired/decision timestamp separation, reported-vs-calculated
  metric kinds, completeness coverage; partial valuations never verified.
  Extractor now emits per-metric provenance (table/row/units),
  statement_basis and summed interest-bearing debt rows (108/260 obs).
- **Mandatory cases A–H**: encoded in tests/test_valuation_producer.py
  (22 tests) — all pass.
- **T02/P167**: consumed agent3/p171 handoff — 259/260 observations are
  certified ordinary equities (KRBL flagged); security-period coverage
  ledger emitted. Historical 2015–2020 statements remain unavailable:
  ShareSansar exposes latest quarter only; Agent 4's 2,780-PDF archive
  not present locally — BLOCKED_EXTERNAL, quantified in ledger.
- **T03 math (V41–V42 partially)**: weights verified 25/25/15/10/10/5/5/5;
  tests/test_v31_acceptance_math.py proves coverage reduction, gate
  blocks and cost-adjusted R:R (gross 2.0 → net 1.678).
- **T04 frontend (V43)**: Agent 9 PR #546 already integrates
  v31-research.js + all 28 v31 DOM ids + phase1 shell; contract
  preserved. Viewport browser tests pending interactive session
  (preview opened at localhost:8931).
- Acquisition branch head `720c5d88` — CI all check-runs success;
  suite 2,222 tests OK.

## 2026-12-02 (late) — V44–V53 authentication pass

- **T01 (V44–V51, V53)**: timezone-normalized decision instants
  (UTC + Asia/Kathmandu exchange date); rejected_timing for
  post-cutoff publication/acquisition (RSDC caught on real data);
  price-row availability timestamps; zero-debt → d/e 0.0; growth
  blocked on unit AND statement/figures basis mismatch
  (consolidated-vs-standalone, cumulative-vs-standalone); P167
  listing-eligibility gate in producer + review runner (KRBL
  withheld); verify_valuation_binding + authenticate_observation —
  **260/260 observations independently reproduced, 0 failures**.
- Corrected counts: 243 computed valuations, 199 review candidates,
  61 withheld, 17 fundamentals-only, 0 production-eligible.
- **T02**: Agent 4's 2,780-PDF archive not found in either repo's
  branches or locally — BLOCKED_EXTERNAL (searched
  Nepse-master-data 49 branches, scanner repo, Desktop: 45 PDFs,
  none financial statements).
- **T03**: Playwright attempted — driver fails (libc++/node absent
  on host); browser acceptance remains Agent 9-coordinated.
  Static preview served at :8931 for manual viewport checks.
- Acquisition head `8e1b5fd0`, CI green, 2,230 tests OK.
