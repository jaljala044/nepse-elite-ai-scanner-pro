# P0 Browser-Acceptance Recovery — Agent 4 evidence (2026-12-04)

Branch `agent4/p0-browser-acceptance` @ base `263bcf79` (Agent 9 PR #566 head).
Budget $0. No production activation. `admitted_records=0` semantics unchanged.

## Root cause of the browser-acceptance regression

**QA-A9-04 confirmed live at `263bcf79`: the application cannot boot.**

```
$ cd backend && PYTHONPATH=. python3 -c "import app.main"
ImportError: cannot import name 'consume_release_bundle' from
'app.canonical_history_consumer'
```

`backend/app/main.py:31` imports `consume_release_bundle`,
`GenerationEligibilityError`, `GenerationIntegrityError` — none of which
exist in `backend/app/canonical_history_consumer.py` or anywhere in the
repo (verified across all branches). Commit `263bcf79` wired the
`/v1/research/consumer/import` endpoint to a function that was never
implemented. Consequence: uvicorn crashes at startup →
`/health` never responds → the `browser-acceptance` CI job fails at the
health wait, and every Playwright spec is unreachable.

This is an **application-level defect owned by Agent 9** — the missing
consumer runtime implementation. Per scope, Agent 4 did not modify the
core runtime consumer.

## Second defect — FIXED on this branch (T05)

**Service-worker registration returned 401 in `NEPSE_DEPLOYMENT_MODE=private`
direct-backend deployments.** Browsers cannot attach custom headers
(`x-nepse-proxy-secret`, `x-nepse-subject`) to service-worker script or
update requests, so `navigator.serviceWorker.register("sw.js")` failed
with 401 whenever the auth middleware guarded `/terminal/sw.js`.

**Fix (`backend/app/main.py`):** `_is_public_shell_asset()` exempts only
GET/HEAD requests under `/terminal/` that resolve to a real file inside
`NEPSE_PUBLIC_FRONTEND`. Verified live in private mode:

- `GET /terminal/sw.js`, `/terminal/index.html`, `/terminal/app.js` → 200 unauthenticated
- `GET /v1/research/readiness` → 401 unauthenticated / 200 with valid headers
- `POST /terminal/x` → 401; `GET /terminal/../v1/...` traversal → 401
- API auth, private-data `no-store`, and per-profile cache isolation unchanged
- SW fetch handler never intercepts `/v1/*` (outside `/terminal/` scope) — no private data enters the shell cache

**Private-mode full-suite acceptance is NOT certified by this evidence.**
The recorded run used the pre-fix backend commit and reports 4/5 PWA
resilience tests failing in private mode. The shell-asset exemption is
implemented in this branch, but it must be rerun against the exact PR
head before any private-mode pass is claimed. The 51/51 existing suite
and 5/5 PWA results below apply only to the documented open-mode run.

Security review for Agent 10: the exemption exposes only the static
public-build shell (JS/CSS/icons/manifest — no user data). If a stricter
topology is required, alternative is serving the shell through the
Caddy-fronted path only.

## Environment resolution (local, reproducible, $0)

| Component | Resolution |
|---|---|
| Node.js | standalone `node-v22.20.0-darwin-x64` tarball (no admin/brew needed) |
| Playwright | `@playwright/test@1.65.1` (pinned; 1.65.2 is <7 days old) |
| Browser | `channel: "chrome"` → system Google Chrome; Playwright's bundled Chromium refuses macOS 12 (`does not support chromium on mac12`) |
| Python | host 3.15.2 — all `backend/requirements.txt` imports verified OK after `pip install pytz`; isolated env recommended. Dockerfile already pins `python:3.12-slim` |

## Executed browser evidence

Backend for the run: worktree at `263bcf79~1` (`8156ef95`, the commit
immediately before the broken import — research endpoints unchanged;
documented approximation because `263bcf79` itself cannot boot).
Frontend build: `263bcf79` `frontend/public-build` (npm check + build clean).

- **Full existing suite: 51/51 PASS** (3.6 min, desktop/tablet/mobile):
  app shell, research-only banner, honest connection states, all-section
  navigation, portfolio/chart/broker/scanner/v31-research/reliability/
  unified-coverage/integrity/universe sections, symbol filtering,
  API-failure honest error states, candidate profile+chart evidence
  matching, intraday candle endpoint incl. `unsupported_interval`
  refusal, rapid symbol-switch stale-response guard, unknown-symbol
  refusal, unauthenticated 401.
- **New `e2e/pwa-resilience.spec.mjs` (5 tests):**
  - open mode: **5/5 PASS** — SW registers/activates, offline reload
    renders cached shell with honest degraded state (never stale data as
    current), reconnection restores definite API state, single
    versioned shell cache (stale caches deleted on activate),
    RESEARCH ONLY / production Disabled / AI OFF / ranking OFF on
    desktop + mobile.
  - private mode: **4/5 FAIL** — `sw.js` 401 (defect above); the
    research-only labels test passes in both modes.

## Coverage map vs. required scenarios

| Scenario | Evidence |
|---|---|
| Offline operation | pwa-resilience spec, open mode PASS; private mode revalidation pending |
| Reconnection | pwa-resilience spec, open mode PASS; private mode revalidation pending |
| Service-worker updates | single-cache + `registration.update()` assertions PASS in open mode; private mode revalidation pending |
| Stale-cache rendering | offline reload → cached shell + honest degraded labels PASS in open mode; private mode revalidation pending |
| Mobile/desktop layouts | staging.spec + staging-sections.spec PASS (1440/768/390) |
| Historical chart rendering | open-symbol candidate-history + intraday endpoint tests PASS |
| Research-only / certified labels | pwa-resilience labels test + existing specs PASS |

## CI fix delivered

`.github/workflows/staging-deployment.yml` → `browser-acceptance` job:
`@playwright/test` pinned `1.65.1` (was unpinned `npm install`),
`npx playwright --version` logged, `pwa-resilience.spec.mjs` added to
the executed spec list.

## Blockers handed to Agent 9

1. Implement `consume_release_bundle` + `GenerationEligibilityError` +
   `GenerationIntegrityError` in `canonical_history_consumer.py` (or
   correct the import) — app cannot boot at `263bcf79`.
2. Re-run the private-mode browser suite on the exact current PR head.
   The static-shell exemption is present, but no new exact-head private
   browser result is recorded in this document.
