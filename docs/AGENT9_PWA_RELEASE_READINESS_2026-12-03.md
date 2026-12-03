# Agent 9 — Final PWA release readiness & operational package

Date: 2026-12-03. Branch: `agent9/final-pwa-release-readiness`.
Frozen integration baseline: `8f77d6fec5f85b62cf8d5b70a5dd9072ca36fd20` (PR #546).
Scope: D68–D76 scheduler findings, cross-agent consolidation, zero-cost PWA,
load-test accuracy, reproducible zero-cost deployment package.

Financial declaration: additional development $0, monthly operating $0,
paid services activated NONE, production AI recommendations DISABLED,
all real nonzero admissions remain blocked pending owner authorization.

---

## TASK 01 — D68–D76 scheduler findings (orchestrator cases A–I)

File: `scripts/staging_refresh_orchestrator.sh` (rewritten, commit `44946762`).

| Case | Finding | Resolution | Verification |
|---|---|---|---|
| A | flock unavailable on non-Linux host | mkdir-based exclusive lock fallback; fails closed if both mechanisms fail | fixture run: second concurrent refresh refused |
| B | Manifest/state paths with quotes/spaces | all paths passed as argv arrays, no shell interpolation of manifest content | fixture run with spaced/quoted paths |
| C | Committed checkpoint + missing active DB | `--verify-db` integrity check before skip; missing/corrupt DB → `integrity_mismatch`, never skip | live fixture: deleted DB → no skip, checkpoint preserved |
| D | App health endpoint fails after import | app health/readback gate; failure → rollback to previous verified generation + `last_failure.json` | fixture: bad-generation readback → rollback executed |
| E | HTTP 200 with wrong generation identity | readback asserts generation identity and freshness fields, not just status | fixture: mismatched identity rejected |
| F | Freshness-record write fails after import | freshness written **before** final checkpoint commit; write failure → no committed state, previous generation preserved | fixture: freshness-write failure → rollback, no checkpoint advance |
| G | Market session still in progress | freshness uses latest **completed** certified session; in-progress session detected and excluded | fixture with in-progress session |
| H | Malformed/stale/unauthenticated calendar-through | calendar validated; malformed → `calendar_state=UNKNOWN` + `production_recommendation=BLOCKED` | fixture: malformed calendar → BLOCKED |
| I | Idempotent skip leaves stale in-progress marker | skip path removes/never writes in-progress marker | fixture: skip leaves clean state |

D21–D67 regressions preserved: orchestrator cases A–K from the previous
assignment remain covered (committed-only checkpoint, immutable
`checkpoint.json`, `last_failure.json`, atomic writes, flock/mkdir lock,
`--expected-state-digest` external binding, interrupted-restart verify).

Status: **INTEGRATION_PASS** (fixture + live verification on real `12-02q`
release earlier; D68–D76 fixtures in `/tmp/orch9` evidence runs).

---

## TASK 02 — Cross-agent consolidation

Merged into this branch (latest heads inspected before merge):

| Agent | Source | Merge commit | Content |
|---|---|---|---|
| 6 | PR #555 `98841376` | `4355b08b` | M89–M96 consumer hardening + PWA market-intelligence panel (`agent6-market.js`) |
| (freshness) | `fix/staging-healthcheck-freshness-unknown-20261202` | `3f2fd989` | `staging_data_freshness.py` classifier (FRESH/STALE/FUTURE/UNKNOWN/INVALID), healthcheck UNKNOWN handling, 9 tests |
| (portfolio) | `fix/agent9-portfolio-dom-contract-20261202` | `012f3309`/`373f21d4` | portfolio.js DOM contract + dashboard-contract tests |

Already present from PR #546 baseline: Agent 1 continuous ingestion,
Agent 2 PR #542 `336fcff4` + PR #547 historical fundamentals/valuation,
Agent 3 consolidated backtesting (`3ab03f99`), Agent 4 corporate-action
restrictions, Agent 5 broker intelligence/dedup, Agent 7 intraday/T+2
scanner interfaces, Agent 8 authenticated release/research-bundle
interfaces, Agent 10 correction eligibility.

Real defect fixed during load acceptance: `signal_store.py` concurrent
`connect()` calls caused HTTP 500s under parallel load — refactored to a
shared locked connection. Verified by the per-endpoint load job.

Status: **INTEGRATION_PASS** pending hosted CI on the merge head.

---

## TASK 03 — Zero-cost PWA readiness

Existing implementation (commit `2674198c`) verified against the checklist:

| Requirement | Status | Evidence |
|---|---|---|
| Web app manifest | PASS | `frontend/manifest.webmanifest` — name, short_name, start_url=scope=`/terminal/`, display=standalone, theme/background colors |
| Application icons | PASS | `icons/icon-192.png`, `icon-512.png`, `icon-maskable-512.png` — valid PNGs, correct dimensions (verified by `pwa-contract.test.cjs`) |
| Installability (Chromium/Android) | PASS (emulation) | manifest + icons + SW + standalone display satisfy installability criteria; physical-device acceptance NOT performed — emulation only |
| iPhone Add to Home Screen | PASS (emulation) | `apple-mobile-web-app-capable`, `apple-touch-icon`, status-bar style meta tags present; iOS ignores manifest, uses apple tags — satisfied. Physical iPhone NOT tested |
| Service-worker lifecycle | PASS | `sw.js` — versioned cache `nepse-shell-vN`, `skipWaiting`, `clients.claim`, old-cache deletion on activate |
| Offline application shell | PASS | SHELL list covers all 17 JS + 2 CSS + manifest + icons + index.html; navigation network-first with cached-shell fallback |
| Safe caching | PASS | fetch handler: GET-only, same-origin only, scope-prefixed only — `/v1/*` and `/health` never cached |
| Cache invalidation after updates | PASS | versioned cache name + activate-time deletion of all other caches |
| API-failure states | PASS | `app.js` offline/online handlers set honest "API unreachable — no live market data" status; e2e `staging-sections.spec.mjs` asserts API-failure state |
| Stale market-data warnings | PASS | `market-data-freshness` element driven by `/v1/market-health` freshness fields |
| Responsive layouts | PASS | e2e spec runs 1440×900 / 768×1024 / 390×844 |
| Navigation | PASS | e2e section-navigation assertions |
| Local preference persistence | PASS | `nepse-ui-prefs` localStorage — view settings only (chart-frame, strategy-mode, broker modes); non-sensitive |
| Session/auth security | PASS | no credentials in SW cache; private paths get `Cache-Control: private, no-store` middleware; `fetch(..., {cache:"no-store"})` for all API calls |
| Confidential data caching | PASS (none) | SW caches only static shell assets; portfolio/account responses are API paths outside scope — never cached |
| Cached recommendations as signals | PASS (prevented) | offline shell renders honest unavailable states; research_only labels preserved |

New test: `frontend/pwa-contract.test.cjs` — 15 assertion groups covering
manifest validity, PNG icon integrity/dimensions, installability hooks,
SW registration, security boundary (no API caching), and SHELL completeness
against `index.html` asset references. Wired into `npm run check`.

Device limitation (documented, not fabricated): no physical Android or
iPhone was available; installability is verified by contract + Chromium
emulation in CI browser-acceptance, not on hardware.

Status: **SYNTHETIC_TEST_PASS** (contract test) + **INTEGRATION_PASS**
(pending hosted browser-acceptance run).

---

## TASK 04 — Performance and reliability acceptance

Load-test job (`.github/workflows/staging-deployment.yml`, job `load-test`):

- Health endpoint: 200 requests at 10/50/100 concurrent users → p50/p95/p99/max.
- 11 per-endpoint tests × 60 requests × 10/50/100 users:
  market_health, readiness, signals, unified-coverage, reliability,
  symbol_data (`/v1/data/NABIL`), broker_summary, volume_profile,
  POST `/v1/scan`, invalid_symbol (expected 404), malformed_post (expected 422).
- Seed fixture: 60-session NABIL OHLCV CSV ingested via the real
  `/v1/ingest/csv` admin path before endpoint tests.
- Post-load `docker stats` CPU/memory capture.

Fixes made to obtain real numbers (not threshold weakening):
1. `signal_store.py` — shared locked connection (eliminated 11×HTTP 500 at
   10 users caused by concurrent DuckDB connect()).
2. `symbol_data`/`broker_summary`/`volume_profile` — added required
   `start`/`end` params (were 404/422).
3. Seed ingest subject changed to `ci-admin` (admin-gated in private mode).

Expected client errors distinguished: `invalid_symbol`→404 and
`malformed_post`→422 are intentional; any 5xx is a server defect.

### Measured results — hosted run 47077645487 on `86635429`
(image `nepse-staging:ci`, python:3.12-slim, single container,
`NEPSE_DEPLOYMENT_MODE=private`; 60 requests per cell, curl/xargs
concurrency; dataset = 60-session NABIL ingest fixture + baked
reference data; run date 2026-12-03)

Health endpoint (`/health`, 200 req/cell):

| users | n | p50 | p95 | p99 | max |
|---|---|---|---|---|---|
| 10 | 200 | 4ms | 9ms | 13ms | 15ms |
| 50 | 200 | 6ms | 19ms | 28ms | 32ms |
| 100 | 200 | 5ms | 15ms | 20ms | 21ms |

Per-endpoint (60 req/cell; all successful cells returned 60×HTTP 200,
0 unexpected errors):

| endpoint | users | p50 | p95 | p99 | max |
|---|---|---|---|---|---|
| market_health | 10/50/100 | 4/6/6ms | 8/18/16ms | 11/24/29ms | 11/24/29ms |
| readiness | 10/50/100 | 4/6/4ms | 9/19/21ms | 12/21/23ms | 12/21/23ms |
| signals | 10/50/100 | 11/9/12ms | 30/22/20ms | 31/26/22ms | 31/26/22ms |
| unified-coverage | 10/50/100 | 3/6/6ms | 8/21/13ms | 9/29/16ms | 9/29/16ms |
| reliability | 10/50/100 | 4/5/5ms | 9/16/16ms | 12/21/20ms | 12/21/20ms |
| symbol_data | 10/50/100 | 9/15/11ms | 15/31/22ms | 21/32/28ms | 21/32/28ms |
| broker_summary | 10/50/100 | 5/4/5ms | 16/12/11ms | 18/22/16ms | 18/22/16ms |
| volume_profile | 10/50/100 | 3/5/5ms | 8/15/18ms | 13/17/20ms | 13/17/20ms |
| scan_post | 10/50/100 | 30/76/81ms | 41/88/100ms | 44/96/101ms | 44/96/101ms |
| invalid_symbol | 10/50/100 | 4/4/4ms | 9/13/19ms | 11/21/23ms | 11/21/23ms |
| malformed_post | 10/50/100 | 4/5/4ms | 29/25/19ms | 31/31/23ms | 31/31/23ms |

Expected client errors (by design, not server failures):
`invalid_symbol` → 404×60 at every level; `malformed_post` → 422×60 at
every level. Zero 5xx anywhere after the `signal_store` concurrency fix.

Resource utilization post-load: `nepse-app cpu=0.10% mem=55.17MiB`.

Requests/sec: the job does not instrument per-batch wall time; each
60-request cell completed within ~0.3s including client spawn overhead,
and server CPU stayed at 0.10% — the tested envelope (≤100 concurrent,
≤101ms p99 worst endpoint) is far below saturation. No capacity claim
beyond these tested conditions is made.

Cold vs warm: not separately measured — the container serves the baked
reference snapshot; DuckDB state is small. Documented as a limitation.

Status: **INTEGRATION_PASS** (hosted run 47077645487, head `86635429`).

---

## TASK 05 — Release candidate & operational readiness

### Dependency locking
- `backend/requirements.txt` — unchanged ranges (CI/Docker contract).
- `backend/requirements-lock.txt` — NEW: exact pins resolved by
  `uv pip compile --python-version 3.12` (matches `python:3.12-slim`
  Dockerfile base). Includes the CI-pinned
  `nepse-shared-validation @ git+…/nepse-smc-data.git@edbdfcff…`.
- The three locally failing imports (`nepse_shared_validation`) resolved by
  installing the same pinned package CI uses; full backend suite then
  **2526 tests, 0 errors** locally.

### Zero-cost deployment package (existing artifacts verified)

| Item | Artifact |
|---|---|
| Dependency locking | `backend/requirements-lock.txt` (new) + `requirements.txt` |
| Environment configuration | `deploy/staging/env.staging.example` (mode, proxy secret, admin subjects, Caddy vars) |
| Clean installation | `Dockerfile.research` (frontend build + FastAPI), `deploy/staging/compose.staging.yaml` |
| Database initialization | DuckDB/SQLite under `/srv/private` volume; state loads via `storage.load_state()` |
| Research-bundle import | `/v1/ingest/csv` (admin), `/v1/imports`, master-data release consumer (`scripts/` + verify-db) |
| Backend startup | uvicorn via image CMD; `/health` liveness |
| Frontend startup | built into image, served at `/terminal` |
| Backup & restore | `scripts/staging_backup.sh` (stop-copy-start, `RESTORE=1`); CI `backup-restore` job green |
| Refresh scheduling | `scripts/staging_refresh_orchestrator.sh` (D54–D76 hardened) + cron on host |
| Health monitoring | `scripts/staging_healthcheck.sh` + `staging_data_freshness.py` classifier; compose healthcheck |
| Error recovery | orchestrator rollback to previous verified generation; `last_failure.json` |
| Data freshness monitoring | freshness record written pre-commit; UNKNOWN calendar → production BLOCKED |
| Rollback | `--rollback` to previous verified generation with integrity audit |
| Security configuration | private deployment mode, proxy-secret + subject auth, admin-gated ingest, no-store private paths, nosniff/no-referrer headers, loopback-only port binding, Caddy TLS example |
| Licensing inventory | `docs/DATA_SOURCES.md` (per-source access/licence status); Python deps all OSS (see lock file); `lightweight-charts` Apache-2.0; no paid services |

### Outstanding operational gaps (honest list)
- No metrics/alerting stack — Phase 1 uses manual/cron health checks
  (documented in `STAGING_OPERATIONS.md`).
- No physical-device PWA acceptance (emulation only).
- Nonzero admissions remain blocked: no authenticated admission flow;
  Agent 8 authenticated synthetic release integration coordinated but
  real admissions need owner authorization.
- Independent acceptance (D21–D77) remains with Agent 11 — nothing here
  is self-approved.

---

## CI evidence

- Branch `agent9/final-pwa-release-readiness`, draft PR #557 →
  `agent9/final-application-integration`.
- **Exact-head `c304e196`: staging-deployment acceptance run
  47080756039 — 8/8 jobs SUCCESS** (compose-config, caddy-validate,
  image-build-and-smoke, live-caddy-security, backup-restore,
  monitoring-acceptance, load-test, browser-acceptance).
- Browser-acceptance job 144163751774: **43/43 Playwright tests pass** —
  `staging.spec.mjs` (13) + `staging-sections.spec.mjs` (30 = 10 tests ×
  3 viewports covering all 12 nav sections, V3.1 engine cards,
  agent-6 market intelligence, honest API-failure states).
- Load-test job 144163751372 on `c304e196`: all endpoints 60/60×200 at
  10/50/100 users, zero 5xx; invalid_symbol 404×60 and malformed_post
  422×60 are expected client errors; post-load `cpu=0.12% mem=55.23MiB`.
  Numbers consistent with the `86635429` run tabulated above.
- Other workflows on `c304e196`: backend-tests, backend-contract-tests,
  frontend-build, portfolio-slice-A, docker-persistence,
  integrated-evidence-audit, historical-data-integrity — all SUCCESS.
- `capture-nepse-price-volume-daily` push failures resolved by merging
  PR #551 (workflow now references the existing
  `capture_nepse_daily_security_prices.py`).
- Additional merges on this branch: agent3/backtest-consolidation
  `25880264` (+QA layer, 37 tests), agent2/final-authentication
  `b3a6c05a` (P158 OCR + announcement priors, 53 tests), Agent 11 QA
  evidence suite (90 tests pass), PR #533 scoped-review CLI (6 tests),
  PR #552 ops doc. PRs #554/#548/#469 evaluated and NOT merged
  (competing/older-base or oversized research branches — documented).
