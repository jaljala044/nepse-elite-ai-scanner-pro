# Staging operations: monitoring, data refresh, recovery

Companion to `STAGING_DEPLOYMENT_GUIDE.md`. Covers T07–T09 acceptance items.

## Monitoring (T09)

No metrics stack is deployed for Phase 1 staging. Minimum viable checks,
run manually or via cron on the host:

| Check | Command | Expected |
|---|---|---|
| Liveness | `curl -fsS https://$DOMAIN/health` | 200 `{"status":"ok"}` |
| Auth gate | `curl -s -o /dev/null -w '%{http_code}' https://$DOMAIN/v1/research/readiness` (no creds) | 401 via proxy |
| Container health | `docker inspect --format '{{.State.Health.Status}}' nepse-elite-ai-scanner-pro` | `healthy` |
| Memory | `docker stats --no-stream nepse-elite-ai-scanner-pro` | < 1 GiB typical |
| Disk | `df -h /var/lib/docker` | > 20% free |
| Data freshness | compare latest bar date in UI/API vs last NEPSE session | within 1 session |
| DB integrity | `python -c "import duckdb; duckdb.connect('/srv/private/market.duckdb', read_only=True).execute('PRAGMA integrity_check')"` inside container | `ok` |

Alerting: none configured. For Phase 1, a daily cron that curls `/health`
and the auth-gate check, mailing/ntfy on failure, is sufficient. Do NOT
expose operational detail publicly — keep checks loopback/VPN-only.

## Data refresh (T07)

Canonical market data is produced by the master-data release pipeline
(`Nepse-master-data`, release manifests + hashes). Staging NEVER imports
unapproved records as production data.

Controlled refresh procedure:
1. Obtain the approved release manifest (versioned, hashed) from the
   release owner (Agent 8 pipeline).
2. Verify manifest hash against the published digest.
3. Copy only `admitted` rows into the staging DuckDB via the existing
   import path (`/v1/imports`, admin subject only) or offline ETL.
4. Record manifest version + hash + timestamp in `deploy/staging/` notes.
5. Rows with admission state other than `admitted` stay quarantined —
   staging may display them only under research labels.

Until a manifest integration exists, staging serves the snapshot baked
into the image (`data/reference/`) — honest `insufficient_evidence`
statuses, not fabricated live data.

## Backup & recovery (T08)

`scripts/staging_backup.sh <dir>` — stop-copy-start backup of the
`/srv/private` volume (DuckDB + SQLite + unified-research) plus config.
Secrets (`.env.staging`) are excluded unless `BACKUP_SECRETS=1`.

Restore: `RESTORE=1 scripts/staging_backup.sh <dir>` on a stopped stack.
Always verify `/health` + a known-symbol query after restore.
Stop-copy-start prevents concurrent-write corruption of DuckDB/SQLite.
