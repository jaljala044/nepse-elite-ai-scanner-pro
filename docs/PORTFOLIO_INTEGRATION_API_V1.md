# Portfolio Integration API Contract v1

Base path: `/v1/portfolios`. All endpoints require the trusted reverse-proxy
identity headers (`x-nepse-proxy-secret`, `x-nepse-subject`); owner isolation is
enforced per subject. All monetary values are decimal strings; market-dependent
fields are `null`/UNKNOWN unless backed by admitted evidence.

## Evidence boundary (applies to every endpoint)

- `marks` payloads map `symbol -> evidence_id` (or `{"evidence_id": ...}`).
  Identifiers resolve only through the server-side evidence store
  (`NEPSE_EVIDENCE_DATABASE`); caller `verified` flags and raw prices are
  ignored. GET endpoints accept no marks; POST variants accept an
  `EvidencePayload` body.
- Point-in-time: every resolution honors an `as_of` analysis cutoff
  (`YYYY-MM-DD` = end-of-day Asia/Kathmandu, clamped to now). Observation,
  `available_at` and session dates must all be on/before the cutoff —
  historical look-ahead is impossible.
- Records must be `ohlcv` type, verified+final, symbol-matched, non-quarantined
  (row markers + pinned `NEPSE_QUARANTINE_LEDGER` overlay — unconfigured or
  invalid registry fails closed), within freshness window, non-future, with a
  valid positive close, authorized source rights (`approved` only), and an
  unambiguous primary-verified security-master identity at the session date
  (`NEPSE_SECURITY_MASTER_JSON`).
- `sector_map` is never accepted from callers; sector exposure resolves
  effective-dated `sector_membership` records under the same boundary,
  including conflict detection (latest `effective_from` wins; same-boundary
  conflicts fail closed).
- Position sizing accepts `evidence_id` (verified path) or `scenario_price`
  (always returned as `hypothetical_simulation_not_verified`).
- Corporate actions are reported review-only via
  `NEPSE_CORPORATE_ACTIONS_JSON`; quantities/cost basis are never auto-adjusted.

## Deployment configuration (fail-closed dependencies)

