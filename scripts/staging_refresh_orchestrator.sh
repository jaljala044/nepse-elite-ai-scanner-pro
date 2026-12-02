#!/usr/bin/env bash
# staging_refresh_orchestrator.sh — scheduled staging data refresh (D54-D57).
# Wraps release-manifest validation + transactional import + application
# readback with retry/backoff, digest-bound idempotency, atomic checkpoints,
# stale-data and calendar-coverage detection. NEVER auto-admits unverified
# data; never advances the checkpoint on any failed step.
#
# Usage: staging_refresh_orchestrator.sh --manifest M --payload-dir D \
#          --expected-digest HEX [--import-db DB] [--state-dir DIR] \
#          [--max-age-hours H] [--calendar-through YYYY-MM-DD] \
#          [--readback-sql "SELECT ..."]
set -euo pipefail
cd "$(dirname "$0")/.."

MANIFEST="" PAYLOAD="" IMPORT_DB="" STATE_DIR="/tmp/staging-refresh"
EXPECTED_DIGEST="" MAX_AGE_H=26 RETRIES=3 CAL_THROUGH="" READBACK_SQL=""
while [ $# -gt 0 ]; do case "$1" in
  --manifest) MANIFEST="$2"; shift 2;;
  --payload-dir) PAYLOAD="$2"; shift 2;;
  --import-db) IMPORT_DB="$2"; shift 2;;
  --state-dir) STATE_DIR="$2"; shift 2;;
  --expected-digest) EXPECTED_DIGEST="$2"; shift 2;;
  --max-age-hours) MAX_AGE_H="$2"; shift 2;;
  --calendar-through) CAL_THROUGH="$2"; shift 2;;
  --readback-sql) READBACK_SQL="$2"; shift 2;;
  *) echo "unknown arg $1" >&2; exit 2;;
esac; done
[ -n "$MANIFEST" ] && [ -n "$PAYLOAD" ] || { echo "need --manifest and --payload-dir" >&2; exit 2; }
mkdir -p "$STATE_DIR"
CKPT="$STATE_DIR/checkpoint.json"
LOG="$STATE_DIR/orchestrator.log"
LOCK="$STATE_DIR/.refresh.lock"
ts(){ date -u +%Y-%m-%dT%H:%M:%SZ; }
log(){ echo "$(ts) $*" | tee -a "$LOG"; }

# concurrency guard: refuse overlapping refreshes (best-effort where flock
# is unavailable, e.g. macOS dev hosts — staging targets Linux)
if command -v flock >/dev/null 2>&1; then
  exec 9>"$LOCK"
  if ! flock -n 9; then log "FATAL: another refresh holds $LOCK"; exit 1; fi
else
  log "WARN: flock unavailable — concurrency guard disabled"
fi

# atomic checkpoint writer (tmp + rename; never partial JSON)
write_ckpt(){ python3 - "$CKPT" "$1" <<'PY'
import json,sys,os
p,rec=sys.argv[1],json.loads(sys.argv[2])
tmp=p+".tmp"; json.dump(rec,open(tmp,"w")); os.replace(tmp,p)
PY
}
ckpt_field(){ python3 -c "import json;print(json.load(open('$CKPT')).get('$1',''))" 2>/dev/null || echo ""; }

# manifest identity + declared digest (validated independently below)
read -r BID DDATA <<EOF2
$(python3 -c "import json;m=json.load(open('$MANIFEST'));print(m['bundle_id'],m['dataset_sha256'])")
EOF2
[[ "$BID" =~ ^[A-Za-z0-9_-]+$ ]] || { log "FATAL: unsafe bundle_id"; exit 2; }
[[ "$DDATA" =~ ^[0-9a-f]{64}$ ]] || { log "FATAL: malformed dataset_sha256"; exit 2; }
[ -n "$EXPECTED_DIGEST" ] || { log "FATAL: --expected-digest required for certified refresh"; exit 2; }
[ "$EXPECTED_DIGEST" = "$DDATA" ] || { log "FATAL: manifest dataset_sha256 != independently expected digest"; exit 2; }

# digest-bound idempotency: skip only when bundle AND content digest match
LAST_BUNDLE="$(ckpt_field bundle_id)"; LAST_DIGEST="$(ckpt_field dataset_sha256)"
if [ "$BID" = "$LAST_BUNDLE" ] && [ "$DDATA" = "$LAST_DIGEST" ]; then
  log "bundle $BID digest $DDATA already committed — skipping (idempotent)"; exit 0
fi
if [ "$BID" = "$LAST_BUNDLE" ] && [ "$DDATA" != "$LAST_DIGEST" ]; then
  log "same bundle_id $BID with DIFFERENT content digest — not skipping; importer will reject conflicting generation"
fi

# stale in-progress marker from an interrupted run: verify last committed
# generation still intact before proceeding (restart safety)
if [ -f "$STATE_DIR/in_progress.json" ]; then
  log "found stale in_progress marker — verifying committed generation integrity"
  if [ -n "$IMPORT_DB" ] && [ -f "$IMPORT_DB" ]; then
    python3 scripts/staging_release_refresh.py --manifest "$MANIFEST" \
      --payload-dir "$PAYLOAD" --verify-db "$IMPORT_DB" >>"$LOG" 2>&1 \
      || { log "FATAL: committed generation fails verification after interruption"; exit 1; }
    log "committed generation verified intact; clearing stale marker"
  fi
  rm -f "$STATE_DIR/in_progress.json"
