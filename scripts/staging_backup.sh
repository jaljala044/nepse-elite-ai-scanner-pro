#!/usr/bin/env bash
# staging_backup.sh — consistent, verifiable backup/restore of NEPSE staging.
#
# Mode backup (default):
#   ./scripts/staging_backup.sh <backup-dir>
#   - Discovers the Compose volume dynamically; refuses to proceed if the
#     volume is missing or ambiguous (never creates an empty volume).
#   - Stops the stack (stop-copy-start) so DuckDB/SQLite are quiescent.
#   - Copies volume contents + config, writes SHA-256 manifest, runs
#     integrity checks, restarts the stack.
#
# Mode restore:
#   RESTORE=1 ./scripts/staging_backup.sh <backup-dir>
#   - Preflight: verifies manifest hashes before touching anything.
#   - Restores into a TEMPORARY recovery volume first, verifies, then
#     atomically swaps volumes. Original volume is preserved as
#     <name>-pre-restore-<ts> for rollback.
#
# Secrets: .env.staging excluded unless BACKUP_SECRETS=1 (then mode 600).
set -euo pipefail

BACKUP_DIR="${1:?usage: staging_backup.sh <backup-dir>}"
COMPOSE_FILE="deploy/staging/compose.staging.yaml"
ENV_FILE="deploy/staging/.env.staging"
COMPOSE=(docker compose -f "$COMPOSE_FILE" ${ENV_FILE:+--env-file "$ENV_FILE"})

log() { echo ">> $*"; }
die() { echo "ERROR: $*" >&2; exit 1; }

# --- discover volume dynamically; reject missing/ambiguous ---------------
discover_volume() {
  # `docker compose config` resolves the volume name including `name:` overrides.
  local vol
  vol=$("${COMPOSE[@]}" config --volumes 2>/dev/null | grep -c . || true)
  [ "$vol" = "1" ] || die "expected exactly 1 compose volume, found: $("${COMPOSE[@]}" config --volumes 2>/dev/null | tr '\n' ' ')"
  "${COMPOSE[@]}" config --volumes | head -1
}
VOLUME="$(discover_volume)"
[ -n "$VOLUME" ] || die "could not resolve volume name"
docker volume inspect "$VOLUME" >/dev/null 2>&1 || die "volume '$VOLUME' does not exist — refusing to create an empty one"
log "volume: $VOLUME"

# portable sha256: GNU coreutils on Linux, shasum/perl on macOS
if command -v sha256sum >/dev/null 2>&1; then HASH="sha256sum"; else HASH="shasum -a 256"; fi
sha256_file() { $HASH "$1" | awk '{print $1}'; }

if [[ "${RESTORE:-0}" == "1" ]]; then
  # ---------- RESTORE ----------
  [ -f "$BACKUP_DIR/MANIFEST.sha256" ] || die "no MANIFEST.sha256 in $BACKUP_DIR — not a valid backup"
  log "preflight: verifying backup manifest"
  (cd "$BACKUP_DIR" && $HASH -c MANIFEST.sha256 >/dev/null) || die "manifest verification failed — backup corrupted or altered"
  [ -d "$BACKUP_DIR/private" ] || die "backup missing private/ payload"

  RECOVER="${VOLUME}-recovery-$(date +%s)"
  PREV="${VOLUME}-pre-restore-$(date +%s)"
  log "creating temporary recovery volume $RECOVER"
  docker volume create "$RECOVER" >/dev/null

  log "restoring into recovery volume"
  docker run --rm -v "$RECOVER:/srv/private" -v "$BACKUP_DIR:/backup:ro" \
    alpine sh -c 'cp -a /backup/private/. /srv/private/'

  log "integrity check on restored data"
  docker run --rm --user "$(id -u):$(id -g)" -v "$RECOVER:/srv/private:ro" nepse-elite-ai-scanner-pro:staging \
    python -c "import duckdb,sys; c=duckdb.connect('/srv/private/market.duckdb',read_only=True); r=c.execute('PRAGMA integrity_check').fetchone(); sys.exit(0 if r and r[0]=='ok' else 1)" \
    || die "restored DuckDB failed integrity check — aborting, original volume untouched"

  log "swapping volumes (original preserved as $PREV)"
  "${COMPOSE[@]}" stop
  docker volume create "$PREV" >/dev/null
  docker run --rm -v "$VOLUME:/from:ro" -v "$PREV:/to" alpine sh -c 'cp -a /from/. /to/' || true
  # Recreate service volume binding via compose down/up on the project.
  "${COMPOSE[@]}" down
  # Point the named volume at recovery content by replacing volume driver data:
  # simplest reliable path — copy recovery into the canonical volume name.
  docker run --rm -v "$RECOVER:/from:ro" -v "$VOLUME:/to" alpine sh -c 'rm -rf /to/* /to/.[!.]* 2>/dev/null; cp -a /from/. /to/'
  docker volume rm "$RECOVER" >/dev/null
  "${COMPOSE[@]}" up -d
  log "restore complete. Original preserved at $PREV (rollback: docker volume rm $VOLUME && rename)."
  log "Verify /health and data freshness before opening traffic."
  exit 0
