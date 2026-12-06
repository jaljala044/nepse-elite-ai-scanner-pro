# NEPSE AI — Web and Mobile API Integration Contract

**Status:** implementation handoff / documentation only  
**Reviewed against:** `main` at base branch when this document was created  
**Date:** 2026-12-01  
**Purpose:** provide the web and mobile clients with an evidence-safe contract for integrating the existing FastAPI backend. This document does not claim that a frontend, live market feed, or production deployment exists.

## 1. Current integration status

The repository currently provides a research-oriented FastAPI backend. The repository README explicitly records that the web UI, Android app, live API feeds, deployment, authentication, and scheduled automation are not yet connected or verified.

The client must therefore:
- Treat the API as a research backend, not a live trading terminal.
- Display explicit UNKNOWN, unavailable, stale, and research-only states.
- Never manufacture prices, market status, chart history, rankings, broker identities, or recommendations when the API does not return verified evidence.
- Keep recommendation, ranking, and order-entry UI disabled. The backend currently disables production recommendations and ranking.
- Show the data date / as-of date and provenance state wherever data is displayed.
- Never interpret an uploaded CSV as canonical or exchange-verified data.

## 2. Base URL and development setup

Run the API locally from `backend/`:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Local base URL: `http://127.0.0.1:8000`  
OpenAPI explorer: `/docs`

