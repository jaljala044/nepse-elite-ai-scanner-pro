#!/usr/bin/env bash
# staging_refresh_orchestrator.sh — scheduled staging data refresh (D54-D67).
#
# checkpoint.json        = LAST COMMITTED refresh only (never failed states)
# in_progress.json       = crash-recovery marker, verified on restart
# last_failure.json      = most recent failure detail (audit only)
# freshness.json         = data-availability vs certified-session freshness
#
# Usage: staging_refresh_orchestrator.sh --manifest M --payload-dir D \
#          --expected-digest HEX [--import-db DB] [--state-dir DIR] \
#          [--max-age-hours H] [--calendar-file F | --calendar-through D] \
#          [--readback-sql "SELECT ..."] [--app-url URL]
#          [--app-readback-path /v1/...] [--expected-state-digest HEX]
set -euo pipefail
cd "$(dirname "$0")/.."

MANIFEST="" PAYLOAD="" IMPORT_DB="" STATE_DIR="/tmp/staging-refresh"
EXPECTED_DIGEST="" MAX_AGE_H=26 CAL_FILE="" CAL_THROUGH="" READBACK_SQL=""
APP_URL="" APP_PATH="" EXPECTED_STATE_DIGEST=""
IMPORT_CHANGED=0
while [ $# -gt 0 ]; do case "$1" in
  --manifest) MANIFEST="$2"; shift 2;;
  --payload-dir) PAYLOAD="$2"; shift 2;;
  --import-db) IMPORT_DB="$2"; shift 2;;
  --state-dir) STATE_DIR="$2"; shift 2;;
  --expected-digest) EXPECTED_DIGEST="$2"; shift 2;;
  --max-age-hours) MAX_AGE_H="$2"; shift 2;;
  --calendar-file) CAL_FILE="$2"; shift 2;;
  --calendar-through) CAL_THROUGH="$2"; shift 2;;
  --readback-sql) READBACK_SQL="$2"; shift 2;;
  --app-url) APP_URL="$2"; shift 2;;
  --app-readback-path) APP_PATH="$2"; shift 2;;
  --expected-state-digest) EXPECTED_STATE_DIGEST="$2"; shift 2;;
  *) echo "unknown arg $1" >&2; exit 2;;
esac; done
[ -n "$MANIFEST" ] && [ -n "$PAYLOAD" ] || { echo "need --manifest and --payload-dir" >&2; exit 2; }
mkdir -p "$STATE_DIR"
CKPT="$STATE_DIR/checkpoint.json"
INPROG="$STATE_DIR/in_progress.json"
FAILREC="$STATE_DIR/last_failure.json"
LOG="$STATE_DIR/orchestrator.log"
LOCK="$STATE_DIR/.refresh.lock"
ts(){ date -u +%Y-%m-%dT%H:%M:%SZ; }
log(){ echo "$(ts) $*" | tee -a "$LOG"; }

# H: concurrency guard — exclusive execution ownership
if command -v flock >/dev/null 2>&1; then
  exec 9>"$LOCK"
  if ! flock -n 9; then log "FATAL: another refresh holds $LOCK"; exit 1; fi
else
  log "WARN: flock unavailable — concurrency guard disabled"
fi

jwrite(){ python3 - "$1" "$2" <<'PY'
import json,sys,os
p,rec=sys.argv[1],json.loads(sys.argv[2])
tmp=p+".tmp"; json.dump(rec,open(tmp,"w")); os.replace(tmp,p)
PY
}
jfield(){ python3 -c "import json;d=json.load(open('$1'));print(d.get('$2',''))" 2>/dev/null || echo ""; }
fail_rec(){ jwrite "$FAILREC" "{\"status\":\"$1\",\"bundle_id\":\"${BID:-}\",\"dataset_sha256\":\"${DDATA:-}\",\"reason\":\"$2\",\"at\":\"$(ts)\"}"; }
rollback_db(){
  if [ "${IMPORT_CHANGED:-0}" != 1 ]; then
    log "rollback skipped: import was an idempotent no-op; active bundle unchanged by this run"
    return 3
  fi
  python3 scripts/staging_release_refresh.py --manifest "$MANIFEST" \
    --payload-dir "$PAYLOAD" --import-db "$IMPORT_DB" --rollback \
    --expected-active-bundle "$BID" >>"$LOG" 2>&1
}

