# Agent 9 — Final Release Acceptance Support Package

Date: 2026-12-03
Branch: `agent9/final-pwa-release-readiness`
Baseline: `0a4f0f298b35aa5699f30cb9d0dca0db217e6809` (draft PR #557)

Status legend: INTEGRATION_PASS, SYNTHETIC_TEST_PASS, PENDING_INDEPENDENT_ACCEPTANCE,
BLOCKED_EXTERNAL, READY_FOR_INDEPENDENT_REVIEW.

## TASK 01 — Final dependency integration

Reviewed new artifacts in `/Users/mac/Desktop/Nepse Elite V3.01/Nepse-master-data`
(producer repo) and merged scanner-pro consumer artifacts.

| Agent | PR / head | What it delivers | Action taken |
|-------|-----------|------------------|--------------|
| 1 | PR #66 `edca9e11` | Final historical eligibility + 8,947 turnover corroborations | Verified producer-side only (master-data repo). Research/corroboration data; consumer release contract unchanged. |
| 8 | PR #65 `7291ce41` | Certification stamp v, 83,534 turnover sidecar records | Verified producer-side. Exercised by the authenticated release rehearsal below. |
| 7 | PR #63 `c13a6044` | Corrected transaction chronology + conflict isolation | Verified producer-side. |
| 6 | PR #555 `98841376` | Frozen market intelligence + PWA integration | Already merged (`555/98841376` in this branch). |
| 2 | PR #558 | Confirmed financial-accuracy fixes | Not yet delivered — nothing to integrate. |
| 3 | D-A3-02 settlement repair | Settlement repair when delivered | Backtesting-consolidation merge `d45e0ede` already covers the consolidated engine + QA layer; no new head to merge. |

Test-suite verification on new producer heads (isolated worktrees, `python -m unittest`):
- Agent 1 `edca9e11`: 824 tests OK.
- Agent 7 `c13a6044`: 578 tests OK.
- Agent 8 `7291ce41`: 52 + 31 tests OK.

No unverified research values were incorporated into production datasets.
`admitted_records` remains 0 everywhere.

## TASK 02 — Final authenticated release rehearsal

Continuous synthetic workflow executed end-to-end by
`scripts/release_rehearsal.py` (consumer, this repo) driving Agent 8's
`tools/canonical_release.py` in the producer repo with real HMAC-signed
`p166.v1` approvals through the external keyring
(`NEPSE_OPERATOR_KEYRING`, ephemeral test key — no real owner approval).

Pipeline: sign → admit → build → verify → certify → bundle → consumer typed
import → verify-db → API readback → PWA shell asset check → second
generation → switch → rollback → revocation → tamper-detection.

Result: **24/24 steps PASS** (SYNTHETIC_TEST_PASS).
Evidence: `deploy/staging/evidence/agent9_release_rehearsal_synthetic.json`.
Producer HEAD recorded in evidence:
`7291ce412f8ae59f88adfcff1c81dd1f2fb341df`.
Consumer commit: this branch's HEAD at execution time (see git log).

`admitted_records = 0` throughout; no real owner approvals used.
Reproduce:

```
cd /path/to/nepse-elite-ai-scanner-pro
python3 scripts/release_rehearsal.py \
  --producer-root /path/to/Nepse-master-data \
  --out deploy/staging/evidence/agent9_release_rehearsal_synthetic.json
```

## TASK 03 — Independent acceptance support (Agent 11, D21–D77)

### Reproducible environment

- Python 3.12 venv (CI-identical pins): `backend/requirements-lock.txt`
  (uv-compiled; includes `nepse-shared-validation` pinned to the CI commit
  `edbdfcff33afe0b6711639a0a56cbce0d32ea9fb`).
- Backend: `cd backend && uv pip install -r requirements-lock.txt && uvicorn app.main:app`
- Frontend: use the supported container build, `docker build -f Dockerfile.research -t nepse-staging:local .`. The Dockerfile installs the pinned Node runtime dependencies, runs `npm run check` and `npm run build`, and serves the generated `public-build` through the backend at `/terminal`. There is no `npm run dev` script or committed npm lockfile; do not use `npm ci`/a nonexistent dev script.
- Full suite: `python -m unittest discover` (2526 tests on this branch).

### Browser acceptance (3 viewports)

- Spec: `e2e/staging-sections.spec.mjs` — 12 implemented sections ×
  {1440×900, 768×1024, 390×844}, plus `e2e/pwa-contract.test.cjs` shell checks.
- Executed in CI workflow `browser-acceptance.yml`: **43/43 PASS** on
  `c304e196` (last green exact-head run). Screenshots/traces are CI artifacts.
- Sections covered: dashboard, AI scanner, stock search, candlestick charts,
  technical indicators, SMC/liquidity zones, T+2, swing, positional,
  investment analysis, broker intelligence, sector rotation, market health,
  portfolio, risk management, backtesting, historical fundamentals,
  evidence/data-quality, data freshness, settings.

### Scanner semantics verified

- 8 component weights preserved (`backend/app/scanner_signal_qualification.py`
  `WEIGHTS`: wyckoff 25, minervini 25, relative_strength 15,
  broker_footprint 10, vsa 10, liquidity 5, sector 5, smc 5 = 100).
- 4 trading horizons (`backend/app/backtesting_engine.py` `HORIZONS`:
  t_plus_2, swing, positional, investment).
- Missing evidence vs negative signal: output field
  `missing_or_rejected_component_evidence` + `gate_failures` distinguishes
  absent/rejected component data from scored negatives. Research-only
  candidates are NOT promoted to production BUY — `production_recommendation`
  is BLOCKED whenever integrity or calendar certification fails
  (orchestrator cases F/G/H).

### Load-test artifacts

- Workflow `.github/workflows/staging-deployment.yml` job `load-test`:
  11 endpoints × {10,50,100} users × 60 reqs, per-endpoint ok/err +
  p50/p95/p99/max + `docker stats` CPU/mem. Run 47080756039 numbers are
  tabulated in `docs/AGENT9_PWA_RELEASE_READINESS_2026-12-03.md`.
- D68–D76 scheduler matrix: `docs/AGENT9_D21_D67_ACCEPTANCE_MATRIX_2026-12-03.md`
  extended by the D68–D76 fixes in `scripts/staging_refresh_orchestrator.sh`
  (commit `44946762`).

## TASK 04 — Physical-device acceptance package (owner checklist)

Zero-cost, existing devices only. Browser emulation is NOT physical-device
acceptance — items below must be executed by the owner on real hardware.

### Android (Chrome)

1. Serve the app over HTTPS on the staging URL (existing infra, no new hosting).
2. Chrome → ⋮ → "Add to Home screen" / "Install app".
3. Launch from home-screen icon; confirm standalone window (no URL bar).
4. Airplane-mode launch → offline shell + honest offline banner; no cached
   market data presented as current.
5. Reconnect → app recovers; stale-data warning appears if data is old.
6. Force-close and relaunch → session/prefs persist via localStorage.
7. Deploy a new `frontend/sw.js` version (bump `CACHE_NAME`) → confirm
   update activates on next navigation; API responses never cached.

### iPhone (Safari)

1. Safari → Share → "Add to Home Screen" (no Apple Developer account needed).
2. Launch icon → standalone display; repeat steps 4–7 from Android list.

### Service-worker / caching safety

- SW caches ONLY the versioned app shell (`nepse-shell-v*`); every `/v1/*`
  response is network-only. Confirm in DevTools → Application → Cache Storage.
- Confirm offline page never shows recommendations or prices as current.

### Record results

Owner records PASS/FAIL per item with device model + OS version + date into
`docs/` evidence; Agent 9 marks this PENDING_INDEPENDENT_ACCEPTANCE until then.

## TASK 05 — Final application freeze

- Release candidate branch: `agent9/final-pwa-release-readiness` (PR #557).
  Single consolidated branch — no competing deployment branch will be created.
- Dependency lock retained: `backend/requirements-lock.txt`.
- Immutable release/rollback artifacts retained: producer repo releases +
  `deploy/staging/evidence/agent9_release_integration_2026-12-02q.json`
  (real 20-table, 549,804-row digest-verified import) and
  `agent9_release_rehearsal_synthetic.json`.
- External dependencies documented: authenticated admission requires genuine
  owner authorization; physical-device acceptance pending; Agent 11
  independent acceptance pending for D21–D77.
- Post-freeze policy: only confirmed defect repairs and authorized data
  updates continue. No automatic merge, no public deployment, production AI
  recommendations remain DISABLED.

## Final self-audit notes

- All changed functions in this package were exercised by tests or the live
  rehearsal (24/24) — no documentation-only claims.
- Every reported statistic above is traceable to a CI run ID, evidence JSON,
  or unittest count; nothing fabricated.
- `admitted_records=0` holds across all artifacts.
