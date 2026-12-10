# Beginner-first interface standard — Phase 8

Approved direction: simple, clean, attractive, readable, advanced tools without information overload.
References are design inspiration, not copied proprietary interfaces or formulas.

## Foundation
- Default body 15px, section headings 20px, page headings 24–30px, key metrics 22–28px.
- Desktop navigation 14px; mobile search 16px; primary mobile controls at least 44px high.
- Consistent existing dark palette and teal accent. Future light theme requires full contrast and chart qualification.
- Search notifications stay in document flow; no overlay on company tabs.
- Responsive cards fit narrow screens; preserve bottom navigation clearance.
- Preserve all current DOM IDs, API contracts, data-quality warnings and accessibility semantics.
- No production signals, credentials, data admission, or dependency changes.

## Planned experience (not implemented by the CSS foundation)
Home: market status, market health, breadth, leading sectors, watchlist. One clear primary action.
Company: persistent symbol, Overview, Chart, Technical, Financials, Brokers, More.
Chart: searchable indicator picker, presets, synchronized panes, tools on demand.
Scanner: horizon selector, sortable rankings, score breakdown, risk/evidence details.
Portfolio: holdings, exposure, alerts and risk.
Advanced: broker comparisons, floorsheets, macro, replay, backtests and paper trading.
Use progressive disclosure, not hidden or removed safety information. Data unavailable is not zero.
Mobile: five primary destinations; secondary tools in a drawer or bottom sheet. No page-level horizontal overflow.
Plain-language default labels; technical terms explained on demand.

## Acceptance
Check 320/390/768/1024/1440px, keyboard focus, 200% zoom, status messages,
chart fullscreen, symbol switching, all existing tabs, portfolio controls, no clipping
or overlay of critical warnings. Verify source/public-build parity and existing
frontend tests. Physical browser screenshots and contrast tests remain pending.
Coordinate with Agent 1 before integration; do not merge or deploy.
Production HOLD; AI/BUY disabled; admissions 0; no additional spend.
