# Frontend quality & resilience qualification — report

Date: 2026-12-08 (harness review fixes 2026-12-17) · Branch: `agent3/frontend-quality-qualification` ·
Base: PR #608 head `05bd8932` (plus deterministic test-clock fixes `ea028015`,
`cec791dc`, `e6edcdc3` merged in `67e65b8c`) · Harness:
`frontend/qualification/qualify.cjs` (Chromium via CDP, synthetic `/v1`
fixtures) + headless Firefox screenshots + `qualify-webkit.cjs` (Playwright
WebKit, hosted Ubuntu job, 13/13 PASS on `4067aeb2`).

**Historical result: 24/24 scenarios PASS.** The historical results artifact
does not separate `Runtime.exceptionThrown` events from console error entries,
so it does **not** establish a zero uncaught-runtime-exception count. The
updated harness now records the complete runtime-exception collection
separately from console diagnostics and fails qualification if any uncaught
runtime exception occurs. Full machine-readable output:
`results/qualification-results.json`; screenshots in `results/` and
`results/firefox/`.

## 1. Cross-browser / layout

| Width | Chromium overflowX | Firefox smoke | Notes |
|---|---|---|---|
| 320 px | 0 | screenshot OK | mobile-nav fixed bottom, ≥40 px targets |
| 390 px | 0 | — | touch-nav scenario PASS |
| 768 px | 0 | screenshot OK | tablet breakpoint clean |
| 1024 px | 0 | — | |
| 1440 px | 0 | screenshot OK | desktop nav + metrics grid |

- **DEFECT FOUND + FIXED (2026-12-17, Playwright desktop viewport at 320 px)**:
  `.v31-grid` and `.sd-grid` used `minmax(320px,1fr)`, and `input[type=file]` /
  `select` kept intrinsic widths, so a 320 px viewport scrolled horizontally by
  33 px (`.v31-card` contents at 320 + page padding; file inputs). The CDP
  harness did not show it because mobile emulation (`width=device-width`)
  expanded the layout viewport to the content width (353 px). Fixed with
  `minmax(min(320px,100%),1fr)` and `input,select,textarea{max-width:100%}` in
  `styles.css` + `public-build/styles.css`. Re-measured: overflowX 0 at all five
  widths in a desktop (non-mobile) viewport.
- **Follow-up defect found by hosted WebKit at 320 px**: `SELECT#chart-tool`
  inside `.chart-toolbar` (label `white-space:nowrap`) pushed the toolbar 18 px
  past the viewport in WebKit. Fixed with `.v31-grid>*,.sd-grid>*,
  .dashboard-grid>*{min-width:0}`, `.chart-toolbar label{max-width:100%}` and
  `input,select,textarea{max-width:100%;min-width:0}`. Hosted WebKit then
  passed 320 px: 13/13 WebKit scenarios PASS.
- No horizontal page overflow at any width; no element escapes the viewport
  (the only wide elements are intentionally `overflow-x:auto` table/chart
  containers).
- Both `.desktop-nav` (17-link index, `overflow-x:auto`) and `.mobile-nav`
  (fixed bottom, 5 destinations) render at ≤768 px by design — the desktop nav
  scrolls inside its own box, the mobile nav provides thumb-reach actions.
  Recorded as an observation, not a defect (hiding it would remove links to
  12 sections on mobile).
- Chart: `#price-chart` SVG uses `viewBox` + `width:100%` → scales 320→1440 px
  without overflow; 10 load cycles stable (see §4).

## 2. Accessibility (WCAG 2.2 AA targeted checks)

- **Names/roles (4.1.2)**: 0 buttons without accessible names, 0 links without
  names, 0 images missing `alt`, 0 `svg[role=img]` missing labels, all 31
  visible inputs labelled (0 placeholder-only). `lang="en"`, viewport meta set.
- **Contrast (1.4.3)**: 400 sampled text elements — **0 failures** at 4.5:1
  (3:1 large-text) against effective backgrounds.
- **Keyboard (2.1.1/2.4.7)**: 25-step Tab traversal — focus never stuck on
  `body`, reaches search → symbol button → nav in order. Focus indicators
  verified on every stop (0 stops without an indicator; the scenario now
  fails if any stop lacks one). Changed control types are checked separately:
  10 visible `select` (3 sampled), 2 `summary`, 0 `textarea` on the page —
  0 missing focus indicators.
- **DEFECT FOUND + FIXED**: `select`, `textarea` and `summary` elements had no
  `:focus-visible` rule (only `button/input/a` did) — keyboard users got no
  visible indicator on every dropdown and `<details>` disclosure.
  `styles.css` selector extended; verified 1→0 missing indicators.
  (`input[type=date]` transiently drops `:focus-visible` inside Chrome's
  shadow-DOM date segments — UA behavior, indicator present on entry; harness
  metric refined to count only elements still matching `:focus`.)