read -r BID DDATA <<EOF2
$(python3 -c "import json;m=json.load(open('$MANIFEST'));print(m['bundle_id'],m['dataset_sha256'])")
EOF2
[[ "$BID" =~ ^[A-Za-z0-9_-]+$ ]] || { log "FATAL: unsafe bundle_id"; exit 2; }
[[ "$DDATA" =~ ^[0-9a-f]{64}$ ]] || { log "FATAL: malformed dataset_sha256"; exit 2; }
[ -n "$EXPECTED_DIGEST" ] || { log "FATAL: --expected-digest required"; exit 2; }
[ "$EXPECTED_DIGEST" = "$DDATA" ] || { log "FATAL: manifest dataset_sha256 != expected digest"; exit 2; }

# K: interrupted-run recovery — verify committed generation before restart
if [ -f "$INPROG" ]; then
  log "stale in_progress marker found — verifying committed generation"
  if [ -n "$IMPORT_DB" ] && [ -f "$IMPORT_DB" ]; then
    python3 scripts/staging_release_refresh.py --manifest "$MANIFEST" \
      --payload-dir "$PAYLOAD" --verify-db "$IMPORT_DB" \
      ${EXPECTED_STATE_DIGEST:+--expected-state-digest "$EXPECTED_STATE_DIGEST"} \
      >>"$LOG" 2>&1 || { log "FATAL: committed generation fails verification after interruption"; exit 1; }
    log "committed generation verified intact"
  fi
  rm -f "$INPROG"
fi
jwrite "$INPROG" "{\"bundle_id\":\"$BID\",\"dataset_sha256\":\"$DDATA\",\"started_at\":\"$(ts)\"}"

# A+B: idempotent skip ONLY for committed checkpoints, and only after the
# live database passes integrity verification (corruption => no skip)
LAST_STATUS="$(jfield "$CKPT" status)"
LAST_BUNDLE="$(jfield "$CKPT" bundle_id)"
LAST_DIGEST="$(jfield "$CKPT" dataset_sha256)"
if [ "$LAST_STATUS" = "committed" ] && [ "$BID" = "$LAST_BUNDLE" ] \
   && [ "$DDATA" = "$LAST_DIGEST" ]; then
  if [ -n "$IMPORT_DB" ] && [ -f "$IMPORT_DB" ]; then
    if python3 scripts/staging_release_refresh.py --manifest "$MANIFEST" \
         --payload-dir "$PAYLOAD" --verify-db "$IMPORT_DB" \
         ${EXPECTED_STATE_DIGEST:+--expected-state-digest "$EXPECTED_STATE_DIGEST"} \
         >>"$LOG" 2>&1; then
      log "committed bundle $BID verified intact — skipping (idempotent)"; exit 0
    fi
    log "FATAL: checkpoint says committed but DB integrity FAILED — no skip, manual intervention required"
    fail_rec integrity_mismatch "committed checkpoint but verify-db failed"
    exit 1
  fi
  log "committed bundle $BID already applied — skipping (idempotent)"; exit 0
fi
if [ "$BID" = "$LAST_BUNDLE" ] && [ "$DDATA" != "$LAST_DIGEST" ]; then
  log "same bundle_id with DIFFERENT digest — importer will reject conflicting generation"
fi

