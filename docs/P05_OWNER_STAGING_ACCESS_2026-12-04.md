# P05 — Owner Staging Access (working, verified 2026-12-04)

Zero-cost private staging for owner review. No public deployment, no paid
services, read-only enforced at the proxy for every mutation endpoint.

## Access

- **URL:** `https://192.168.1.200:8443/terminal/` (LAN only; self-signed
  certificate → browser shows a one-time "Not secure" warning; choose
  Advanced → Proceed. Do not proceed on any other network.)
- **Certificate SHA-256 fingerprint:**
  `6E:F7:B2:39:F9:9C:CF:A7:D4:5A:55:66:13:F8:26:1B:30:BA:5F:78:40:B9:7A:45:C8:E6:7E:18:24:7A:02:81`
  (self-signed, CN=nepse-staging.local, valid 2026-12-03 → 2027-12-03).
  Verify in browser cert viewer before trusting; fingerprint pins this
  exact keypair — a different cert means impersonation.
- **Deployed commit:** `e36fc6f4` + staging-closure commits (see git log;
  code-under-test identical except financial_dashboard JSONL path,
  agent3 `42280f3d` merge, and this doc set).
- **Username:** `owner`
- **Password:** delivered to the owner out-of-band (stored only in
  `/tmp/owner_staging/owner_password.txt` on the staging host; the proxy
  stores a PBKDF2-SHA256 hash, never the plaintext).
- **Data:** release bundle `staging_bundle_rel-2026-12-03w_2026-12-03x`
  (producer Agent 8 @ `280ba7c6` lineage), 204 symbols / 211,311 OHLCV
  bars projected into the app read model, `admitted_records=0`.

## Architecture

```
owner device ──HTTPS:8443──> owner_staging_proxy.py ──HTTP:8000──> uvicorn app
                (basic auth,        (127.0.0.1 only,          NEPSE_DEPLOYMENT_MODE=private
                 PBKDF2 hash,         injects proxy secret      NEPSE_ADMIN_SUBJECTS="" (empty)
                 read-only gate)      + subject owner-review)   NEPSE_API_DATABASE=/tmp/owner_staging/staging.duckdb
```

- Backend binds `127.0.0.1:8000` only — never exposed.
- Proxy binds `0.0.0.0:8443` on the LAN interface only.
- App private gate rejects all non-health routes without valid proxy
  headers (verified: direct `GET /v1/data/NIMB` → 401).
- Owner subject `owner-review` is NOT in `NEPSE_ADMIN_SUBJECTS`, so even
  if a mutation reached the app it would 403; the proxy blocks mutations
  earlier regardless.

## Read-only verification (executed 2026-12-04, through the proxy)

| Request | Result |
|---|---|
| GET without credentials | 401 |
| GET with wrong password | 401 |
| GET /v1/data/NIMB, /v1/symbols, /v1/release-status, /terminal/ | 200 |
| POST /v1/ingest/csv | 403 |
| POST /v1/imports | 403 |
| POST/PATCH/DELETE /v1/portfolios* | 403 |
| POST /v1/portfolios/{id}/transactions | 403 |
| PUT /v1/account/watchlist | 403 |
| PUT /v1/portfolios/{id}/preferences/{symbol} | 403 |
| POST /v1/scan (read-compute) | 200 |
| POST /v1/research/market-health (read-compute) | forwarded (422 on empty body = validation, not a block) |

Only GET/HEAD/OPTIONS plus read-compute POSTs (`/v1/scan`,
`/v1/research/*`) are forwarded; every other method/path is rejected with
403 at the proxy (`scripts/owner_staging_proxy.py`).

## Device checklist

Common: open `https://192.168.1.200:8443/terminal/`, accept the
certificate warning once, log in as `owner`.

- **Desktop (Chrome/Edge/Safari):** works directly; "Add to Home Screen"
  optional.
- **Android Chrome:** Menu → Add to Home screen → installs PWA; offline
  shell loads from service worker (`nepse-shell-v5`); data calls fail
  gracefully offline with stale-data warnings.
- **iPhone Safari:** Share → Add to Home Screen → opens standalone; same
  offline behavior. iOS may require re-login after PWA restart (basic-auth
  session is per-browser-context).

## Limitations / blockers

- Self-signed cert → browser warning is expected; a trusted cert would
  require a domain (not purchased, $0 policy).
- TradingView lightweight-charts vendor file is absent on this host
  (no node_modules); the app falls back to the original chart renderer
  with an explicit notice — verified graceful degradation.
- This staging instance is a local process on the dev host; it stops if
  the host sleeps. For always-on owner access a free-tier host would be
  needed — none authorized; reported as the residual external dependency.
- `previous_generation` shows the w bundle; x is active per P02.

## Owner-testing redeploy (2026-12-04, head `6492517f`)

Corrected staging live at the same URL. Changes verified through the
proxy:

- `/v1/market-health` now returns `research_computed` — 5/5 components
  OK from verified staging tables (trend, breadth, turnover, sector
  participation, volatility); `decision_session=2026-11-27`,
  `data_timestamp` real; production score stays null,
  `action=PRESERVE_CAPITAL`.
- `/v1/research/readiness` now carries `universe_reconciliation`
  (281 candidates / 204 with verified price history / 77 awaiting
  admitted evidence) and `record_counts` (211,311 bars, 211,311
  certification rows, 0 eligible, 37,714 held, 83,534 turnover,
  1,426 research gap-fill, latest session 2026-11-27).
- Agent-6 market intelligence auto-loads on dashboard open
  (`AGENT6_MARKET_INTELLIGENCE_DIR=/private/tmp/agent6-wt/evidence`;
  snapshot status ok, decision 2026-12-03, freshness CURRENT).
- Dashboard renders the reconciliation/record lines; empty result
  containers are hidden; shell cache bumped to `nepse-shell-v5`.
- A stale DuckDB write lock that made release-status report
  `staging_db=unreadable` was cleared; release-status now reads
  `connected` with active generation `..._2026-12-03x`.

## Restart procedure (staging host)

```bash
cd /private/tmp/agent9-wt
# backend
NEPSE_API_DATABASE=/tmp/owner_staging/staging.duckdb \
NEPSE_DEPLOYMENT_MODE=private \
NEPSE_PROXY_SECRET=$(cat /tmp/owner_staging/proxy_secret.txt) \
NEPSE_ADMIN_SUBJECTS="" \
NEPSE_PRIVATE_DB=/tmp/owner_staging/accounts.sqlite3 \
NEPSE_PUBLIC_FRONTEND=/private/tmp/agent9-wt/frontend/public-build \
NEPSE_STAGING_DB=/tmp/owner_staging/staging.duckdb \
NEPSE_RELEASE_EVIDENCE_DIR=/private/tmp/agent9-wt/deploy/staging/evidence \
python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000   # cwd: backend/
# proxy
NEPSE_STAGING_PORT=8443 NEPSE_STAGING_BIND=0.0.0.0 \
NEPSE_STAGING_TLS_CERT=/tmp/owner_staging/cert.pem \
NEPSE_STAGING_TLS_KEY=/tmp/owner_staging/key.pem \
NEPSE_STAGING_USER=owner \
NEPSE_STAGING_PASS_HASH=<hash from docs or regenerate> \
NEPSE_PROXY_SECRET=$(cat /tmp/owner_staging/proxy_secret.txt) \
python3 scripts/owner_staging_proxy.py
```
