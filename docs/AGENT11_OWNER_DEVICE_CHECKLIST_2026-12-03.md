# Owner Physical-Device Acceptance Checklist — NEPSE V3.01 PWA

Agent 11 cannot execute physical-device tests. Browser emulation is NOT a
substitute. Owner must run this on real hardware and record results.

Prerequisite: PWA deployed to a reachable URL (staging or production read-only).
Record for each device: model, OS version, browser/PWA shell, date, result.

## 1. Android

- [ ] Install PWA via browser "Add to Home screen" (Chrome)
- [ ] Launch from home-screen icon (standalone, no browser chrome)
- [ ] Cold start offline (airplane mode): app shell loads; market-data API requests remain unavailable; no cached market data is presented as current; honest offline/unavailable banner is visible
- [ ] Freshness warning visible when data is stale (check badge/banner text)
- [ ] Pull-to-refresh / manual refresh while online recovers data
- [ ] Rotate to landscape: layout usable, no clipped controls
- [ ] Kill app, reopen offline: state restored, no crash

## 2. iPhone (iOS Safari → Add to Home Screen)

- [ ] Install via Share → Add to Home Screen
- [ ] Launch standalone from icon
- [ ] Offline cold start: shell loads; market data remains unavailable (API responses are not cached); honest offline/unavailable indicator is visible
- [ ] Reconnect after stale session: data refreshes without manual reload
- [ ] Service-worker update: after a new deploy, app picks up new version
      (expect one reload prompt or automatic update — record actual behavior)
- [ ] Portrait/landscape layout check

## 3. Desktop (Chrome + Firefox/Safari spot-check)

- [ ] PWA install prompt works; app runs in window
- [ ] Offline startup shows the cached application shell only; market data remains unavailable and is not presented as current
- [ ] Hard refresh (Ctrl+Shift+R) bypasses SW cache correctly
- [ ] DevTools → Application → Service Workers: version string recorded

## 4. Cross-cutting

- [ ] No production BUY/trade actions reachable (recommendations DISABLED)
- [ ] Data timestamps shown match expected session date
- [ ] Screenshots of: offline shell, stale warning, installed icon

## Evidence to return

For each PASS/FAIL: device model, OS, browser version, screenshot or screen
recording reference, exact observed behavior. FAIL items become defect
reports with reproduction steps.

Status: NOT_STARTED — awaiting owner devices. Agent 11 browser-emulated
checks are recorded separately and do not satisfy this checklist.
