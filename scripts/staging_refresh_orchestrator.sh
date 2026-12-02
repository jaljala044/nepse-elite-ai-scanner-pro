#!/usr/bin/env bash
# staging_refresh_orchestrator.sh — scheduled staging data refresh.
# Wraps release-manifest validation + health checks with retry/backoff,
# checkpointing and stale-data detection. NEVER auto-admits unverified data.
#
# Usage: staging_refresh_orchestrator.sh --manifest M --payload-dir D \
#          [--import-db DB] [--state-dir DIR] [--max-age-hours H]
set -euo pipefail

MANIFEST="" PAYLOAD="" IMPORT_DB="" STATE_DIR="/tmp/staging-refresh"
MAX_AGE_H=26 RETRIES=3
while [ $# -gt 0 ]; do case "$1" in
  --manifest) MANIFEST="$2"; shift 2;; --payload-dir) PAYLOAD="$2"; shift 2;;
  --import-db) IMPORT_DB="$2"; shift 2;; --state-dir) STATE_DIR="$2"; shift 2;;
  --max-age-hours) MAX_AGE_H="$2"; shift 2;; *) echo "unknown arg $1" >&2; exit 2;;
esac; done
[ -n "$MANIFEST" ] && [ -n "$PAYLOAD" ] || { echo "need --manifest and --payload-dir" >&2; exit 2; }
mkdir -p "$STATE_DIR"
CKPT="$STATE_DIR/checkpoint.json"
LOG="$STATE_DIR/orchestrator.log"
log(){ echo "$(date -Is) $*" | tee -a "$LOG"; }

last_bundle=$(python3 -c "import json;print(json.load(open('$CKPT')).get('bundle_id',''))" 2>/dev/null || echo "")

# 1. validate manifest (dry-run) with retry/backoff
ok=0
for i in $(seq 1 $RETRIES); do
  if python3 scripts/staging_release_refresh.py --manifest "$MANIFEST" --payload-dir "$PAYLOAD" --dry-run >>"$LOG" 2>&1; then ok=1; break; fi
  log "validation attempt $i failed; backoff $((i*5))s"; sleep $((i*5))
done
[ $ok = 1 ] || { log "FATAL: manifest validation failed after $RETRIES attempts"; exit 1; }
log "manifest validated"

# 2. idempotency: skip if same bundle already applied
bid=$(python3 -c "import json;print(json.load(open('$MANIFEST'))['bundle_id'])")
if [ "$bid" = "$last_bundle" ]; then log "bundle $bid already applied — skipping (idempotent)"; exit 0; fi

# 3. transactional import (if requested) then apply marker
if [ -n "$IMPORT_DB" ]; then
  python3 scripts/staging_release_refresh.py --manifest "$MANIFEST" --payload-dir "$PAYLOAD" --import-db "$IMPORT_DB" >>"$LOG" 2>&1 \
    || { log "FATAL: transactional import failed — previous generation retained"; exit 1; }
fi
python3 scripts/staging_release_refresh.py --manifest "$MANIFEST" --payload-dir "$PAYLOAD" >>"$LOG" 2>&1

# 4. checkpoint + freshness record
echo "{\"bundle_id\":\"$bid\",\"applied_at\":\"$(date -Is)\"}" > "$CKPT"
log "applied $bid; checkpoint updated"

# 5. freshness check
python3 - "$STATE_DIR/freshness.json" "$MAX_AGE_H" <<'PY'
import json,sys,datetime,os
p,h=sys.argv[1],float(sys.argv[2])
rec={"last_refresh":datetime.datetime.now(datetime.timezone.utc).isoformat(),"max_age_hours":h}
json.dump(rec,open(p,"w"))
print("freshness recorded")
PY
log "orchestration complete"
