# F05 — Owner Staging Access Package (zero-cost, read-only)

**Date:** 2026-12-04 · **Scope:** give the owner a secured, read-only
view of the staging application for physical-device acceptance —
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
- Admin-only mutations (ingest/import, generation import/activation/
  rollback, and research signal freeze/outcome writes) additionally
  require the subject to be listed in `NEPSE_ADMIN_SUBJECTS`. The
  owner proxy also forwards POST only for an explicit read-compute
  allowlist; it does not use a broad `/v1/research/*` prefix. Keep the
  owner subject **out** of `NEPSE_ADMIN_SUBJECTS` for read-only review.

## 2. Owner setup steps (one-time, ~15 min, $0)

Prerequisites: a machine (or free-tier VM within published limits) that
can run Docker, and a domain or private hostname the owner controls.
**No domain purchase is required** — options below are all free.

### Option A — owner LAN / tailnet (recommended, zero exposure)

1. Copy the template beside the Compose file: `cp deploy/staging/env.staging.example deploy/staging/.env.staging`. Edit it and set `NEPSE_PROXY_SECRET` to the output of `openssl rand -hex 32`. Keep the owner subject (default `staging-reviewer`) out of `NEPSE_ADMIN_SUBJECTS`; leave that list empty or use a separate administrator identity.
2. Start the single staging container with Compose interpolation loaded: `docker compose --env-file deploy/staging/.env.staging -f deploy/staging/compose.staging.yaml up -d --build`.
3. Export the same proxy secret and Caddy variables, then explicitly load the shipped Caddyfile:
   ```bash
   set -a
   . deploy/staging/.env.staging
   set +a
   export NEPSE_STAGING_DOMAIN=<host>
   export NEPSE_STAGING_USER=owner
   export NEPSE_STAGING_PASSWORD_HASH="$(caddy hash-password)"
   caddy run --config deploy/staging/Caddyfile.example
   ```
4. Owner opens `https://<host>/` (or `http://<lan-ip>:<port>/` if TLS
   is terminated locally), enters the basic-auth credentials once.

### Option B — free-tier host within published limits

Any free container host (e.g., Oracle Cloud Always-Free VM, Fly.io free
allowance — verify current published limits before use) running the
same compose file + Caddy. Bind the app port to loopback only; never
publish `:8000` directly. A free dynamic DNS name is acceptable; a paid
domain is NOT required and NOT authorized.

## 3. Access URL & credentials

| Item | Value |
|---|---|
| URL | `https://<NEPSE_STAGING_DOMAIN>/` — PWA at `/`, API under `/v1/` |
| Authentication | HTTP basic auth (browser password prompt); credentials chosen by owner at setup — never commit them |
| Application version | see `GET /v1/release-status` → `generated_by`, plus `git rev-parse HEAD` of the deployed image |
| Identity injected | `X-Nepse-Subject: staging-reviewer` (or owner-chosen subject) |

## 4. Read-only guarantee

- `NEPSE_DEPLOYMENT_MODE=private` → app rejects requests lacking valid
  proxy headers.
- Owner subject absent from `NEPSE_ADMIN_SUBJECTS` → ingest/import,
  generation import/activation/rollback, and signal freeze/outcome
  writes return 403.
- The proxy rejects all POST routes outside its explicit read-compute
  allowlist and overwrites client-supplied subject/secret headers with
  server-owned values.
- `admitted_records=0`, `research_only=true`,
  `production_recommendations=DISABLED` on every payload.

## 5. Owner physical-device checklist (zero-cost)

Use the existing phones — no purchases.

**Android (Chrome):**
1. Open the staging URL → log in with basic-auth credentials.
2. Chrome menu → *Install app* / *Add to Home screen* → confirm icon.
3. Launch from home-screen icon → verify dashboard loads.
4. Enable airplane mode → reload → verify offline shell + honest
   stale-data notice (API must NOT show fabricated values).
5. Disable airplane mode → pull-to-refresh/reload → verify fresh data.
6. Close and reopen → verify session persistence (scroll position,
   symbol inputs where applicable).
7. Check responsive nav at 390×844 (mobile), rotate to tablet size.

**iPhone (Safari):**
1. Open URL → Share → *Add to Home Screen*.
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
- Do not expose port 8000 publicly; keep Caddy as the only entrypoint.
- Do not treat any screen as a trade recommendation — all output is
  research-only and production AI recommendations are DISABLED.

## 7. Blockers / dependencies

- Requires owner action: choose host + credentials (no cost).
- Physical-device acceptance remains **PENDING_INDEPENDENT_ACCEPTANCE**
  until the owner completes §5.
- No public deployment without explicit owner authorization.
