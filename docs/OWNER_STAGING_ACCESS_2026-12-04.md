# F05 — Owner Staging Access Package (zero-cost, private research-only)

**Date:** 2026-12-04 · **Scope:** give the owner a secured private
research-only view of the staging application for physical-device acceptance —
**without any public deployment and without authorization to merge,
admit records, or activate production recommendations.**

## 1. What exists (already built, no new spend)

- `deploy/staging/compose.staging.yaml` — single-replica staging
  container (DuckDB/SQLite are single-writer; never scale >1).
- `deploy/staging/Caddyfile.example` — TLS reverse proxy; `/health`
  public, **every other route behind HTTP basic auth**; strips client
  identity headers and injects `X-Nepse-Proxy-Secret` +
  `X-Nepse-Subject`.
- `deploy/staging/env.staging.example` — `NEPSE_DEPLOYMENT_MODE=private`
  forces the app's private-mode middleware: all non-`/health` API routes
  require the proxy identity headers, so the app is **unreachable
  except through the authenticated proxy**.
- Admin-only routes (ingest/import) additionally require the subject to
  be listed in `NEPSE_ADMIN_SUBJECTS`. Leave the owner subject **out** of
  that list to block administrative ingest/import. This is **not a
  read-only account**: authenticated users may still create and modify
  their own portfolios and transactions. Portfolio writes remain private
  to the authenticated subject and are not production evidence admission.

## 2. Owner setup steps (one-time, ~15 min, $0)

Prerequisites: a machine (or free-tier VM within published limits) that
can run Docker, and a domain or private hostname the owner controls.
**No domain purchase is required** — options below are all free.

### Option A — owner LAN / tailnet (recommended, zero exposure)

1. `cp deploy/staging/env.staging.example deploy/staging/.env.staging` and fill:
   - `NEPSE_PROXY_SECRET` → `openssl rand -hex 32`
   - `NEPSE_ADMIN_SUBJECTS` → leave empty or list only a separate admin
     subject; the owner must not be listed.
   - `NEPSE_STAGING_DOMAIN` → private LAN/tailnet hostname or IP.
   - `NEPSE_STAGING_USER` → owner.
   - `NEPSE_STAGING_PASSWORD_HASH` → generate with
     `caddy hash-password`.
2. Load the same environment for Compose interpolation and start the
   single replica:
   `docker compose --env-file deploy/staging/.env.staging -f deploy/staging/compose.staging.yaml up -d --build`
3. Export the Caddy variables and start the committed proxy configuration:
   `set -a; . deploy/staging/.env.staging; set +a; caddy run --config deploy/staging/Caddyfile.example --adapter caddyfile`
4. Install/trust the Caddy local root CA on the test device, then open
   `https://<NEPSE_STAGING_DOMAIN>/terminal/`. Do not use HTTP for
   Basic Auth. Keep the app port bound to loopback; Caddy is the only
   entrypoint.

### Option B — free-tier host within published limits

Any free container host (e.g., Oracle Cloud Always-Free VM, Fly.io free
allowance — verify current published limits before use) running the
same compose file + Caddy. Bind the app port to loopback only; never
publish `:8000` directly. A free dynamic DNS name is acceptable; a paid
domain is NOT required and NOT authorized.

## 3. Access URL & credentials

| Item | Value |
|---|---|
| URL | `https://<NEPSE_STAGING_DOMAIN>/terminal/` — PWA dashboard; API under `/v1/` |
| Authentication | HTTP basic auth (browser password prompt); credentials chosen by owner at setup — never commit them |
| Application version | see `GET /v1/release-status` → `generated_by`, plus `git rev-parse HEAD` of the deployed image |
| Identity injected | `X-Nepse-Subject: staging-reviewer` (or owner-chosen subject) |

## 4. Private-mode and admin-route guarantees

- `NEPSE_DEPLOYMENT_MODE=private` → app rejects requests lacking valid
  proxy headers.
- Owner subject absent from `NEPSE_ADMIN_SUBJECTS` → administrative
  ingest/import routes return 403. This does not disable private portfolio
  writes; those remain owner-scoped.
- `admitted_records=0`, `research_only=true`,
  `production_recommendations=DISABLED` on every payload.

## 5. Owner physical-device checklist (zero-cost)

Use the existing phones — no purchases.

**Android (Chrome):**
1. Open `https://<NEPSE_STAGING_DOMAIN>/terminal/` → log in with basic-auth credentials.
2. Chrome menu → *Install app* / *Add to Home screen* → confirm icon.
3. Launch from home-screen icon → verify dashboard loads.
4. Enable airplane mode → reload → verify offline shell + honest
   stale-data notice (API must NOT show fabricated values).
5. Disable airplane mode → pull-to-refresh/reload → verify fresh data.
6. Close and reopen → verify session persistence (scroll position,
   symbol inputs where applicable).
7. Check responsive nav at 390×844 (mobile), rotate to tablet size.

**iPhone (Safari):**
1. Open `https://<NEPSE_STAGING_DOMAIN>/terminal/` → Share → *Add to Home Screen*.
2. Launch icon → verify load.
3. Airplane-mode offline check as above.
4. Reconnect → verify refresh.
5. Rotate device → verify layout.

**Service-worker update check (both):**
1. Note `sw.js` version comment / shell cache name.
2. After a redeploy, reopen → verify update prompt/auto-update and
   that API data is never served from cache.

**Stale-data warnings:** any endpoint returning UNKNOWN/UNAVAILABLE
must render as such — screenshot anything that shows a number where
UNKNOWN is expected.

Record results per item: PASS / FAIL / NOT_TESTED + screenshot.
Do NOT mark physical acceptance based on browser emulation.

## 6. What the owner must NOT do

- Do not share basic-auth credentials or the proxy secret.
- Do not add the owner subject to `NEPSE_ADMIN_SUBJECTS`.
- Do not describe the owner account as read-only: portfolio mutations
  remain enabled and owner-scoped.
- Do not expose port 8000 publicly; keep Caddy as the only entrypoint.
- Do not treat any screen as a trade recommendation — all output is
  research-only and production AI recommendations are DISABLED.

## 7. Blockers / dependencies

- Requires owner action: choose host + credentials (no cost).
- Physical-device acceptance remains **PENDING_INDEPENDENT_ACCEPTANCE**
  until the owner completes §5.
- No public deployment without explicit owner authorization.
