# Release manifest — PR #522 portfolio web CRUD + evidence boundary

Branch: `feat/private-portfolio-web-crud`
Repository: `jaljala044/nepse-elite-ai-scanner-pro`
Verified head: `bb2f8efc` (docs pin follows on top)
Status: `INDEPENDENT_REVIEW_PENDING` — implementation-complete; no merge,
self-approval, canonical admission or production activation has been
performed or is implied by this manifest.

## Commit ledger (implementation vs documentation)

Implementation commits (code + tests):

| Commit | Content |
|---|---|
| `9790992c` | Owner-scoped portfolio CRUD in web dashboard |
| `e009ad24` | Mutation failure/recovery web test |
| `1a9627f8` | Transaction entry + holding-preference UI |
| `a9a439a8` | Analytics, plans, alerts, export APIs |
| `e0e6f03f` | Dashboard aggregates + alerts rendering |
| `0c01b1dd` | Portfolio end-to-end integration test |
| `5f6840d5` | Trusted evidence store binding, notifications, fixes |
| `06681c23` | Evidence boundary hardening: PIT cutoffs, rights
  allow-list, quarantine fail-closed, security-master identity,
  sector membership, CA status, crossing alerts, atomic outbox,
  CSV guard, PK evidence lookup |
| `cc2a878c` | Evidence-runtime diagnostics module + route,
  real SMTP/webhook transports, valuation-status tiers |
| `79057f1f` | Staging acceptance test, deploy templates,
  this manifest |
| `27632c16` | Security-master + quarantine-ledger provisioning
  adapters (fail-closed converters, real-artifact verified) |
| `4cd19c81` | PA-01–PA-08 adapter hardening: admission-manifest
  binding, strict lifecycle dates, duplicate/overlap rejection,
  authorized quarantine dispositions, expected-SHA256 input pins,
  atomic publication, empty-export and canonical-ID rejection;
  runtime loader snapshot validation |
| `6ae14480` | PR #8 reference-bundle consumer (review-only):
  schema/digest/adapter-contract validation, review-only security
  master emission, CA/sector/broker rejection |
| `6e5a7007` | Authorization acceptance infrastructure:
  artifact-provenance sidecars + optional runtime provenance pin,
  authorization-tier diagnostics, acceptance test suite, cross-repo
  acceptance runner |
| `7c96349f` | Admission-manifest SHA-256 authentication
  (`--admission-sha256` required with `--admission`); immutable-input
  parsing — verified bytes are the bytes parsed in all three
  provisioning tools; bundle artifact count fix |
| `5f5c3f67` | Authenticated runtime integration: v1 admission +
  quarantine-resolution manifest consumers, AC-01 provenance
  enforcement, AC-03 diagnostic reasons, revocation/expiry handling,
  runtime generation manifest + atomic activation |
| `33e03105` | Admission-manifest v1 acceptance tests, deploy/env
  docs, optional compose env_file |
| `bb2f8efc` | `p150.approval.v1` consumer trust anchor: HMAC-SHA256
  attestation verification against digest-pinned
  `p150.approval_authorities.v1` registry + external key
  (`backend/p150_approval.py`), wired into both manifest consumers
  and the bundle consumer; empty registry authorizes nothing |
| `c6ad9042` | Historical-scope enforcement: 2011-2014 market
  observations excluded from feature pipeline, portfolio price
  marks, legacy OHLCV ingest/read and `/v1/data` reporting; shared
  scope predicates; pre-2011 archive and 2015+ boundary preserved |

Documentation-only commits: `bbe8a58c` (API contract),
`766a3387` (manifest head pin + progress register). `25f747fd` is mixed:
startup diagnostic logging (code) plus register update (docs).

## Exact-head verification

| Check | Result |
|---|---|
| Backend suite | 2,129 tests OK locally on `c6ad9042`
  (`PYTHONPATH=<nepse-smc-data> python3 -m unittest discover -s tests`) |
| Frontend | `portfolio.test.cjs` 2/2; `portfolio-format` 11 cases;
  `portfolio-allocation` 14 assertions |
| Staging acceptance | `test_portfolio_staging_acceptance.py` 5/5 —
  **synthetic fixtures only**; this is an integration regression test,
  NOT evidence admission and NOT production certification |