# 1. manifest validation with retry/backoff (dry-run)
ok=0
for i in $(seq 1 3); do
  if python3 scripts/staging_release_refresh.py --manifest "$MANIFEST" \
       --payload-dir "$PAYLOAD" --dry-run \
       --expected-digest "$EXPECTED_DIGEST" >>"$LOG" 2>&1; then ok=1; break; fi
  log "validation attempt $i failed; backoff $((i*5))s"; sleep $((i*5))
done
if [ "$ok" != 1 ]; then
  log "FATAL: manifest validation failed — committed checkpoint unchanged"
  fail_rec failed "validation"; exit 1
fi
log "manifest validated (digest-bound)"

# 2. transactional import
if [ -n "$IMPORT_DB" ]; then
  IMPORT_RESULT="$STATE_DIR/.import-result.$$"
  if ! python3 scripts/staging_release_refresh.py --manifest "$MANIFEST" \
       --payload-dir "$PAYLOAD" --import-db "$IMPORT_DB" \
       --expected-digest "$EXPECTED_DIGEST" >"$IMPORT_RESULT" 2>&1; then
    cat "$IMPORT_RESULT" >>"$LOG"
    rm -f "$IMPORT_RESULT"
    log "FATAL: transactional import failed — previous generation retained"
    fail_rec failed "import"; exit 1
  fi
  cat "$IMPORT_RESULT" >>"$LOG"
  if grep -qF "IDEMPOTENT $BID:" "$IMPORT_RESULT"; then
    IMPORT_CHANGED=0
    log "import was an idempotent no-op; active bundle was not changed"
  elif grep -qF "IMPORTED+ACTIVATED $BID:" "$IMPORT_RESULT"; then
    IMPORT_CHANGED=1
    log "import changed the active bundle pointer"
  else
    rm -f "$IMPORT_RESULT"
    log "FATAL: import returned success without a recognized pointer-change result"
    fail_rec failed "import_result_unrecognized"; exit 1
  fi
  rm -f "$IMPORT_RESULT"

  # 3a. DB-level verification
  if ! python3 scripts/staging_release_refresh.py --manifest "$MANIFEST" \
       --payload-dir "$PAYLOAD" --verify-db "$IMPORT_DB" \
       ${EXPECTED_STATE_DIGEST:+--expected-state-digest "$EXPECTED_STATE_DIGEST"} \
       >>"$LOG" 2>&1; then
    log "FATAL: post-import verification failed — attempting guarded rollback"
    if rollback_db; then
      log "rolled back to previous verified generation"
    else
      rc=$?
      if [ "$rc" -eq 3 ]; then
        log "rollback not required: this import was an idempotent no-op"
      else
        log "rollback unavailable/failed — active generation may remain; operator action required"
      fi
    fi
    fail_rec failed_generation "verify"; exit 1
  fi

  # 3b. SQL-level application readback
  if [ -n "$READBACK_SQL" ]; then
    if ! python3 - "$IMPORT_DB" "$READBACK_SQL" <<'PY' >>"$LOG" 2>&1
import sys, duckdb
con = duckdb.connect(sys.argv[1], read_only=True)
rows = con.execute(sys.argv[2]).fetchall()
print(f"readback ok: {len(rows)} rows")
con.close()
PY
    then
      log "FATAL: SQL readback failed — attempting guarded rollback"
      rollback_db || true
      fail_rec failed_generation "readback"; exit 1
    fi
  fi

  # 3c. E: real application endpoint readback (not just SQL)
  if [ -n "$APP_URL" ]; then
    code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 "$APP_URL/health" || echo 000)
    if [ "$code" != "200" ]; then
      log "FATAL: app /health returned $code — deployment not accepting"
      rollback_db || true
      fail_rec failed_generation "app_health"; exit 1
    fi
    if [ -n "$APP_PATH" ]; then
      code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 30 "$APP_URL$APP_PATH" || echo 000)
      if [ "$code" != "200" ]; then
        log "FATAL: app endpoint $APP_PATH returned $code — attempting guarded rollback"
        rollback_db || true
        fail_rec failed_generation "app_endpoint"; exit 1
      fi
      log "app endpoint $APP_PATH -> $code"
    fi
  fi
  log "verify-db + readbacks passed"
