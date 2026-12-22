# Portfolio web workflows — Slice A

**Parent:** Issue #85  
**Surface:** Responsive web terminal; shared authenticated portfolio API.  
**Status:** Portfolio Slice A responsive web UI merged to `main` via PR #749 on 2026-12-20. The merged PR's exact-head CI passed. This does not substitute for an independent security/privacy assessment or production deployment acceptance.

## Existing backend contract reused

This UI extends the existing owner-scoped portfolio service. It does not create another database or submit owner identity from the browser.

- `GET/POST /v1/portfolios`
- `GET/PATCH/DELETE /v1/portfolios/{portfolio_id}`
- `GET/POST /v1/portfolios/{portfolio_id}/transactions`
- `GET /v1/portfolios/{portfolio_id}/positions`
- `GET /v1/portfolios/{portfolio_id}/preferences`
- `PUT /v1/portfolios/{portfolio_id}/preferences/{symbol}`

Every request uses same-origin credentials and `cache: no-store`. Private account and portfolio responses are already marked private/no-store by the API middleware. Authentication failures clear the displayed private portfolio state.

## User workflows

1. Create a portfolio.
2. Rename the selected portfolio.
3. Archive a portfolio. The existing API soft-deletes it from the active list; the immutable transaction ledger is retained.
4. Record BUY and SELL transactions as append-only ledger entries. Each BUY is an acquisition lot; SELL is constrained by server-side available shares and chronology checks.
5. Save per-holding horizon and risk preferences using the backend's existing enum values.
6. Review positions, weighted-average cost, cost basis, realized P&L, transaction history and recorded-cost-basis allocation.

A browser-generated idempotency key is retained for a transaction retry until the API confirms success. Financial values are submitted as decimal strings, and share quantities as whole-share strings.

## Explicit limitations

- No market-value or unrealized-P&L estimate is calculated. These remain `UNKNOWN` until a verified, eligible and timestamped price-mark service is connected.
- No corporate-action adjustment is inferred or applied by this UI.
- Transaction history is append-only. A mistaken entry is not edited or deleted through the browser; any correction must use an explicitly reviewed compensating ledger workflow.
- User-configurable owner-scoped alert rules are available through the portfolio alert API/UI. Rules can be created, listed, enabled/disabled and deleted for positive open holdings. Evaluation, notification history and delivery remain disabled until an approved fresh market feed is connected.
- No verified market-value risk scoring, AI commentary, broker order placement or automated trading is added.
- This is a responsive web UI, not a native Android/iOS application. The current private API authenticates through trusted reverse-proxy headers (`NEPSE_PROXY_SECRET` + verified subject); that secret must never be shipped in a mobile client. A native app requires a separately reviewed mobile authentication/token flow and tenant-isolation tests.
- Passing synthetic browser fixtures does not qualify the real external identity gateway, deployment host, persistence, backup/restore or privacy review.

## Regression coverage

- `portfolio-contract.test.cjs`: form/API, privacy, UNKNOWN valuation and immutable-ledger contract checks.
- `portfolio-browser.test.cjs`: desktop create/rename/BUY transaction/preferences/validation/401 state clearing/archive plus mobile viewport overflow check using a synthetic API fixture.
- Existing backend portfolio accounting and authorization tests remain the source of truth for weighted average cost, fees, partial sells, oversell rejection, idempotency and owner isolation.

All test data is synthetic. No real user portfolio is read or modified by the browser fixture.


## Release-gate status (2026-12-20)

| Requirement | Current evidence | Status |
|---|---|---|
| Portfolio CRUD, deterministic ledger, preferences and alert-rule management | Merged API/UI implementation and exact-head tests | Implemented |
| Verified market-price marks and unrealized P&L | No approved source in the runtime trust registry; bronze evidence remains provisional | Gated — UNKNOWN |
| Corporate-action application | Primary NEPSE/CDSC evidence and independent review required per event | Gated — raw basis only |
| Official fee/tax schedules | Caller-supplied dated scenarios are supported; no complete, independently verified effective-dated official schedule is admitted | Gated — scenario only |
| Evidence-backed holding analysis and conditional action plans | No eligible current market evidence is connected to the portfolio service | Gated — no production analysis |
| Alert evaluation, history and notification delivery | Explicitly disabled until a verified fresh market feed is connected | Gated — rules only |
| Native mobile client | No native Android/iOS client or mobile-safe authentication flow is present | Not implemented |
| Production persistence, backup/restore and host-loss recovery | Synthetic container tests do not prove production-host durability or restore | Gated — deployment evidence required |
| Independent security/privacy review | PR approval is not a full security/privacy assessment | Pending |

Never turn any gated row into a production claim merely because synthetic tests pass. Keep market-dependent values UNKNOWN and alert evaluation/delivery disabled until their specific evidence and operational prerequisites are independently accepted.
