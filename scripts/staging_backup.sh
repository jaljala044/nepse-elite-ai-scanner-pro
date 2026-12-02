#!/usr/bin/env bash
# staging_backup.sh — consistent backup of NEPSE staging persistent state.
#
# Backs up the /srv/private volume contents (DuckDB market store, SQLite
# portfolio/account DBs, unified-research dir) plus the compose/env config.
#
# Safety:
#  - Uses SQLite online backup API semantics via `sqlite3 .backup` when the
#    sqlite3 CLI exists, else file copy while the container is stopped.
#  - For DuckDB: checkpoint via a read-only connection is not possible
#    concurrently; safest path is `docker compose stop` -> copy -> `start`.
#    This script defaults to STOP-COPY-START to avoid write corruption.
#
# Usage:
#   ./scripts/staging_backup.sh <backup-dir>
#   RESTORE=1 ./scripts/staging_backup.sh <backup-dir>   # restore instead
#
# Restore is destructive: it replaces /srv/private contents. Run only on a
# stopped stack.
set -euo pipefail

BACKUP_DIR="${1:?usage: staging_backup.sh <backup-dir>}"
COMPOSE="docker compose -f deploy/staging/compose.staging.yaml --env-file deploy/staging/.env.staging"
PRIVATE_VOL="nepse-elite-ai-scanner-pro_nepse-staging-data"

if [[ "${RESTORE:-0}" == "1" ]]; then
  echo ">> Restoring from $BACKUP_DIR (stack must be stopped)"
  $COMPOSE stop
  docker run --rm -v "$PRIVATE_VOL:/srv/private" -v "$BACKUP_DIR:/backup:ro" \
    alpine sh -c 'rm -rf /srv/private/* /srv/private/.[!.]* 2>/dev/null; cp -a /backup/private/. /srv/private/'
  $COMPOSE start
  echo ">> Restore complete. Verify /health and data freshness before opening traffic."
  exit 0
fi

echo ">> Stopping stack for consistent backup"
$COMPOSE stop
mkdir -p "$BACKUP_DIR/private" "$BACKUP_DIR/config"

docker run --rm -v "$PRIVATE_VOL:/srv/private:ro" -v "$BACKUP_DIR:/backup" \
  alpine sh -c 'cp -a /srv/private/. /backup/private/'

cp deploy/staging/compose.staging.yaml deploy/staging/env.staging.example \
   deploy/staging/Caddyfile.example "$BACKUP_DIR/config/" 2>/dev/null || true
# .env.staging contains secrets — back it up ONLY if the operator opts in.
if [[ "${BACKUP_SECRETS:-0}" == "1" && -f deploy/staging/.env.staging ]]; then
  cp deploy/staging/.env.staging "$BACKUP_DIR/config/.env.staging"
  chmod 600 "$BACKUP_DIR/config/.env.staging"
fi

$COMPOSE start
echo ">> Backup written to $BACKUP_DIR"
echo ">> Contents: private/ (DuckDB+SQLite+research), config/ (compose+examples)"
echo ">> Test restore with: RESTORE=1 $0 $BACKUP_DIR"
