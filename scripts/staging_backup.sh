#!/usr/bin/env bash
# staging_backup.sh — consistent, verifiable backup/restore of NEPSE staging.
#
# backup (default):  ./scripts/staging_backup.sh <backup-dir>
# restore:           RESTORE=1 ./scripts/staging_backup.sh <backup-dir>
#
# Safety properties:
#  - Dynamic Compose volume discovery; refuses missing/ambiguous volumes and
#    never creates an empty one.
#  - Stop-copy-start so DuckDB/SQLite are quiescent (no concurrent writes).
#  - SHA-256 manifest over payload; restore preflight verifies it first.
#  - DuckDB validated via scripts/duckdb_validate.py (read-only open, schema,
#    full table scans, per-table row counts -> COUNTS.json). Logical
#    equivalence is checked pre/post restore by comparing counts.
#  - SQLite validated via sqlite3 PRAGMA integrity_check (SQLite only).
#  - Restore goes to a temporary recovery volume, verifies, then swaps;
#    the original volume is preserved as <name>-pre-restore-<ts>.
#  - Restored files are chowned to uid/gid 10001 (app user) so the service
#    can write after restore.
#  - .env.staging excluded unless BACKUP_SECRETS=1 (then mode 600).
set -euo pipefail
umask 077

BACKUP_DIR="${1:?usage: staging_backup.sh <backup-dir>}"
COMPOSE_FILE="deploy/staging/compose.staging.yaml"
ENV_FILE="deploy/staging/.env.staging"
COMPOSE=(docker compose -f "$COMPOSE_FILE" ${ENV_FILE:+--env-file "$ENV_FILE"})
APP_IMAGE="nepse-elite-ai-scanner-pro:staging"
APP_UID=10001

log() { echo ">> $*"; }
die() { echo "ERROR: $*" >&2; exit 1; }

if command -v sha256sum >/dev/null 2>&1; then HASH="sha256sum"; else HASH="shasum -a 256"; fi

# --- discover volume dynamically; reject missing/ambiguous ---------------
vols=$("${COMPOSE[@]}" config --volumes 2>/dev/null || true)
[ "$(printf '%s\n' "$vols" | grep -c .)" = "1" ] || die "expected exactly 1 compose volume, got: $vols"
VOLUME="$vols"
docker volume inspect "$VOLUME" >/dev/null 2>&1 || die "volume '$VOLUME' missing — refusing to create empty volume"
log "volume: $VOLUME"

# run duckdb_validate.py inside the app image against a host dir mounted ro
validate_duckdb() { # $1 = host dir containing market.duckdb, $2 = extra args
  docker run --rm --user "$(id -u):$(id -g)" -v "$1:/data:ro" -v "$PWD/scripts:/scripts:ro" \
    "$APP_IMAGE" python /scripts/duckdb_validate.py /data/market.duckdb $2
}

if [[ "${RESTORE:-0}" == "1" ]]; then
  # ---------- RESTORE ----------
  [ -f "$BACKUP_DIR/MANIFEST.sha256" ] || die "no MANIFEST.sha256 — not a valid backup"
  [ -f "$BACKUP_DIR/COUNTS.json" ] || die "no COUNTS.json — cannot verify logical equivalence"
  log "preflight: verifying manifest"
  (cd "$BACKUP_DIR" && $HASH -c MANIFEST.sha256 >/dev/null) || die "manifest verification failed — backup corrupted or altered"
  [ -d "$BACKUP_DIR/private" ] || die "backup missing private/ payload"

  RECOVER="${VOLUME}-recovery-$(date +%s)"
  PREV="${VOLUME}-pre-restore-$(date +%s)"
  log "creating recovery volume $RECOVER"
  docker volume create "$RECOVER" >/dev/null

  log "restoring into recovery volume"
  docker run --rm -v "$RECOVER:/srv/private" -v "$BACKUP_DIR:/backup:ro" \
    alpine sh -c 'cp -a /backup/private/. /srv/private/ && chown -R 10001:10001 /srv/private'

  log "validating restored DuckDB as app uid $APP_UID (schema + scans + value hashes)"
  docker run --rm --user "$APP_UID:$APP_UID" -v "$RECOVER:/data:ro" -v "$PWD/scripts:/scripts:ro" \
    "$APP_IMAGE" python /scripts/duckdb_validate.py /data/market.duckdb --counts > /tmp/restore-counts.json \
    || die "restored market.duckdb failed validation — aborting, original untouched"
  python3 - "$BACKUP_DIR/COUNTS.json" /tmp/restore-counts.json <<'PY' || die "restored row counts differ from backup — aborting"