| Hosted CI @ `6e5a7007` | 8/8 check-runs success |
| Hosted CI @ earlier heads | 8/8 @ `27632c16`/`79057f1f`; 6/6 docs-delta runs @ `766a3387`/`1cf29b1e` |
| Mergeability | GitHub `mergeable: true`; `origin/main` is an
  ancestor of HEAD — fast-forwardable, zero conflicts |
| Performance | evidence PK lookup 46.5ms vs 149.0ms full scan
  @ 20,001 records (measured locally) |

## Scope delivered

- Owner-scoped private portfolio web CRUD (Issue #85): create, rename,
  soft-delete, positions, transactions, holding preferences.
- Portfolio analytics: dashboard aggregates, cost-basis concentration
  (top-1/top-3, HHI), effective-dated sector exposure, holding analysis,
  plans, position sizing, alerts with history/acknowledgement/pause,
  CSV exports (formula-injection safe), review-only report.
- Evidence boundary (fail-closed): point-in-time `as_of` cutoffs
  (Asia/Kathmandu), observation/available_at/session-date enforcement,
  approved-rights allow-list, pinned quarantine overlay (SHA-256),
  permanent security identity via security master (ticker-reuse safe),
  effective-dated sector membership, review-only corporate actions,
  crossing-event breakout alerts.
- Notification outbox: atomic claim leases, crash recovery, retry
  backoff, dead-letter, destination cancellation, real SMTP/webhook
  transports (simulated log transport never reported as delivered).
- Runtime provisioning diagnostics: `app/evidence_runtime_config.py`,
  authenticated `GET /v1/portfolios/evidence-runtime`, startup log,
  ops CLI `python -m app.evidence_runtime_config`.
- Deployment templates: `deploy/evidence-runtime/` (env example, JSON
  artifact templates, provisioning/rollback README, producer map).
- Provisioning adapters: `build_security_master_runtime_config.py`
  (master-data CSV -> `NEPSE_SECURITY_MASTER_JSON`, fail-closed tier/flag
  mapping verified against the real 281-row artifact) and
  `build_runtime_quarantine_ledger.py` (schema-1.1 exception ledger ->
  strict pinned schema-1.0 runtime ledger with printed SHA-256 pin).

## Runtime evidence dependencies (fail-closed)

| Variable | Artifact | Required |
|---|---|---|
| `NEPSE_EVIDENCE_DATABASE` | Approved evidence store (OHLCV + `sector_membership` records) | yes |
| `NEPSE_QUARANTINE_LEDGER` + `_SHA256` | Pinned quarantine overlay | yes |
| `NEPSE_SECURITY_MASTER_JSON` | Post-admission security master | yes |
| `NEPSE_SECURITY_MASTER_PROVENANCE_JSON` + `_SHA256` | `artifact_provenance.v1` sidecar; required before flagged records resolve | yes when flags present |
| `NEPSE_RUNTIME_GENERATION_JSON` + `_SHA256` | `runtime_generation_manifest.v1` mixed-generation boundary | optional |
| `NEPSE_CORPORATE_ACTIONS_JSON` | Post-admission corporate actions | no (review-only) |
| `NEPSE_SMTP/SMS/PUSH_CONFIG` | Provider credentials | no |
| `NEPSE_APPROVAL_KEY` (+ `--approval-authorities` registry pin) | `p150.approval.v1` HMAC trust anchor for signed admission/resolution decisions — provisioning-time only, key file must live outside the repo | required only when manifests carry decision entries |

Until all three core dependencies are pinned, verified valuations
correctly report `unavailable`; the system never fabricates prices.

## Database migrations, backup and rollback

- Portfolio DB (`NEPSE_PORTFOLIO_DB`, SQLite): schema is created
  idempotently at connect (`CREATE TABLE IF NOT EXISTS`); additive
  columns are applied via `PRAGMA table_info` guards (`deleted_at`,
  `ledger_sequence`); interrupted sequence backfill self-repairs on next
  connect. Outbox migration (`_migrate_outbox`) preserves queued rows.
  Rollback = restore the SQLite file; dropping `portfolio_*` /
  `notification_*` tables loses only user-entered accounting data.
- Backup: consistent copy via `sqlite3 <db> ".backup <dest>"` or service
  stop + file copy; verify by opening the copy and running the portfolio
  suite against it. Evidence DB (DuckDB) is append-only — restore via
  `docs/P4_27_EVIDENCE_BACKUP_RESTORE.md`.
- Config rollback: unsetting any core dependency returns the boundary to
  fail-closed `unavailable`; pending notifications for disabled
  destinations are cancelled automatically. Code rollback = revert to
  merge-base; no data migration needed (additive schema only).

## Independent acceptance checklist (for reviewers)

- [ ] Diff review of `backend/app/portfolio_*.py`, `evidence_store.py`,
      `evidence_runtime_config.py`, `main.py` route ordering.
- [ ] Confirm no caller-supplied `verified` flag, price or sector map is
      ever trusted (POST bodies accept evidence IDs only).
- [ ] Confirm quarantine/rights/identity failures are fail-closed.
- [ ] Confirm partial valuation is never reported as complete
      (`partial_market_value` separation).
- [ ] Confirm outbox claims are atomic and simulated != delivered.
- [ ] Confirm owner isolation on every route (cross-owner → 404).
- [ ] Re-run backend suite + frontend suites on the exact head.
- [ ] Verify hosted CI check-runs on the exact head SHA.
- [ ] Confirm production provisioning remains an ops task; no
      provisional evidence was admitted by this PR.

## Release-critical PR dependency manifest

| PR | Repo | Head (verified 2026-12-01) | State | Mergeable | Relationship to #522 |
|---|---|---|---|---|---|
| #522 | scanner | `c451ac29` | open | yes | this PR — no dependencies on others |
| #469 | scanner | `e86b94de` | open, draft | yes | lifecycle/calendar evidence; independent |
| #471 | scanner | `3cc95909` | open, draft | yes | lifecycle corroboration; independent |
| #523 | scanner | `a4bed743` | open, draft | yes | HRL quarantine fixtures; independent |
| #525 | scanner | `f8913388` | open | yes | P01 staged-archive session evidence; independent |
| #526 | scanner | `78ff5f11` | open | yes | Docker persistence drill; independent |
| #527 | scanner | `10806c11` | open | yes | backup retention/restore-drill port; independent |
| #529 | scanner | `1095f96d` | open | yes | P141 NIMB/SAIL/OLI provenance; independent |
| #3 | master-data | `70707c9d` | open | yes | P131 lifecycle sweep; future artifact source for #522 deps |
| #8 | master-data | `e1502788` | open | yes | P150 final HMAC handoff (`p150.approval.v1` signed decisions + `p150.approval_authorities.v1` registry, currently empty; impl `4fcaddca`) + corrected reference bundle (SHA-256 `240d6e47…`, all 10 handoff digests verified) + synthetic fixture generator — consumed by #522; producer-signed fixtures verified end-to-end; real manifests authorize 0 records |
| #533 | scanner | — | **404, does not exist** | — | removed from backlog |

Recommended order: merge by dependency, not PR number. #522 has no hard
dependency on any listed PR; #469/#471/#523 are draft and should complete
their own review cycles. Master-data PR #3 feeds future security-master
artifacts consumed by #522's fail-closed boundary. Master-data PR #8
(`6a174e85`) supplies the P150 HMAC-signed authorization manifests +
corrected reference bundle already consumed by #522 — its committed
authority registry is empty (`authorities: []`), so #522 remains
review-only regardless of merge order. Producer-consumer acceptance
re-run against final head `e1502788` (handoff docs + fixture
generator only; artifact bytes identical to `6a174e85`, all 10
handoff digests verified): 28/28 artifact digests verified, 281
security-master records, 6,501 CA candidates rejected, authorization
`review_only`, `integration_result: passed`. Agent 1's synthetic
fixture generator (`tools/p150_synthetic_approval_fixtures.py`)
produces producer-signed admission + quarantine decisions that the
consumer loaders accept; wrong key, empty registry and missing key
all fail closed. Heads re-verified 2026-12-01 via GitHub API; all
listed PRs remain open and mergeable.
