# Frontend quality & resilience qualification harness

Synthetic-fixture browser qualification for the research terminal. No real
market data; all `/v1/*` payloads are generated fixtures (`admitted_records=0`
semantics preserved — fixtures carry `eligible_records: 0`).

## Run

```sh
# any Node >= 22 works; on hosts without system Node, Devin's Electron binary
# runs as Node:
ELECTRON_RUN_AS_NODE=1 /path/to/node frontend/qualification/qualify.cjs          # full matrix
ELECTRON_RUN_AS_NODE=1 /path/to/node frontend/qualification/qualify.cjs --quick  # smoke subset
ELECTRON_RUN_AS_NODE=1 /path/to/node frontend/qualification/qualify.cjs --serve  # mock only
```

Requires Google Chrome (or `NEPSE_CHROME=/path/to/chrome`). Output lands in
`results/`: `qualification-results.json` + PNG screenshots per scenario.

`probe-focus.cjs <base-url>` is a standalone keyboard-focus probe used during
development; keep for reproduction.

### WebKit (Playwright, hosted)

```sh
npm install --no-save --no-package-lock playwright@1.65.1
npx playwright install --with-deps webkit
node frontend/qualification/qualify-webkit.cjs
```

Reuses `qualify.cjs --serve` as the mock server. Runs in the free hosted
`.github/workflows/frontend-webkit-qualification.yml` job (`ubuntu-latest`,
no macOS administrator rights). Output lands in `results/webkit/`.
Local smoke check without WebKit: `NEPSE_PW_BROWSER=chromium NEPSE_PW_CHANNEL=chrome`
(requires system Chrome; not WebKit evidence).

## Coverage

- **Layout**: 320/390/768/1024/1440 px — horizontal overflow, offender elements,
  nav visibility, DOM size; screenshots per width.
- **Accessibility**: accessible-name audit (WCAG 4.1.2), sampled WCAG 1.4.3
  contrast (400 text elements), 25-step Tab traversal with focus-visibility
  checks, mobile-nav target size + navigation.
- **Resilience**: HTTP 429/500/502/503, malformed and truncated JSON on a live
  endpoint, hung endpoint (client `AbortSignal.timeout`), 1.5 s latency,
  offline→online recovery via CDP network emulation, stale-response rejection
  (superseded financial-overview request), 12 concurrent requests, 5 rapid
  reloads with page-error capture.
- **Performance**: navigation timing, JS heap, DOM nodes, longtasks, resource
  timings, API request inventory, 10 chart loads (exactly 400 synthetic
  candles) with one post-load heap sample (leak growth not measured),
  2000-row table render.
- **PWA**: `caches` inspection — API responses must never be cached.

## Known environment limits

- WebKit (Safari): local `safaridriver` requires `safaridriver --enable`
  (admin), and Playwright 1.65 does not support WebKit on macOS 12. Use the
  hosted `frontend-webkit-qualification` workflow (Playwright WebKit on
  `ubuntu-latest`, free for public repositories); local runs are not claimed.
- Firefox: headless `--screenshot` smoke at 320/768/1440 px (no DOM/CDP
  automation); screenshots in `results/firefox/`.
- Lighthouse: not installed; equivalent metrics collected via CDP
  (`Performance` navigation timing, `PerformanceObserver` longtasks).


## WebKit hosted qualification

The connected PR workflow is
`.github/workflows/frontend-webkit-qualification.yml`. It installs the
frontend dependencies with `npm install --no-package-lock` because this
frontend does not carry a package lockfile, then installs Playwright WebKit
and runs `qualification/qualify-webkit.cjs` on the checked-out PR head.
This is Playwright's WebKit engine on the hosted Linux runner; it is not
a native macOS Safari/safaridriver run. Report the result with that scope
and do not label it Safari qualification.
