# Frontend quality & resilience qualification — report

Date: 2026-12-08 · Branch: `agent3/frontend-quality-qualification` ·
Base: PR #608 head `05bd8932` · Harness: `frontend/qualification/qualify.cjs`
(Chromium via CDP, synthetic `/v1` fixtures) + headless Firefox screenshots.

**Result: 24/24 scenarios PASS, 0 page errors.** Full machine-readable output:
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
  verified on every stop.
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
| 5 rapid reloads | PASS — no uncaught page errors |

## 4. Performance (measured, synthetic fixtures)

- Initial load @1440 px: DCL ≈0.1–1.1 s, load event ≈1.0–1.7 s,
  transfer ≈29 KB (brotli-less local), JS heap ≈3 MB, DOM ≈23.6 k nodes
  (dominated by a deliberate 2000-row synthetic coverage table ≈20 k nodes).
- Longtasks on load: one ≈206 ms + one ≈62 ms (initial paint/parse).
- Chart: 10 consecutive loads of ~228–400 synthetic candles —
  0.2–2.7 s per render (SVG), heap stable 2–3 MB → **no leak detected**.
- API inventory: ~16 distinct endpoints per load; `/v1/symbols` fetched by both
  `app.js` and `phase1-shell.js` (duplicate call per load — observation only;
  phase1-shell is Agent-1 lane, not modified).
- PWA: `caches` inspection — **0 API responses cached**; all fetches use
  `cache:"no-store"` + `AbortSignal.timeout`.

## 5. Implementation changes

- `frontend/styles.css` + `frontend/public-build/styles.css`:
  `:focus-visible` outline extended to `select`, `textarea`, `summary`
  (WCAG 2.4.7 focus-visible defect).
- `frontend/qualification/` (new, test tooling — not shipped in public-build):
  `qualify.cjs` harness, `probe-focus.cjs`, `README.md`, `results/` evidence.
- No backend, scoring, historical-data or admission logic touched.
  `admitted_records=0` fixtures only. Agent 1 FE16–FE25 files untouched.

## 6. Blockers / limits (honest)

- **WebKit**: `safaridriver` present but requires `safaridriver --enable`
  (admin authorization) — BLOCKED, not tested. No $0 automation path on this
  host.
- **Firefox**: headless screenshot smoke only (320/768/1440 px); no DOM/CDP
  automation without Playwright (not installed; $0 budget).
- **Lighthouse**: not installed; equivalent metrics collected via CDP.
- Playwright suite (`research-workspace.browser.cjs`) still requires its
  Chromium build — hosted/staging acceptance remains with Agent 9.
