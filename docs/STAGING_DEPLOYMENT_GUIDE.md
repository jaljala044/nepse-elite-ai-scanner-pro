# Staging Deployment Guide — Phase 1 — 2026-12-02

Scope: deploy `nepse-elite-ai-scanner-pro` to a staging environment for
Phase-1 verification. Research-only posture; no production claims.

## A. Architecture findings

- **Backend**: FastAPI + Uvicorn, single worker (DuckDB is single-writer;
  documented in `Dockerfile`/`compose.yaml`). Port 8000.
- **Datastore**: DuckDB at `NEPSE_API_DATABASE` (CSV upload/history),
  SQLite at `NEPSE_PORTFOLIO_DB` and `NEPSE_PRIVATE_DB` (accounts,
  portfolios, watchlists). All under one writable dir → one named volume.
- **Frontend**: static JS app built by `Dockerfile.research` (node →
  `public-build`), served same-origin at `/terminal`. API calls use
  relative `/v1/...` paths → **no CORS configuration needed**.
- **Health**: `GET /health` → `{"status":"ok"}` (liveness, implemented in
  PR #536 — not duplicated here). `/v1/research/readiness` reports module
  readiness honestly; `/v1/market-health` returns `insufficient_evidence`
  by design (no fabricated scores).
- **Auth**: private account/portfolio routes require proxy identity headers
  (`x-nepse-proxy-secret` ≥32 chars + `x-nepse-subject`, see
  `backend/app/private_accounts.py`). Research POST routes additionally require
  `Authorization: Bearer ...` from `NEPSE_BROKER_RESEARCH_TOKEN`.
  Caddy injects that token server-side, but the grants are route-scoped:
  `/v1/research/horizon-screen` uses the general staging reviewer credential;
  existing broker analytics and `/v1/research/scoped-history` require the
  separate `NEPSE_BROKER_STAGING_USER` / `NEPSE_BROKER_STAGING_PASSWORD_HASH`
  credential and broker subject. A general staging user cannot inherit the
  broker/history grant. Browser clients must not receive the Bearer token.
  The catch-all proxy handler injects identity only, never a research Bearer.
  `NEPSE_DEPLOYMENT_MODE=private` extends proxy identity checks to all
  non-`/health` routes; ingest/import routes additionally require subject ∈
  `NEPSE_ADMIN_SUBJECTS`.
- **Images**: `Dockerfile` = API-only; `Dockerfile.research` = full-stack
  (recommended for staging — one container serves UI + API).

## B. Recommended hosting

Any single-container host works: a VPS (Hetzner/DigitalOcean/Lightsail),
or a container service that supports a persistent volume and exactly one
replica (Fly.io machine, Railway service, or plain Docker on a VM).
**Avoid** serverless/multi-replica platforms — DuckDB single-writer and
the no-multi-worker constraint rule them out. Cheapest practical option:
one small VPS + Caddy (auto-TLS) + Docker Compose.

## C. Deployment configuration prepared

Branch `deploy/staging-phase1` adds:

- `deploy/staging/compose.staging.yaml` — full-stack staging service,
  loopback-bound port, named volume, healthcheck.
- `deploy/staging/env.staging.example` — env template (no secrets).
- `deploy/staging/Caddyfile.example` — TLS + basic-auth proxy that injects
  the required identity headers.
- This guide.

## D. Exact deployment commands

```bash
# On the staging host (Docker + Docker Compose v2 + Caddy installed)
git clone https://github.com/jaljala044/nepse-elite-ai-scanner-pro.git
cd nepse-elite-ai-scanner-pro
git checkout deploy/staging-phase1

# 1. Secrets (never commit)
cp deploy/staging/env.staging.example deploy/staging/.env.staging
#    generate NEPSE_PROXY_SECRET and NEPSE_BROKER_RESEARCH_TOKEN separately:
#      openssl rand -hex 32
#    set NEPSE_ADMIN_SUBJECTS to the reviewer subject(s)
#    make both secret variables available to Caddy; compose env_file passes
#    NEPSE_BROKER_RESEARCH_TOKEN to the API container.

# 2. Build + start (first build compiles the frontend; ~5-10 min)
docker compose -f deploy/staging/compose.staging.yaml \
  --env-file deploy/staging/.env.staging up -d --build

# 3. Verify container health
docker compose -f deploy/staging/compose.staging.yaml ps
curl -s http://127.0.0.1:8000/health   # {"status":"ok",...}

# 4. Reverse proxy (Caddy)
#    copy deploy/staging/Caddyfile.example -> /etc/caddy/Caddyfile
#    set env: NEPSE_STAGING_DOMAIN, NEPSE_STAGING_USER,
#             NEPSE_STAGING_PASSWORD_HASH (caddy hash-password),
#             NEPSE_STAGING_SUBJECT,
#             NEPSE_BROKER_STAGING_USER,
#             NEPSE_BROKER_STAGING_PASSWORD_HASH (a DISTINCT hash),
#             NEPSE_BROKER_STAGING_SUBJECT,
#             NEPSE_PROXY_SECRET (same as .env.staging)
systemctl reload caddy   # or: caddy run --config /etc/caddy/Caddyfile
```

## E. Blockers requiring owner action

- **Domain + TLS**: staging needs a real domain (or `tls internal` for a
  private domain) — owner must supply.
- **Secrets**: `NEPSE_PROXY_SECRET`, `NEPSE_BROKER_RESEARCH_TOKEN`, admin
  subjects, general staging credentials and the distinct broker-staging
  credentials — owner-generated; templates contain only placeholders.
- **Host**: provisioning the VM/container service is owner infrastructure.
- **PR merge**: this branch must be reviewed/merged before deploy.
- **Data freshness**: market-data feeds are captured by scheduled GitHub
  Actions into the repo; the container serves whatever reference data is
  baked into the image (`data/reference/`). Live-ingest endpoints exist
  but need admin subjects + upstream credentials if used.

## F. Staging URL

Not deployed — no host/domain/credentials available in this environment.
Expected URL shape: `https://<staging-domain>/terminal` (UI) and
`https://<staging-domain>/health` (API liveness, public even in private
mode).

## G. Verification checklist (run after deploy)

- [ ] `curl https://<domain>/health` → 200 `{"status":"ok"}`
- [ ] `curl https://<domain>/v1/research/readiness` → 200 JSON (401 if
      private mode without proxy headers — expected via direct curl;
      test through the proxy instead)
- [ ] Via proxy (authenticated): `/terminal` loads the research UI
- [ ] Desktop browser: module cards populate; symbol list loads
- [ ] Mobile viewport: `/terminal` usable, charts render
- [ ] API connectivity: browser devtools shows `/v1/...` 200s, no CORS errors
- [ ] Market-data freshness: readiness/symbol counts match latest
      committed `data/reference/` snapshot; note data is image-baked,
      refreshed on redeploy — not live
- [ ] Private routes: `/v1/portfolios` without proxy headers → 401
- [ ] `docker stats`: single container, stable memory; volume persists
      across `docker compose restart`

## Risks / notes

- Image-baked reference data means staging reflects the last build, not
  live NEPSE data — acceptable for Phase-1 UI/API verification.
- `NEPSE_DEPLOYMENT_MODE` unset exposes research endpoints publicly;
  private account routes still self-protect via `principal()`. Private
  mode + proxy is the recommended staging posture.
- Docker/Node were unavailable in the authoring environment — compose
  syntax reviewed but **image build not locally verified**; first
  `up --build` on the host is the real test.
