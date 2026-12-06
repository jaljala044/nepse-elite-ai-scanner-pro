# QA-A9-03 — Corporate-Action Research Runtime Integration

Source base: PR #595 @ `ed9d811ad92d5a803b98c2c7fdf7ec96308b74d7`.
This successor branch introduces **only** API wiring and adversarial tests;
it does **not** alter the validated PIT persistence correction, production
recommendations, canonical OHLCV, or historical evidence.

## Authenticated endpoints (research-only)

| Method | Route | Input and source boundary |
|---|---|---|
| POST | `/v1/research/corporate-actions/history` | `{symbol,decision_time,events[]}`; caller events are claims, not verified-store records |
| POST | `/v1/research/corporate-actions/eligibility` | `{event,decision_time}`; caller cannot supply `verified_store` or review authority |
| GET | `/v1/research/correction-impact` | Required `decision_time`, `symbol` or `security_id`; optional session/generation bind |

All three require an operator bearer token with existing
`consumer:status` scope **and** the trusted reverse-proxy principal,
including its server-configured secret. No open, owner-self-attested or
anonymous route is introduced. Existing keys/scopes are reused; no paid
service or new key generation is required.

All decision times must be timezone-aware, non-future ISO-8601. The history
adapter requires an explicit `available_at` per observation and strips
future/unknown availability (including quarantined records) *before*
invoking the standalone corporate-action engine. An announcement timestamp
alone does not prove contemporary availability.

Every returned corporate action is tagged `caller_attested`; the API does
not set `independently_reviewed` or pass a caller-provided
`verified_store` or `security_master`. Caller-provided `APPROVED`,
`confirmed`, `document_sha256` and `evidence_class=verified_store`
are **not** verification. The endpoints keep
`eligible_for_adjustment_review=false`,
`price_basis=RAW_UNADJUSTED`, `adjustment_applied=false`,
`admitted_records=0`, and production promotion/recommendations disabled.

## Optional server-owned correction ledger

If a correction ledger already exists, an operator may configure:

```sh
NEPSE_CA_CORRECTION_LEDGER=/absolute/path/to/existing/proposals.json
NEPSE_CA_CORRECTION_LEDGER_SHA256=<64-character-lowercase-sha256>
```

The GET route never accepts caller-controlled file paths or trust digests.
It verifies server-configured bytes with a bounded read (32 MiB maximum)
before delegating to `ca_runtime.correction_impact` and its underlying
`correction_impact` engine. The response exposes only limited inventory/
binding counters. A matching digest **does not** establish independent
source lineage or corporate-action clearance. The final status remains
`NOT_COMPUTABLE` with no output deltas or rewritten prices until a separate
signed, source-attested corporate-action evidence inventory and independent
release decision are available.

Unconfigured, unreadable, oversized, non-absolute or hash-mismatched inputs
are all blocked with sanitized machine-readable reasons. No path or original
ledger bytes are returned.

## Test and acceptance gates

`backend/tests/test_ca_research_endpoints.py` covers all three registered
routes, signed token and reverse-proxy dual-auth, scope refusal, forged
approval or verified-store assertions, malformed/future/naive cutoffs,
unavailable and quarantined future events, missing/corrupt ledger and
research-only inventory counters, input path confinement, and no deltas.

This branch is not a production permission grant. It requires exact-head CI,
Agent 9 integrated runtime testing against PR #566/#596, CodeRabbit review,
and Agent 11 independent release qualification. **No merge or deployment
without independent acceptance.** Additional costs: **$0**.