- Tables: 10 rendered tables all use `<th>` headers (41 header cells); live
  tables ship with `scope`-less but correct thead/tbody structure.
- Live regions: `role="status"`/`aria-live="polite"` present on connection,
  live status, portfolio, financial, scanner, chart readout — loading/error
  state changes are announced.

## 3. Resilience (synthetic fault injection)

| Scenario | Result |
|---|---|
| HTTP 500 / 502 / 503 / 429 (all endpoints) | PASS — all 4 overview cards `Unavailable`, health `UNKNOWN`, api `OFFLINE`/`DEGRADED`, zero stuck `Loading…` |
| Malformed JSON (`{"`) on `/v1/live/market` | PASS — rejected payload → `Unavailable`, other panels unaffected |
| Truncated/partial JSON | PASS — same |
| Hung endpoint (never responds) | PASS — client `AbortSignal.timeout` fires, `UNKNOWN` reported (~10 s) |
| 1.5 s latency on all API | PASS — full render, DCL unaffected |
| Offline → online (CDP network emulation) | PASS — honest `Unavailable` offline, full recovery on reconnect |
| Stale response (slow OLD vs fast NEW financial-overview) | PASS — superseded request discarded, `Loaded NEW` retained |
| 12 concurrent `/v1/symbols` requests | PASS — all resolve |
| 5 rapid reloads | PASS — no new uncaught page errors (errors from earlier scenarios preserved) |

## 4. Performance (measured, synthetic fixtures)

- Initial load @1440 px (final integrated-commit run, in
  `results/qualification-results.json`): DCL 147 ms, load event 413 ms,
  transfer ≈29 KB (brotli-less local), JS heap ≈3 MB, DOM ≈23.6 k nodes
  (dominated by a deliberate 2000-row synthetic coverage table ≈20 k nodes).
- Longtasks on load (that run): `[272]` ms. Earlier runs recorded `[616, 159]`,
  `[192]`, `[204, 56]`, one 505 ms task or one 208 ms task; values vary per run,
  so only the recorded run is claimed.
- Chart: 10 consecutive loads of exactly 400 synthetic candles —
  991–1003 ms per render (SVG, 258 nodes); initial-load heap sample 2 MB
  and post-chart heap sample 3 MB.
  **Leak qualification is unmeasured**: the harness captures only one heap
  sample after the load cycles, so it does not measure heap growth.
- API inventory: ~16 distinct endpoints per load; `/v1/symbols` fetched by both
  `app.js` and `phase1-shell.js` (duplicate call per load — observation only;
  phase1-shell is Agent-1 lane, not modified).
- PWA: the historical cache inspection did not require an active controlling
  service worker or a populated versioned shell cache. It therefore does not
  independently qualify service-worker cache isolation. The updated WebKit
  harness requires a ready, controlling worker, populated `nepse-shell-*`
  cache containing the app shell, and zero cached API responses; unsupported
  or unexercised checks fail rather than pass.

## 5. Implementation changes

- `frontend/styles.css` + `frontend/public-build/styles.css`:
  `:focus-visible` outline extended to `select`, `textarea`, `summary`
  (WCAG 2.4.7 focus-visible defect).
- `frontend/styles.css` + `frontend/public-build/styles.css` (2026-12-17):
  320 px horizontal overflow fixed — `.v31-grid`/`.sd-grid` use
  `minmax(min(320px,100%),1fr)`; `.v31-grid>*,.sd-grid>*,.dashboard-grid>*{min-width:0}`;
  `.chart-toolbar label{max-width:100%}`;
  `input,select,textarea{max-width:100%;min-width:0}`.
- `frontend/qualification/qualify-webkit.cjs` + hosted
  `.github/workflows/frontend-webkit-qualification.yml`: Playwright WebKit
  qualification (layout, a11y, keyboard, resilience, PWA cache, page errors)
  on the same synthetic mock server, run on a free hosted Ubuntu runner.
- `frontend/qualification/` (new, test tooling — not shipped in public-build):
  `qualify.cjs` harness, `probe-focus.cjs`, `README.md`, `results/` evidence.
  New Chromium and WebKit runs record the checked-out Git commit SHA; historical
  results with `head: null` remain explicitly revision-unbound.
- 2026-12-17 harness review fixes (CodeRabbit findings):
  - `ohlcv()` advances calendar days until exactly `n` (400) trading-day rows
    exist; it no longer returns 286 rows for `n=400`.
  - Keyboard scenario exercises `select`, `textarea` and `summary` focus
    indicators and fails when any stop lacks an indicator.
  - Rapid-navigation scenario no longer clears earlier `pageErrors`.
  - Performance claims above limited to the recorded evidence.
