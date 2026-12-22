# Private Portfolio API — Slice A

**Status:** implementation in review; not a production deployment certification.  
**Authentication:** every route requires the trusted reverse-proxy identity contract. The proxy must strip client-supplied identity headers and inject `x-nepse-subject` only after authentication, with `x-nepse-proxy-secret` matching the server-side secret. The backend rejects missing/invalid credentials. Do not expose the secret to browser or mobile clients.

## Routes

| Method | Route | Purpose |
|---|---|---|
| GET | `/v1/portfolios` | List authenticated user's portfolios |
| POST | `/v1/portfolios` | Create portfolio |
| GET | `/v1/portfolios/{portfolio_id}` | Read one owned portfolio |
| PATCH | `/v1/portfolios/{portfolio_id}` | Rename an owned portfolio |
| DELETE | `/v1/portfolios/{portfolio_id}` | Soft-delete/hide portfolio; ledger retention is separate |
| GET | `/v1/portfolios/{portfolio_id}/positions` | Deterministic position accounting |
| GET/POST | `/v1/portfolios/{portfolio_id}/transactions` | Read or append immutable buy/sell ledger rows |
| GET | `/v1/portfolios/{portfolio_id}/preferences` | List holding preferences |
| PUT | `/v1/portfolios/{portfolio_id}/preferences/{symbol}` | Upsert a holding's horizon and risk preference |
| GET/POST | `/v1/portfolios/{portfolio_id}/alerts` | List or create owner-scoped alert rules |
| PATCH/DELETE | `/v1/portfolios/{portfolio_id}/alerts/{rule_id}` | Enable/disable or delete an owned alert rule |

## Holding preference request

```json
{
  "horizon": "one_to_three_months",
  "risk_preference": "capital_protection"
}
```

Allowed horizons: `short_term`, `one_to_three_months`, `three_to_six_months`, `long_term`.

Allowed risk preferences: `capital_protection`, `balanced`, `aggressive_growth`.

The preference key is the authenticated owner + portfolio + normalized symbol. Repeating PUT updates the existing preference rather than creating duplicates. Foreign-owner or missing portfolios return 404. Invalid values return 422.

## Accounting and data rules

- Share quantities must be positive whole shares; prices and fees use Decimal values.
- Buy fees are capitalized into weighted-average cost; sale fees reduce proceeds.
- Duplicate idempotency keys with identical transaction payloads return the original transaction; conflicting reuse is rejected.
- Oversells and backdated ledger sequences that create negative historical positions are rejected.
- Market value and unrealized P&L remain UNKNOWN until a separately eligible, timestamped market mark is connected.
- Corporate actions are not auto-applied unless verified event handling is added.
- Preferences are user intent only; they do not create a BUY/SELL recommendation or override data-quality gates.
- No order placement, auto-trading or guaranteed-return claims.

## Web/mobile contract

Web and mobile clients must use the same routes, enums, error semantics and Decimal-safe string serialization. Client requests must never include an owner identifier. The server derives ownership exclusively from the authenticated principal. Keep UI state private and avoid caching portfolio responses in shared/public caches.


## Private response caching

Every `/v1/portfolios` response, including authentication failures and mutation responses, is returned with `Cache-Control: private, no-store, max-age=0` and `Pragma: no-cache`. Reverse proxies and CDNs must preserve these headers and must not override them with shared-cache rules. Clients must not persist portfolio payloads in shared caches or analytics logs.


## Portfolio alert-rule configuration

Alert rules are private to the authenticated owner and a portfolio. Creation and enable/disable require an active portfolio; a new rule can target only a symbol with a positive open quantity. A fully sold holding or missing symbol returns 404. Owners may list and delete rules on their own archived portfolios so account-wide capacity can be reclaimed; this does not restore portfolio write access or affect its immutable ledger.

POST accepts `symbol`, `rule_type`, `config`, and optional `enabled` (a JSON boolean). The configuration must have exactly the listed keys; missing or additional keys return 422. Serialize decimal fields as strings to preserve precision.

<!-- coderabbit-ai-generated:v1 -->

<!-- coderabbit-ai-generated-section:v1:efc0743b90c41a64f318424e5b2cacdcb344b35f00e23d345541ebb0525969b3 -->

Required configuration by rule type:

| Rule type | Required configuration |
|---|---|
| `price_above` | `threshold`: finite positive Decimal string |
| `price_below` | `threshold`: finite positive Decimal string |
| `volume_above` | `minimum_volume`: finite positive Decimal string representing a whole share count |
| `indicator_cross` | `indicator`: `RSI`, `EMA`, `SMA` or `MACD`; `period`: JSON integer from 1 through 500 (not a string or boolean); `direction`: `cross_above` or `cross_below`; `threshold`: finite non-negative Decimal string |
| `level_touch` | `level`: finite positive Decimal string; `direction`: `touch`, `cross_above` or `cross_below` |

<!-- /coderabbit-ai-generated:v1 -->

PATCH accepts exactly `{"enabled": true}` or `{"enabled": false}`; integer or string substitutes are rejected.

Creation is capacity-bounded: at most 50 alert rules per portfolio and 200 per authenticated owner across active and archived portfolios. Attempts above either limit return 422. An exact whole-share balance table is transactionally maintained with ledger appends and backfilled once for existing ledgers. Alert admission reads that indexed balance in constant time while the serialized write is held; it does not scan transaction history in the alert-write critical section.

Rules default to `enabled: false`. The owner may enable or disable a saved rule with PATCH and delete it with DELETE. Foreign-owner access returns 404. The API explicitly returns `evaluation_status: disabled_until_verified_market_feed` and `notification_delivery_enabled: false` for every rule response. This slice stores user intent only: it does not poll prices, evaluate indicators, generate notification history, or deliver notifications. Those actions remain disabled until an approved, fresh, independently eligible market-data evaluator is connected.