The production base URL is **not established in this repository**. Do not hard-code a guessed hosting URL in either client. Use environment-specific configuration, for example:
- Web: `VITE_NEPSE_API_BASE_URL` (or the chosen framework's equivalent).
- Android: a build-flavor / secure app configuration value.
- Local development: `http://127.0.0.1:8000` for a desktop browser; Android emulator networking needs its own configured host mapping.

Do not commit credentials or proxy secrets to frontend source, build-time public variables, or mobile binaries.

## 3. Core UI bootstrap endpoints

| Method | Endpoint | Client use | Important behavior |
|---|---|---|---|
| GET | `/health` | API connectivity indicator | Reports API health, version and research-only mode. It is not proof of market-data freshness. |
| GET | `/v1/research/readiness` | App capability / feature-state bootstrap | Explicitly reports recommendation and ranking gates as disabled and lists module maturity. |
| GET | `/v1/universe` | Equity candidate universe view | 503 if the candidate manifest is unavailable; response explicitly says authoritative membership is not verified and promotion is not allowed. |
| GET | `/v1/symbols` | Symbols currently loaded from imports | Distinguishes loaded symbol count from candidate universe count and reports universe status. |
| GET | `/v1/imports` | Import activity view | Returns recent import metadata; do not present it as an exchange feed. |

### Required UI states

- API unreachable: show “API unavailable”; do not reuse cached values as live.
- Universe unavailable: show an explicit unavailable state; do not silently fall back to all imported symbols.
- Universe present but not authoritative: label it “candidate universe — not officially verified”.
- No uploaded rows for a symbol: show “No data loaded”, not “No trade”.
- Readiness gates false: show research-only capability state; do not render BUY/SELL buttons or rankings.

## 4. Scanner and chart-data endpoints

| Method | Endpoint | Request | Client handling |
|---|---|---|---|
| POST | `/v1/scan` | Optional JSON `{ "symbols": ["CFCL"], "as_of": "YYYY-MM-DD" }` | Render each result's actual status and eligibility. A response can contain UNKNOWN, out-of-scope, or research-only results. |
| GET | `/v1/data/{symbol}` | Symbol path | Returns imported rows for that symbol; a missing symbol returns 404. It does not certify source provenance or live status. |
| GET | `/v1/volume-profile/{symbol}?start=YYYY-MM-DD&end=YYYY-MM-DD` | Required date range | Returns research-only profile or an unavailable result when the universe gate fails. |
| GET | `/v1/broker/summary/{symbol}?start=YYYY-MM-DD&end=YYYY-MM-DD` | Required date range | Returns broker-code aggregates from available profile data, or unavailable. Broker codes are execution channels, not beneficial-owner identities. |

### Scanner rendering rules

The scan API currently returns:
- `mode`: `research_only`
- `results`, plus categorized arrays such as `unknown_results`, `ranked_results`, `buy_candidates`, `out_of_scope_results`, and `research_only_results`
- Per-symbol `status`, `result_bucket`, `eligibility`, `signals`, `metrics`, `data_status`, `data_quality`, `overall_rating`, and horizon fields when available.

Do not infer a recommendation from a chart pattern, `signals`, `idpat_v3`, `provisional_research`, or `smc_confluence`. Current code intentionally keeps `overall_rating` as `NOT_RATED` and horizon actions as `UNKNOWN` or `NOT_ASSESSED`; ranking and buy-list eligibility are disabled.

A confirmed `NO_TRADE` is not equivalent to missing evidence. The API's own scan note says NO_TRADE requires a verified open session and complete date-matched floorsheet coverage with zero contracts. Display UNKNOWN for insufficient evidence.

## 5. Research-only POST endpoints

These routes accept caller-supplied evidence for bounded calculations. Their existence does not mean the backend independently fetched or authenticated the submitted data.

| Method | Endpoint | Main request fields | Client label |
|---|---|---|---|
| POST | `/v1/research/broker-context` | snapshot, prices, memberships, sector_prices, decision_time, expected_sessions | Broker context — research only |
| POST | `/v1/research/broker-leaderboards` | Same broker-context payload | Broker leaderboard — research only |
| POST | `/v1/research/broker-mode` | Broker-context payload plus mode | Broker mode — research only |
| POST | `/v1/research/unified-broker-confluence` | symbol, as_of, mode, ohlcv, smc_result, ict_result, idpat_result, broker_result | Experimental confluence — not a signal |
| POST | `/v1/research/broker-concentration` | rows, matched_turnover | Descriptive concentration — source authentication not performed |
| POST | `/v1/research/broker-context-rotation` | prior and current broker-context payloads | Descriptive rotation — research only |
| POST | `/v1/research/broker-ledger-profiles` | as_of_date, decision_time, optional window | Broker ledger profile — evidence-dependent |
| POST | `/v1/research/broker-dashboard` | as_of_date, as_of_timestamp, rolling_profiles, source_manifest, optional sector_rotation_by_window and candidates | Broker dashboard — research only |
| POST | `/v1/research/early-signals` | as_of_date, as_of_timestamp, snapshot | Early-signal candidates — not confirmed fills or orders |
| POST | `/v1/research/broker-patterns` | symbol, broker_rows, price_rows, market_context, expected_sessions, complete_broker_sessions, decision_at | Broker-pattern candidates — not proof of operator intent |
| POST | `/v1/research/index-intelligence` | rows, verified_session_dates, session_calendar_evidence, session_calendar_manifest, decision_time, optional index_code | Verified-input calculator; caller evidence is not independently sourced |
| POST | `/v1/research/sector-rotation` | stock_rows, benchmark_rows, expected_sector_members, sector_membership, verified_session_dates, decision_time | Verified-input calculator; no BUY/SELL action |
| POST | `/v1/research/sector-confluence` | market_rotation, broker_rotation, decision_time, optional minimum_broker_count | Descriptive price/broker confluence |

Use server-side orchestration for privileged or large evidence payloads. Do not put provider secrets, broker credentials, or private source access tokens in browser/mobile requests.

## 6. Account and private-data endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/v1/account/watchlist` | Read the authenticated user's watchlist. |
| PUT | `/v1/account/watchlist` | Replace the authenticated user's watchlist with `{ "symbols": ["CFCL", "NABIL"] }`. |

The backend applies a private-deployment security middleware to account / broker-research routes. The client must not bypass that gate or invent its own identity headers. A deployment must configure the trusted proxy and secret according to the backend security module before these routes are exposed. The secret must remain server-side.

## 7. Strategy and validation transparency endpoints

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/v1/research/strategy-modes` | Returns research-only swing / positional mode parameters and explicitly marks them unvalidated. |
| GET | `/v1/research/reliability` | Returns exploratory experiment results and their limitations; these are not independently validated performance claims. |
| GET | `/v1/market-health` | Currently returns `insufficient_evidence`, unknown regime, null score and explicit missing evidence. UI must display “Market health unavailable — evidence not connected”, not a numeric gauge. |

## 8. Error and status mapping

| HTTP / payload | Recommended client behavior |
|---|---|
| 200 with `status=unknown` / `insufficient_evidence` / `unavailable` | Render the explicit state; do not convert to zero or a neutral score. |
| 404 | Show symbol/resource not found. |
| 422 | Show a safe validation message; do not retry unchanged malformed input indefinitely. |
| 503 | Show evidence / universe / service unavailable. |
| Network timeout / 5xx | Show API error and last successful retrieval timestamp separately, if a cached view is later implemented. Never label cached values live. |

## 9. Minimum app navigation and screen mapping

The first web/mobile integration can map the existing API without inventing unsupported features:

1. **Dashboard:** `/health`, `/v1/research/readiness`, `/v1/market-health`, `/v1/symbols`.
2. **Market / Universe:** `/v1/universe`, `/v1/symbols`.
3. **Scanner:** `POST /v1/scan`; default view should emphasize UNKNOWN / research-only reasons rather than a buy list.
4. **Stock detail:** `GET /v1/data/{symbol}`, `GET /v1/volume-profile/{symbol}`, `GET /v1/broker/summary/{symbol}`.
5. **Broker intelligence:** use the relevant research routes only with a server-managed, provenance-carrying evidence source.
6. **Watchlist:** account watchlist routes only after private deployment authentication is configured.
7. **Settings / Data status:** readiness, imports, API connectivity and explicit data-source state.

News, live quote streaming, push notifications, portfolio analytics, order execution and subscription/payment screens are not established by the endpoints reviewed here. Do not create fake live-data panels or imply those services are connected.

## 10. Acceptance checklist for frontend integration

- [ ] Frontend obtains its API base URL from environment/build configuration.
- [ ] API health and research readiness are loaded before enabling feature navigation.
- [ ] All data-driven components distinguish unavailable, UNKNOWN, stale, research-only and verified states.
- [ ] Scanner never displays BUY/SELL/HOLD/NO_TRADE unless a separately approved future contract explicitly authorizes it.
- [ ] No numeric placeholder or synthetic market data is shown as real NEPSE data.
- [ ] Dates are shown in Nepal market time where the API provides market-session dates.
- [ ] Errors and empty states are covered by component tests.
- [ ] Account and broker routes are not exposed until private deployment security is configured.
- [ ] No client-side secrets are committed or embedded in public builds.
- [ ] Web and Android clients use the same documented response semantics.
- [ ] Deployment URL, TLS, CORS, persistence, backups, monitoring and release checks are verified before public launch.

## 11. Source-of-truth files reviewed

- `README.md` — current project status and local API setup.
- `backend/app/main.py` — route definitions, request models, response semantics and research-only gates.
- `backend/app/private_accounts.py` and `backend/app/broker_research_security.py` — private account / broker security implementation (must be reviewed before deployment configuration).
- `backend/requirements.txt` — backend dependencies.
- `Dockerfile` — single-worker API container and health check.
- `.github/workflows/backend-tests.yml` — backend unit-test CI.

**Non-goal:** this document does not change scoring logic, weights, source data, recommendation gates, or production deployment. Devin's separate eight-component audit remains independent.