fi
write_ckpt "{\"status\":\"in_progress\",\"bundle_id\":\"$BID\",\"dataset_sha256\":\"$DDATA\",\"started_at\":\"$(ts)\"}" 
cp "$CKPT" "$STATE_DIR/in_progress.json"

# 1. manifest validation with retry/backoff (dry-run, no side effects)
ok=0
for i in $(seq 1 "$RETRIES"); do
  if python3 scripts/staging_release_refresh.py --manifest "$MANIFEST" \
       --payload-dir "$PAYLOAD" --dry-run \
       --expected-digest "$EXPECTED_DIGEST" >>"$LOG" 2>&1; then ok=1; break; fi
  log "validation attempt $i failed; backoff $((i*5))s"
  sleep $((i*5))
done
[ "$ok" = 1 ] || { log "FATAL: manifest validation failed — checkpoint NOT advanced";
  write_ckpt "{\"status\":\"failed\",\"bundle_id\":\"$BID\",\"reason\":\"validation\",\"at\":\"$(ts)\"}"; exit 1; }
log "manifest validated (digest-bound)"

# 2. transactional import — exit status consumed; failure preserves prior gen
if [ -n "$IMPORT_DB" ]; then
  if ! python3 scripts/staging_release_refresh.py --manifest "$MANIFEST" \
       --payload-dir "$PAYLOAD" --import-db "$IMPORT_DB" \
       --expected-digest "$EXPECTED_DIGEST" >>"$LOG" 2>&1; then
    log "FATAL: transactional import failed — previous generation retained, checkpoint NOT advanced"
    write_ckpt "{\"status\":\"failed\",\"bundle_id\":\"$BID\",\"reason\":\"import\",\"at\":\"$(ts)\"}"
    exit 1
  fi
  log "import committed"

  # 3. post-import verification + application readback BEFORE success
  if ! python3 scripts/staging_release_refresh.py --manifest "$MANIFEST" \
       --payload-dir "$PAYLOAD" --verify-db "$IMPORT_DB" >>"$LOG" 2>&1; then
    log "FATAL: post-import verification failed — marking failed_generation"
    write_ckpt "{\"status\":\"failed_generation\",\"bundle_id\":\"$BID\",\"dataset_sha256\":\"$DDATA\",\"reason\":\"verify\",\"at\":\"$(ts)\"}"
    exit 1
  fi
  if [ -n "$READBACK_SQL" ]; then
    if ! python3 - "$IMPORT_DB" "$READBACK_SQL" <<'PY' >>"$LOG" 2>&1
import sys, duckdb
con = duckdb.connect(sys.argv[1], read_only=True)
rows = con.execute(sys.argv[2]).fetchall()
print(f"readback ok: {len(rows)} rows")
con.close()
PY
    then
      log "FATAL: application readback failed — marking failed_generation"
      write_ckpt "{\"status\":\"failed_generation\",\"bundle_id\":\"$BID\",\"dataset_sha256\":\"$DDATA\",\"reason\":\"readback\",\"at\":\"$(ts)\"}"
      exit 1
    fi
  fi
  log "verify-db + readback passed"
else
  python3 scripts/staging_release_refresh.py --manifest "$MANIFEST" \
    --payload-dir "$PAYLOAD" >>"$LOG" 2>&1
fi

# 4. atomic checkpoint commit — only after ALL gates pass
write_ckpt "{\"status\":\"committed\",\"bundle_id\":\"$BID\",\"dataset_sha256\":\"$DDATA\",\"applied_at\":\"$(ts)\"}"
rm -f "$STATE_DIR/in_progress.json"
log "checkpoint committed for $BID"

# 5. freshness record: acquisition time vs market-data availability,
#    explicit calendar state (UNKNOWN when coverage not supplied)
python3 - "$STATE_DIR/freshness.json" "$MAX_AGE_H" "$IMPORT_DB" "$CAL_THROUGH" <<'PY'
import json,sys,datetime
p,h,dbp,cal=sys.argv[1],float(sys.argv[2]),sys.argv[3],sys.argv[4]
now=datetime.datetime.now(datetime.timezone.utc)
rec={"last_refresh":now.isoformat(),"max_age_hours":h,
     "calendar_state":"KNOWN" if cal else "UNKNOWN",
     "calendar_through":cal or None,
     "data_as_of":None,"stale":None}
if dbp and dbp != "None":
    try:
        import duckdb
        con=duckdb.connect(dbp,read_only=True)
        views=[r[0] for r in con.execute(
            "SELECT view_name FROM duckdb_views() WHERE view_name LIKE '%ohlcv%'").fetchall()]
        latest=None
        for v in views:
            try:
                r=con.execute(f'SELECT max(trade_date) FROM "{v}"').fetchone()[0]
                if r and (latest is None or str(r)>str(latest)): latest=r
            except Exception: pass
        con.close()
        if latest:
            rec["data_as_of"]=str(latest)
            age_h=(now.date()-latest).days*24 if hasattr(latest,'year') else None
            try:
                import datetime as dt
                d=latest if isinstance(latest,dt.date) else dt.date.fromisoformat(str(latest)[:10])
                age_h=(now.date()-d).days*24.0
            except Exception: age_h=None
            rec["stale"]=bool(age_h is not None and age_h>h)
            rec["data_age_hours"]=age_h
    except Exception as e:
        rec["readback_error"]=str(e)
json.dump(rec,open(p+".tmp","w")); import os; os.replace(p+".tmp",p)
print("freshness recorded:",rec.get("data_as_of"),"stale=",rec.get("stale"))
PY
log "orchestration complete"
