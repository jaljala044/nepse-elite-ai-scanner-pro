# Portfolio Integration API Contract v1

Base path: `/v1/portfolios`. All endpoints require the trusted reverse-proxy
identity headers (`x-nepse-proxy-secret`, `x-nepse-subject`); owner isolation is
enforced per subject. All monetary values are decimal strings; market-dependent
fields are `null`/UNKNOWN unless backed by admitted evidence.

## Evidence boundary (applies to every endpoint)

- `marks` payloads map `symbol -> evidence_id` (or `{"evidence_id": ...}`).
  Identifiers resolve only through the server-side evidence store
  (`NEPSE_EVIDENCE_DATABASE`); caller `verified` flags and raw prices are
  ignored. Records must be `ohlcv` type, verified+final, symbol-matched,
  non-quarantined, non-stale (default 10 days), non-future, with valid close.
- `sector_map` is never accepted from callers; sector exposure resolves
  effective-dated `sector_membership` records from the same store.
- Position sizing accepts `evidence_id` (verified path) or `scenario_price`
  (always returned as `hypothetical_simulation_not_verified`).

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/v1/portfolios` | List owner portfolios |
| POST | `/v1/portfolios` | Create `{name}` |
| GET/PATCH/DELETE | `/v1/portfolios/{id}` | Read/rename/remove |
| GET | `/{id}/positions` | Weighted-average positions (cost basis, realized P&L) |
| GET/POST | `/{id}/transactions` | Ledger history / record `{symbol,side,quantity,price,fees,trade_date,idempotency_key}` |
| GET/PUT | `/{id}/preferences[/{symbol}]` | Holding horizon/risk preferences |
| GET | `/{id}/dashboard` | Aggregates: totals, concentration/HHI, sector exposure, per-position valuation |
| GET | `/{id}/holdings/{symbol}` | Single-holding analysis profile |
| POST | `/{id}/positions/{symbol}/sizing` | `{target_weight, evidence_id?, scenario_price?}` |
| PUT/GET | `/{id}/holdings/{symbol}/plan` | Structured analysis plan |
| POST/GET | `/{id}/alerts` | Create `{alert_type,symbol?,params?}` / list |
| POST | `/{id}/alerts/evaluate` | Evaluate active alerts; body `{marks?}` |
| GET | `/{id}/alerts/history` | Evaluation/event history |
| PATCH | `/v1/portfolios/alerts/{alert_id}` | `{state: active|paused|acknowledged}` |
| POST | `/v1/portfolios/alerts/events/{event_id}/acknowledge` | Acknowledge fired event |
| GET/PUT | `/{id}/notification-preferences` | `{channel,destination,enabled}` per owner+portfolio |
| GET | `/{id}/notifications/outbox` | Delivery status counts |
| POST | `/{id}/notifications/dispatch` | Attempt pending deliveries (owner-scoped) |
| GET | `/{id}/export/transactions`, `/{id}/export/positions` | CSV exports |
| GET | `/{id}/report` | Review-only portfolio report |

## Integration notes

- **Android / mobile**: consume the same JSON endpoints; no separate API.
- **Scanner / risk engine**: read `/{id}/dashboard` and `/{id}/holdings/{symbol}`;
  all fields are evidence-status tagged (`valuation_status`,
  `corporate_action_status`, `sector_exposure.status`).
- **AI commentary**: must consume these endpoints only; never invent prices,
  valuations, probabilities or recommendations. `recommendation` is always
  `null` by contract.
- **Notification services**: adapters are gateway-independent; configure
  `NEPSE_SMTP_CONFIG`/`NEPSE_SMS_CONFIG`/`NEPSE_PUSH_CONFIG` JSON or register
  custom adapters via `portfolio_notifications.register_adapter`.
- Fail-closed: any unresolved evidence yields `unavailable` statuses, never
  fabricated values. `production_eligible=false` on all responses.