| Variable | Purpose |
|---|---|
| `NEPSE_EVIDENCE_DATABASE` | DuckDB evidence store path |
| `NEPSE_QUARANTINE_LEDGER` + `NEPSE_QUARANTINE_LEDGER_SHA256` | Pinned quarantine overlay; absent → all verified valuations unavailable |
| `NEPSE_SECURITY_MASTER_JSON` | JSON list of `SecurityMasterRecord` dicts; absent → verified valuations unavailable |
| `NEPSE_CORPORATE_ACTIONS_JSON` | Optional `CorporateActionRecord` dicts for status reporting |
| `NEPSE_SMTP_CONFIG` / `NEPSE_SMS_CONFIG` / `NEPSE_PUSH_CONFIG` | Adapter config; `transport:"log"` is simulated-only |

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/v1/portfolios/evidence-runtime` | Authenticated ops diagnostics for fail-closed evidence dependencies (statuses only, never secrets or record data) |
| GET | `/v1/portfolios` | List owner portfolios |
| POST | `/v1/portfolios` | Create `{name}` |
| GET/PATCH/DELETE | `/v1/portfolios/{id}` | Read/rename/remove (delete cancels pending notifications) |
| GET | `/{id}/positions` | Weighted-average positions (cost basis, realized P&L) |
| GET/POST | `/{id}/transactions` | Ledger history / record `{symbol,side,quantity,price,fees,trade_date,idempotency_key}` |
| GET/PUT | `/{id}/preferences[/{symbol}]` | Holding horizon/risk preferences |
| GET/POST | `/{id}/dashboard` | Aggregates; POST accepts `{marks}` |
| GET/POST | `/{id}/holdings/{symbol}` | Single-holding analysis; POST accepts `{marks}` |
| POST | `/{id}/positions/{symbol}/sizing` | `{target_weight, evidence_id?, scenario_price?}` |
| PUT/GET | `/{id}/holdings/{symbol}/plan` | Structured analysis plan |
| POST/GET | `/{id}/alerts` | Create `{alert_type,symbol?,params?}` / list |
| POST | `/{id}/alerts/evaluate` | Evaluate active alerts; body `{marks?}`, `?as_of=` |
| GET | `/{id}/alerts/history` | Evaluation/event history |
| PATCH | `/v1/portfolios/alerts/{alert_id}` | `{state: active|paused|acknowledged}` |
| POST | `/v1/portfolios/alerts/events/{event_id}/acknowledge` | Acknowledge fired event |
| GET/PUT | `/{id}/notification-preferences` | `{channel,destination,enabled}`; disabling cancels pending deliveries |
| GET | `/{id}/notifications/outbox` | Delivery status counts |
| POST | `/{id}/notifications/dispatch` | Owner-scoped atomic-claim dispatch |
| GET/POST | `/{id}/export/transactions` | CSV export (formula-injection safe) |
| GET/POST | `/{id}/export/positions` | CSV export; POST accepts `{marks}` |
| GET/POST | `/{id}/report` | Review-only report; POST accepts `{marks}` |

`?as_of=YYYY-MM-DD` is accepted on dashboard, holdings, sizing, evaluate,
export/positions and report for point-in-time analysis.

Dashboard `totals` reports valuation explicitly: `valuation_status` is one of
`complete_verified_valuation`, `partial_verified_valuation`,
`cost_basis_only_valuation_unavailable`, `empty_portfolio`. `market_value` and
`unrealized_pnl` are populated only for complete verified coverage; partial
sums are exposed separately as `partial_market_value` /
`partial_unrealized_pnl` with `valuation_coverage` (`valued/total`) and
`missing_price_count`. A partial sum is never presented as the complete
market value.

## Alert semantics

- Threshold alerts (`price`, `target`, `stop_loss`, `entry_zone`) fire on
  verified mark vs level.
- `breakout` is a crossing event: requires `params.reference_level` AND
  `params.prior_evidence_id`; triggers only when a prior verified observation
  was at/below the reference and the current mark crossed above. Single-price
  inference is impossible.
- `corporate_action`/`market_risk` report `unavailable` until a verified
  external feed exists.
- Cooldowns, dedup (UNIQUE alert_event_id+channel+destination), acknowledgement,
  pause/resume and full evaluation history are persistent.

## Notification delivery

Outbox statuses include `pending`, `processing`, `sent`, `simulated`, `failed`,
`dead`, `cancelled`; unresolved provider outcomes use `recovery_required` as a
`delivery_state` while remaining in `processing`. `provider_pending` marks the
point after which a provider may have accepted a send. Provider acceptance is
not delivery confirmation. A `claimed` lease that expires before the provider
boundary may be reclaimed. An expired `provider_pending` lease is ambiguous:
it may be reconciled only by the same provider recovery scope and
idempotency key. If the adapter has no verified recovery contract, the row
remains `recovery_required` and is not automatically resent. Disabling a
destination or deleting a portfolio cancels only rows that have not crossed
the provider boundary; unresolved outcomes remain visible for reconciliation.
Log transports are `simulated`, never `sent`/`delivered`. Provider errors are
sanitized; destinations never appear in `last_error`. See
[Portfolio notification recovery](PORTFOLIO_NOTIFICATION_RECOVERY.md).

## Integration notes

- **Android / mobile**: consume the same JSON endpoints; no separate API.
- **Scanner / risk engine**: read `/{id}/dashboard` and `/{id}/holdings/{symbol}`;
  all fields are evidence-status tagged.
- **AI commentary**: must consume these endpoints only; never invent prices,
  valuations, probabilities or recommendations. `recommendation` is always
  `null` by contract.
- Fail-closed: any unresolved evidence yields `unavailable` statuses, never
  fabricated values. `production_eligible=false` on all responses.