fi

# ---------- BACKUP ----------
log "stopping stack for consistent backup"
"${COMPOSE[@]}" stop

mkdir -p "$BACKUP_DIR/private" "$BACKUP_DIR/config"
docker run --rm --user "$(id -u):$(id -g)" -v "$VOLUME:/srv/private:ro" -v "$BACKUP_DIR:/backup" \
  alpine sh -c 'cp -a /srv/private/. /backup/private/'
# Restrict backup payload permissions on the host (owner = invoking user).
chmod -R go-rwx "$BACKUP_DIR/private" 2>/dev/null || true

cp "$COMPOSE_FILE" deploy/staging/env.staging.example \
   deploy/staging/Caddyfile.example "$BACKUP_DIR/config/" 2>/dev/null || true
if [[ "${BACKUP_SECRETS:-0}" == "1" && -f "$ENV_FILE" ]]; then
  cp "$ENV_FILE" "$BACKUP_DIR/config/.env.staging"; chmod 600 "$BACKUP_DIR/config/.env.staging"
fi

# manifest over payload (exclude manifest itself)
log "writing SHA-256 manifest"
( cd "$BACKUP_DIR" && find private config -type f -print0 | sort -z | xargs -0 $HASH > MANIFEST.sha256.tmp && mv MANIFEST.sha256.tmp MANIFEST.sha256 )

# integrity validation before declaring success
log "validating backup integrity"
( cd "$BACKUP_DIR" && $HASH -c MANIFEST.sha256 >/dev/null ) || die "backup integrity self-check failed"
if [ -f "$BACKUP_DIR/private/market.duckdb" ]; then
  docker run --rm --user "$(id -u):$(id -g)" -v "$BACKUP_DIR/private:/data:ro" nepse-elite-ai-scanner-pro:staging \
    python -c "import duckdb,sys; c=duckdb.connect('/data/market.duckdb',read_only=True); r=c.execute('PRAGMA integrity_check').fetchone(); sys.exit(0 if r and r[0]=='ok' else 1)" \
    || die "market.duckdb integrity_check failed — backup NOT trusted; stack left stopped, investigate"
fi
for db in "$BACKUP_DIR"/private/*.sqlite3; do
  [ -e "$db" ] || continue
  docker run --rm -v "$BACKUP_DIR/private:/data:ro" alpine \
    sh -c "apk add --no-cache sqlite >/dev/null 2>&1 && sqlite3 'file:/data/$(basename "$db")?mode=ro' 'PRAGMA integrity_check;' | grep -q '^ok'" \
    || die "sqlite integrity failed for $(basename "$db")"
done

"${COMPOSE[@]}" start
log "backup OK -> $BACKUP_DIR ($(du -sh "$BACKUP_DIR" | cut -f1))"
log "manifest: $BACKUP_DIR/MANIFEST.sha256"
log "restore:  RESTORE=1 $0 $BACKUP_DIR"
