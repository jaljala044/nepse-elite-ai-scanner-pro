# Deployment & rollback runbook — NEPSE staging

## Deploy (empty host → running staging)

Prereqs: Linux host, Docker Engine + Compose v2, Caddy 2, a domain (or
`tls internal`), ~2 GB RAM, 10 GB disk.

```bash
git clone <repo> && cd nepse-elite-ai-scanner-pro
git checkout agent9/final-application-integration   # or merged main later
cp deploy/staging/env.staging.example deploy/staging/.env.staging
# fill: NEPSE_PROXY_SECRET=$(openssl rand -hex 32), NEPSE_ADMIN_SUBJECTS
docker compose -f deploy/staging/compose.staging.yaml \
  --env-file deploy/staging/.env.staging up -d --build
# reverse proxy
sudo cp deploy/staging/Caddyfile.example /etc/caddy/Caddyfile
# set env: NEPSE_STAGING_DOMAIN, NEPSE_STAGING_USER,
#          NEPSE_STAGING_PASSWORD_HASH=$(caddy hash-password),
#          NEPSE_STAGING_SUBJECT, NEPSE_PROXY_SECRET (same value)
sudo systemctl reload caddy
```

Verify: `curl https://$DOMAIN/health` → 200; unauthenticated
`/v1/research/readiness` → 401; `scripts/staging_healthcheck.sh` all OK.

## Upgrade

```bash
git pull && docker compose -f deploy/staging/compose.staging.yaml \
  --env-file deploy/staging/.env.staging up -d --build
```
Volume persists; no migration needed (DuckDB/SQLite auto-init on boot).

## Backup

`scripts/staging_backup.sh /path/to/backups/$(date +%F)` — stop-copy-start,
SHA-256 manifest, DuckDB logical digests, SQLite integrity_check.
Automate daily via cron; alert if `MANIFEST.sha256` older than 26 h
(`staging_healthcheck.sh backup_age` check covers this).

## Rollback — application

```bash
git checkout <previous-sha> && docker compose ... up -d --build
```

## Rollback — data

```bash
RESTORE=1 scripts/staging_backup.sh /path/to/backup
# verifies manifest -> recovery volume -> count+digest equivalence ->
# preserves original as <volume>-pre-restore-<ts> -> health-gated swap
```

## Rollback — release bundle

`staging_release_refresh.py --manifest M --payload-dir D --rollback`
restores the previous `.last-applied-*` generation marker; the prior
DuckDB generation tables remain until explicitly dropped.

## Failure recovery

- Backup fails mid-run: stack left stopped by design — investigate, then
  `docker compose ... start`. No partial backup is trusted (manifest
  self-check + integrity gates run before `start`).
- Restore fails preflight: original volume untouched (recovery volume is
  disposable). Fix backup, retry.
- Restore fails post-swap health check: original preserved at
  `<volume>-pre-restore-<ts>` — swap back manually.
- Import fails: DuckDB transaction rolls back; previous generation
  marker retained.
