# Frontend quality & resilience qualification — report

Date: 2026-12-08 (harness review fixes 2026-12-17) · Branch: `agent3/frontend-quality-qualification` ·
Base: PR #608 head `05bd8932` · Harness: `frontend/qualification/qualify.cjs`
(Chromium via CDP, synthetic `/v1` fixtures) + headless Firefox screenshots.

**Result: 24/24 scenarios PASS, 0 uncaught runtime exceptions.** The
`pageErrors` array in the results JSON holds expected console network-error
entries from the injected synthetic HTTP 404/500/502 failures, not app
exceptions. Full machine-readable output: `results/qualification-results.json`;
screenshots in `results/` and `results/firefox/`.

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
  names, 0 images missing `alt`, 0 `svg[role=img]` missing labels, all 39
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
  `results/qualification-results.json`): DCL 156 ms, load event 356 ms,
  transfer ≈29 KB (brotli-less local), JS heap ≈3 MB, DOM ≈23.6 k nodes
  (dominated by a deliberate 2000-row synthetic coverage table ≈20 k nodes).
- Longtasks on load (that run): `[204, 56]` ms. Earlier runs recorded
  `[616, 159]`, `[192]`, one 505 ms task or one 208 ms task; values vary per run,
  so only the recorded run is claimed.
- Chart: 10 consecutive loads of exactly 400 synthetic candles —
  400–1600 ms per render (SVG, 258 nodes); one post-load heap sample (2 MB).
  **Leak qualification is unmeasured**: the harness captures only one heap
  sample after the load cycles, so it does not measure heap growth.
- API inventory: ~16 distinct endpoints per load; `/v1/symbols` fetched by both
  `app.js` and `phase1-shell.js` (duplicate call per load — observation only;
  phase1-shell is Agent-1 lane, not modified).
- PWA: `caches` inspection — **0 API responses cached**; all fetches use
  `cache:"no-store"` + `AbortSignal.timeout`.

## 5. Implementation changes

- `frontend/styles.css` + `frontend/public-build/styles.css`:
  `:focus-visible` outline extended to `select`, `textarea`, `summary`
  (WCAG 2.4.7 focus-visible defect).
- `frontend/styles.css` + `frontend/public-build/styles.css` (2026-12-17):
  320 px horizontal overflow fixed — `.v31-grid`/`.sd-grid` use
  `minmax(min(320px,100%),1fr)` and `input,select,textarea{max-width:100%}`.
- `frontend/qualification/qualify-webkit.cjs` + hosted
  `.github/workflows/frontend-webkit-qualification.yml`: Playwright WebKit
  qualification (layout, a11y, keyboard, resilience, PWA cache, page errors)
  on the same synthetic mock server, run on a free hosted Ubuntu runner.
- `frontend/qualification/` (new, test tooling — not shipped in public-build):
  `qualify.cjs` harness, `probe-focus.cjs`, `README.md`, `results/` evidence.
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
  repositories, no macOS administrator rights). The script was smoke-tested on
  the same mock server with Playwright Chromium on this host (13/13 PASS); the
  WebKit result comes only from the hosted job and is not claimed here until
  that job runs green on the final commit.
- **Firefox**: headless screenshot smoke only (320/768/1440 px); no DOM/CDP
  automation without Playwright (not installed; $0 budget).
- **Lighthouse**: not installed; equivalent metrics collected via CDP.
- Playwright suite (`research-workspace.browser.cjs`) still requires its
  Chromium build — hosted/staging acceptance remains with Agent 9.
