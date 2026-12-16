# Agent 2 BE16–BE25 backend evidence status

Candidate branch: `agent2/be16-be25-api-evidence-contracts`

## Evidence boundary

All endpoint and source-derived values remain research-only. This work does not authenticate source publishers, certify market records, promote ledger rows, or enable recommendations. Frontend/browser behavior belongs to Agent 1.

## Backend contract coverage added

| Requirement | Regression evidence |
|---|---|
| BE16 NABIL 401 | Authenticated and unauthenticated candidate-history requests; server-owned symbol/security-ID mapping. Deployed root cause remains pending staging probe. |
| BE17 chart authentication | Positive and negative candidate, daily-history and intraday chart tests; duplicate headers rejected; private no-store asserted. |
| BE18 six equity tabs | Route-registration contract covers candidate/verified chart, scanner/horizon, financials, broker and floorsheet APIs. |
| BE19 four horizons | API contract asserts independent T+2, swing, positional and investment outputs, explicit withheld state and no fabricated probability/action. |
| BE20 upstream freshness | Live quote regression preserves upstream timestamp and marks stale/malformed timestamps stale. |
| BE21 sector records | Conflicting publishers and evidence first available after decision cutoff are withheld; no sector admission. |
| BE22 financial fields | Financial dashboard contract verifies unknown-symbol metrics remain UNAVAILABLE with explicit reasons; existing financial dashboard suite validates published/acquired timestamps and manifest binding. The response deliberately withholds `unit` (`null`) and reports `unit_status=unresolved_source_unit_mapping` until a publisher-declared, per-metric source-unit mapping is independently verified. `unit_hint`, `unit_normalization_factor` and `figures_basis` remain visible as evidence metadata, not as proof of the metric's source unit. Physical normalized records include `Rs. '000` hints, but those hints may originate from normalized priors and must not be presented as publisher declarations. Full per-field scale reconciliation remains a data review item. |
| BE23 floorsheet | Contract tests retain duplicates, identify amount mismatch, and distinguish unknown symbol, unavailable session and empty floorsheet. |
| BE24 dashboard freshness | Live quote freshness assertions preserve source last_updated and stale status; exact dashboard-vs-manifest timestamp reconciliation still needs deployment/source snapshot evidence. |
| BE25 regressions | Tests are committed in `backend/tests/test_equity_history_auth_contract.py`. A full-suite run exposed and this branch fixes a pre-existing private SQLite handle leak in portfolio analytics that caused descriptor attribution to fail on a later connection. |

## NABIL staging probe

Run from a trusted operator shell with the staging origin and proxy identity already supplied by the deployment owner:

```bash
export NEPSE_STAGING_BASE_URL='https://<staging-origin>'
export NEPSE_STAGING_USER='<staging-basic-auth-user>'
export NEPSE_STAGING_PASSWORD='<staging-basic-auth-password>'
python backend/tools/qualify_nabil_staging_auth.py
```

The probe authenticates through the committed Caddy/owner staging reverse proxy using Basic auth. HTTPS is required for an actual remote staging origin; HTTP is accepted only when explicitly enabled for loopback/CI and paired with a controlled Host header. It deliberately does not send client-supplied identity headers: the proxy must strip such headers and inject its trusted subject and app secret. It sends unauthenticated and authenticated requests to candidate-history, daily chart and intraday chart. It emits sanitized response status, selected non-secret payload fields and cache headers; it never prints credentials or proxy identity. A 401 on the authenticated call indicates the request did not pass the proxy/application authentication boundary. A non-401 response is only evidence that the request reached the route, not evidence that candidate data is available or certified.

**CI staging request/response evidence:** Staging deployment acceptance run `47847935348`, job `live-caddy-security` (`146728609408`), executed the probe against the disposable staging image through the committed Caddy reverse proxy. For each NABIL endpoint (`candidate-history`, daily chart, intraday chart), unauthenticated requests returned `401` with `WWW-Authenticate: Basic realm="restricted"`; Basic-authenticated requests returned `200`, `Content-Type: application/json`, `Cache-Control: private, no-store`. The candidate-history and daily/intraday responses were `RESEARCH_ONLY`, `certified=false`, `production_promotion_allowed=false`, `admitted_records=0`; the intraday response was `RESEARCH_ONLY`. The probe sent no client identity headers, and the same job passed forged-header stripping and wrong-app-secret rejection. This proves the packaged staging proxy/auth path works and that a 401 without proxy Basic auth is expected, not a NABIL-specific backend failure.

**External deployed staging status:** NOT EXECUTED. No external staging origin or authorized Basic-auth credentials were available. The prior PR #613 smoke on local `127.0.0.1:8793` also lacked authenticated proxy credentials, so its NABIL/SYPNL 401s were expected. The CI result does not claim that the separately deployed staging environment has identical proxy configuration; run the same probe against that origin when the deployment owner provides access.

## Skipped-test investigation

The exact 3 Python skips from Backend contract tests run `47847277323` were identified from its full stdout:

1. `test_replay_eligible_keys_eq_a10_review_ready` — skipped because the pinned Agent 10 A10 ledger was not configured/discovered.
2. `test_real_agent4_artifact_yields_zero_events` — skipped because the pinned Agent 4 corporate-action artifact was not configured.
3. `test_staged_key_set_equals_owner_package_1397` — skipped because the Agent 10 ledger, excluded-key artifact and owner package were not present in that workflow environment.

These are evidence-configuration omissions, not unsupported test-platform features. The backend contract workflow now checks out the exact pinned producer commits, verifies Git blob IDs, byte counts and SHA-256 values, and sets the same required evidence environment used by the main backend-tests workflow. It sets `NEPSE_REQUIRE_EXTERNAL_EVIDENCE=1`, so missing or substituted inputs fail instead of skipping. The separate `macos-unit-tests` job remains intentionally skipped on PR #614 by its existing PR #604/workflow_dispatch gate; that is a skipped job, not one of the three Python test skips.

## CI and review

Exact-head CI links are recorded on the PR. Do not merge or deploy this branch. Mark ready for CodeRabbit only after the current exact-head CI completes and review the findings before handing off to Agent 9.
