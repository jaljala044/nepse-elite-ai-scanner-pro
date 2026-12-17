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

- WebKit (Safari): `safaridriver` requires `safaridriver --enable` (admin);
  not available in this environment — recorded as BLOCKED, not skipped silently.
- Firefox: headless `--screenshot` smoke at 320/768/1440 px (no DOM/CDP
  automation); screenshots in `results/firefox/`.
- Lighthouse: not installed; equivalent metrics collected via CDP
  (`Performance` navigation timing, `PerformanceObserver` longtasks).