else
  python3 scripts/staging_release_refresh.py --manifest "$MANIFEST" \
    --payload-dir "$PAYLOAD" >>"$LOG" 2>&1
fi

# 4. freshness record BEFORE final commit — write failure must block commit
python3 - "$STATE_DIR/freshness.json" "$MAX_AGE_H" "$IMPORT_DB" \
         "$CAL_FILE" "$CAL_THROUGH" <<'PY'
import json,sys,datetime,os
p,h,dbp,calfile,calthrough=sys.argv[1],float(sys.argv[2]),sys.argv[3],sys.argv[4],sys.argv[5]
now=datetime.datetime.now(datetime.timezone.utc)
rec={"last_refresh":now.isoformat(),"max_age_hours":h,
     "calendar_state":"UNKNOWN","calendar_through":calthrough or None,
     "data_as_of":None,"stale":None,"production_recommendation":"BLOCKED"}
sessions=None
if calfile and os.path.isfile(calfile):
    try:
        cj=json.load(open(calfile))
        sessions=cj.get("sessions") or cj.get("trading_sessions") or cj
        if isinstance(sessions,dict): sessions=sessions.get("dates")
        sessions=sorted(str(s)[:10] for s in sessions) if sessions else None
    except Exception: sessions=None
if calthrough: rec["calendar_state"]="KNOWN"; rec["calendar_through"]=calthrough
elif sessions: rec["calendar_state"]="KNOWN"
latest=None
if dbp and os.path.isfile(dbp):
    try:
        import duckdb
        con=duckdb.connect(dbp,read_only=True)
        views=[r[0] for r in con.execute(
            "SELECT view_name FROM duckdb_views() WHERE view_name LIKE '%ohlcv%'").fetchall()]
        for v in views:
            try:
                r=con.execute(f'SELECT max(trade_date) FROM "{v}"').fetchone()[0]
                if r and (latest is None or str(r)>str(latest)): latest=r
            except Exception: pass
        con.close()
    except Exception as e:
        rec["readback_error"]=str(e)
if latest is not None:
    rec["data_as_of"]=str(latest)[:10]
    d=datetime.date.fromisoformat(rec["data_as_of"])
    if sessions:
        # F: freshness vs certified trading sessions — expected latest
        # session is the most recent session date <= today (NPT-naive date)
        today=now.date().isoformat()
        past=[s for s in sessions if s<=today]
        expected=past[-1] if past else None
        rec["expected_session"]=expected
        rec["stale"]=bool(expected and rec["data_as_of"]<expected)
        rec["freshness_basis"]="certified_sessions"
    else:
        age_h=(now.date()-d).days*24.0
        rec["data_age_hours"]=age_h
        rec["stale"]=bool(age_h>h)
        rec["freshness_basis"]="wall_clock_no_calendar"
if rec["stale"] is False and rec["calendar_state"]=="KNOWN":
    rec["production_recommendation"]="REVIEW_ELIGIBLE"
json.dump(rec,open(p+".tmp","w")); os.replace(p+".tmp",p)
print("freshness:",rec.get("data_as_of"),"stale=",rec.get("stale"),
      "calendar=",rec["calendar_state"])
PY
if [ ! -f "$STATE_DIR/freshness.json" ]; then
  log "FATAL: freshness record missing after write — checkpoint NOT committed"
  fail_rec failed "freshness"; exit 1
fi

# 5. final commit — committed checkpoint ONLY after every gate passed
jwrite "$CKPT" "{\"status\":\"committed\",\"bundle_id\":\"$BID\",\"dataset_sha256\":\"$DDATA\",\"applied_at\":\"$(ts)\"}"
rm -f "$INPROG"
log "checkpoint committed for $BID"
log "orchestration complete"