import json,sys
a=json.load(open(sys.argv[1])); b=json.load(open(sys.argv[2]))
sys.exit(0 if a==b else 1)
PY
  total=$(python3 -c "import json;d=json.load(open('/tmp/restore-counts.json'));print(sum(v['count'] for v in d.values()))")
  log "row counts + value digests match backup ($total rows)"

  for db in "$BACKUP_DIR"/private/*.sqlite3; do
    [ -e "$db" ] || continue
    base=$(basename "$db")
    docker run --rm -v "$RECOVER:/data:ro" alpine \
      sh -c "apk add --no-cache sqlite >/dev/null 2>&1 && sqlite3 'file:/data/$base?mode=ro' 'PRAGMA integrity_check;' | grep -q '^ok'" \
      || die "sqlite integrity failed for $base"
  done

  log "swapping volumes (original preserved as $PREV)"
  "${COMPOSE[@]}" stop || true
  docker volume create "$PREV" >/dev/null
  docker run --rm -v "$VOLUME:/from:ro" -v "$PREV:/to" alpine sh -c 'cp -a /from/. /to/'
  # verify preservation BEFORE touching the live volume
  src_n=$(docker run --rm -v "$VOLUME:/from:ro" alpine sh -c 'find /from -type f | wc -l')
  dst_n=$(docker run --rm -v "$PREV:/to:ro" alpine sh -c 'find /to -type f | wc -l')
  [ "$src_n" = "$dst_n" ] || die "pre-restore preservation copy incomplete ($src_n vs $dst_n) — aborting"
  "${COMPOSE[@]}" down || true
  docker run --rm -v "$RECOVER:/from:ro" -v "$VOLUME:/to" alpine \
    sh -c 'rm -rf /to/* /to/.[!.]* 2>/dev/null; cp -a /from/. /to/ && chown -R 10001:10001 /to'
  docker volume rm "$RECOVER" >/dev/null
  "${COMPOSE[@]}" up -d
  # post-restore service verification with restart handling
  ok=0
  for i in $(seq 1 60); do
    if curl -fsS --max-time 3 http://127.0.0.1:8000/health >/dev/null 2>&1; then ok=1; break; fi
    sleep 2
  done
  [ "$ok" = 1 ] || die "service did not become healthy after restore — investigate $PREV for rollback"
  log "restore complete + service healthy. Original preserved at $PREV"
  exit 0
fi

# ---------- BACKUP ----------
# A backup is a new snapshot, never an in-place update. An old manifest or
# extra payload must not survive a failed retry. Reserve the destination
# atomically before stopping the service.
mkdir -p -- "$(dirname -- "$BACKUP_DIR")"
mkdir -m 0700 -- "$BACKUP_DIR" || die "backup destination already exists or cannot be created; use a fresh path"
mkdir -m 0700 -- "$BACKUP_DIR/private" "$BACKUP_DIR/config"
log "stopping stack"
"${COMPOSE[@]}" stop

# The live volume is 0700 and belongs to the app UID, not the operator.
# Read it as the app UID and stream to an operator-owned backup directory.
# Never mount the host backup writable in a privileged helper or relax live modes.
docker run --rm --user "$APP_UID:$APP_UID" -v "$VOLUME:/srv/private:ro" \
  alpine tar -C /srv/private -cf - . | tar --no-same-owner -xf - -C "$BACKUP_DIR/private"
chmod -R go-rwx "$BACKUP_DIR/private"
chmod 0700 "$BACKUP_DIR" "$BACKUP_DIR/private" "$BACKUP_DIR/config"

cp "$COMPOSE_FILE" deploy/staging/env.staging.example deploy/staging/Caddyfile.example \
   "$BACKUP_DIR/config/" 2>/dev/null || true
if [[ "${BACKUP_SECRETS:-0}" == "1" && -f "$ENV_FILE" ]]; then
  cp "$ENV_FILE" "$BACKUP_DIR/config/.env.staging"; chmod 600 "$BACKUP_DIR/config/.env.staging"
fi

log "capturing DuckDB logical counts"
if [ -f "$BACKUP_DIR/private/market.duckdb" ]; then
  docker run --rm --user "$(id -u):$(id -g)" -v "$BACKUP_DIR/private:/data:ro" -v "$PWD/scripts:/scripts:ro" \
    "$APP_IMAGE" python /scripts/duckdb_validate.py /data/market.duckdb --counts > "$BACKUP_DIR/COUNTS.json" \
    || die "market.duckdb failed read-only validation — backup NOT trusted; stack left stopped"
fi

log "writing SHA-256 manifest"
( cd "$BACKUP_DIR" && find private config COUNTS.json -type f -print0 2>/dev/null | sort -z | xargs -0 $HASH > MANIFEST.sha256.tmp && mv MANIFEST.sha256.tmp MANIFEST.sha256 )
( cd "$BACKUP_DIR" && $HASH -c MANIFEST.sha256 >/dev/null ) || die "backup self-check failed"

for db in "$BACKUP_DIR"/private/*.sqlite3; do
  [ -e "$db" ] || continue
  base=$(basename "$db")
  docker run --rm -v "$BACKUP_DIR/private:/data:ro" alpine \
    sh -c "apk add --no-cache sqlite >/dev/null 2>&1 && sqlite3 'file:/data/$base?mode=ro' 'PRAGMA integrity_check;' | grep -q '^ok'" \
    || die "sqlite integrity failed for $base — backup NOT trusted"
done

"${COMPOSE[@]}" start || true
log "backup OK -> $BACKUP_DIR"
log "restore: RESTORE=1 $0 $BACKUP_DIR"