- Base fixture correction (2026-12-17): reused the existing deterministic
  clock fix from commits `3096f897`, `3ae0922d`, `82a80988` (cherry-picked to
  the PR #608 base as `ea028015`, `cec791dc`, `e6edcdc3`; merged into #622 as
  `67e65b8c`). The three test files patch `app.portfolio_evidence._now` only;
  production freshness validation is unchanged, and the stale-record and
  future-date rejection tests still assert rejection.
- No production backend, scoring, historical-data or admission logic touched.
  `admitted_records=0` fixtures only. Agent 1 FE16–FE25 files untouched.

## 6. Blockers / limits (honest)

- **WebKit**: local `safaridriver` requires `safaridriver --enable` (admin),
  and Playwright 1.65 refuses `playwright install webkit` on macOS 12
  (`does not support webkit on mac12`). No local WebKit run.
  **Free hosted option added**: `.github/workflows/frontend-webkit-qualification.yml`
  runs `frontend/qualification/qualify-webkit.cjs` with Playwright WebKit on
  `ubuntu-latest` (`npx playwright install --with-deps webkit`; free for public
  repositories, no macOS administrator rights). Hosted WebKit run on commit
  `4067aeb2`: **13/13 scenarios PASS**
  (https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/50362714713/job/155368685891).
  Local Chromium smoke of the same script also passes 13/13. WebKit-specific
  note: focus on `input[type=date]` lands on UA shadow-DOM segments; the host
  input reports no computed outline for 3 Tab stops, so the check records them
  as `ua-date` stops instead of failures (app `:focus-visible` CSS is still
  present on the input).
- **Firefox**: headless screenshot smoke only (320/768/1440 px); no DOM/CDP
  automation without Playwright (not installed; $0 budget).
- **Lighthouse**: not installed; equivalent metrics collected via CDP.
- Playwright suite (`research-workspace.browser.cjs`) still requires its
  Chromium build — hosted/staging acceptance remains with Agent 9.


## Exact-head follow-up — 2026-12-19

The historical machine-readable run referenced above began at
`2026-12-18T18:41:26Z` and records a single 272 ms long task for that
run. It does not establish a 206 ms + 62 ms split. The same artifact
contains one post-load heap sample only; leak qualification remains
unmeasured.

The page had zero visible `textarea` elements during the earlier run.
The current harness now inserts a temporary, visible test-only textarea
when the application page has none, focuses it under keyboard modality,
checks its computed indicator, and removes only that fixture node. This
tests the changed CSS selector without claiming that the production page
contains a textarea.

The existing `ohlcv()` generator now loops until exactly the requested
number of non-Friday/Saturday rows exists. The keyboard scenario fails on
any missing indicator and preserves all page errors from earlier scenarios.
The latest harness change is at
`f2a463dd246fce867a898af765b8a6eb4213c5a1`; its new hosted CI is required
before treating the added textarea scenario as passed. Historical 24/24
scenario evidence does not qualify that new head.


## CodeRabbit follow-up — 2026-12-19

The latest exact-head review exposed fixture and qualification-evidence gaps.
Corrections are implemented on the follow-up branch; the new exact-head hosted
checks are required before acceptance:

- WebKit workflow now installs the checked-out frontend dependencies and
  rebuilds `frontend/public-build` before running Playwright. It cannot qualify
  stale generated assets.
- WebKit's uncaught-error verdict now checks every page exception from the
  complete run, including layout, accessibility and keyboard scenarios.
- PWA cache isolation now requires a ready and controlling service worker,
  a populated versioned shell cache with `index.html` and `styles.css`, and
  zero API/health cache entries. Unsupported or unexercised states fail.
- Chromium mock fixtures now keep `/v1/symbols` as flat strings while
  `/v1/universe/symbols` returns object entries with the documented
  candidate/history fields. Financial-symbol fixtures now return the
  documented object shape and `symbol_count`.
- The timeout scenario requires the timeout handler's unavailable message,
  settled healthy overview requests, no remaining loading states and an
  elapsed timeout interval; initial `UNKNOWN` placeholders alone cannot pass.
- Runtime exceptions and console diagnostics are stored independently and
  without truncating the exception collection. The historical report's
  unsupported zero-exception claim is withdrawn pending the new run.

- The service-worker shell cache key was bumped from `nepse-shell-v13` to
  `nepse-shell-v14` so the focus/layout stylesheet update and its rollback
  invalidate previously cached shell assets. Activation removes older
  `nepse-shell-*` generations.
