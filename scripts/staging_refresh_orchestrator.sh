#!/usr/bin/env bash
# staging_refresh_orchestrator.sh — scheduled staging data refresh (D54-D76).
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
#          [--app-readback-path /v1/...] [--app-readback-expect STR] \
#          [--expected-state-digest HEX]
set -euo pipefail
cd "$(dirname "$0")/.."

MANIFEST="" PAYLOAD="" IMPORT_DB="" STATE_DIR="/tmp/staging-refresh"
EXPECTED_DIGEST="" MAX_AGE_H=26 CAL_FILE="" CAL_THROUGH="" READBACK_SQL=""
APP_URL="" APP_PATH="" APP_EXPECT="" EXPECTED_STATE_DIGEST=""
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
  --app-readback-expect) APP_EXPECT="$2"; shift 2;;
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
LOCKD="$STATE_DIR/.refresh.lock.d"
ts(){ date -u +%Y-%m-%dT%H:%M:%SZ; }
log(){ echo "$(ts) $*" | tee -a "$LOG"; }

# A (D68): concurrency guard — exclusive execution ownership.
# Primary: flock. Fallback: atomic mkdir lock with PID liveness check.
# Neither available/usable => FAIL CLOSED.
lock_acquired=0
if command -v flock >/dev/null 2>&1; then
  # When flock exists, it is the sole lock mechanism for this state dir.
  # Contention must not fall through to a second, independent mkdir lock.
  exec 9>"$LOCK"
  if flock -n 9; then lock_acquired=1; fi
else
  # mkdir is atomic on POSIX; stale lock removal is allowed only when the
  # recorded owner PID is verifiably dead.
  if mkdir "$LOCKD" 2>/dev/null; then
    echo $$ >"$LOCKD/pid"
    lock_acquired=1
  elif [ -f "$LOCKD/pid" ] && ! kill -0 "$(cat "$LOCKD/pid" 2>/dev/null)" 2>/dev/null; then
    rm -rf "$LOCKD"
    if mkdir "$LOCKD" 2>/dev/null; then
      echo $$ >"$LOCKD/pid"
      lock_acquired=1
    fi
  fi
fi
if [ "$lock_acquired" != 1 ]; then
  log "FATAL: cannot obtain exclusive refresh lock (held or unavailable)"
  exit 1
fi
release_lock(){
  if [ -d "$LOCKD" ] && [ "$(cat "$LOCKD/pid" 2>/dev/null)" = "$$" ]; then rm -rf "$LOCKD"; fi
}
trap release_lock EXIT

# B (D69): all file paths and free-text fields cross into python via argv/env,
# never via shell interpolation inside code strings.
jwrite(){ python3 - "$1" "$2" <<'PY'
import json,sys,os
p,rec=sys.argv[1],json.loads(sys.argv[2])
tmp=p+".tmp"; json.dump(rec,open(tmp,"w")); os.replace(tmp,p)
PY
}
jfield(){ python3 -c 'import json,sys
try: print(json.load(open(sys.argv[1])).get(sys.argv[2],""))
except Exception: print("")' "$1" "$2"; }
fail_rec(){ python3 - "$FAILREC" "$1" "$2" "${BID:-}" "${DDATA:-}" <<'PY'
import json,sys,os,datetime
p,st,reason,bid,dig=sys.argv[1:6]
rec={"status":st,"bundle_id":bid,"dataset_sha256":dig,"reason":reason,
     "at":datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
tmp=p+".tmp"; json.dump(rec,open(tmp,"w")); os.replace(tmp,p)
PY
}

read -r BID DDATA <<EOF2
$(python3 -c 'import json,sys; m=json.load(open(sys.argv[1])); print(m["bundle_id"],m["dataset_sha256"])' "$MANIFEST")
EOF2
[[ "$BID" =~ ^[A-Za-z0-9_-]+$ ]] || { log "FATAL: unsafe bundle_id"; exit 2; }
[[ "$DDATA" =~ ^[0-9a-f]{64}$ ]] || { log "FATAL: malformed dataset_sha256"; exit 2; }
[ -n "$EXPECTED_DIGEST" ] || { log "FATAL: --expected-digest required"; exit 2; }
[ "$EXPECTED_DIGEST" = "$DDATA" ] || { log "FATAL: manifest dataset_sha256 != expected digest"; exit 2; }

verify_db(){
  python3 scripts/staging_release_refresh.py --manifest "$MANIFEST" \
    --payload-dir "$PAYLOAD" --verify-db "$IMPORT_DB" \
    ${EXPECTED_STATE_DIGEST:+--expected-state-digest "$EXPECTED_STATE_DIGEST"} \
    >>"$LOG" 2>&1
}
rollback_db(){
  if [ "${IMPORT_CHANGED:-0}" != 1 ]; then
    log "rollback skipped: import was an idempotent no-op; active bundle unchanged by this run"
    return 2
  fi
  python3 scripts/staging_release_refresh.py --manifest "$MANIFEST" \
    --payload-dir "$PAYLOAD" --import-db "$IMPORT_DB" --rollback \
    --expected-active-bundle "$BID" >>"$LOG" 2>&1
}
app_readback(){
  # Returns 0 only on HTTP 200 AND (when --app-readback-expect given) a body
  # containing the expected generation marker. E: identity/stale check.
  local url="$1" expect="$2" body code
  body=$(mktemp); code=$(curl -s -o "$body" -w '%{http_code}' --max-time 30 "$url" || true); code=${code:-000}
  if [ "$code" != "200" ]; then rm -f "$body"; echo "http_$code"; return 0; fi
  if [ -n "$expect" ] && ! grep -qF "$expect" "$body"; then
    rm -f "$body"; echo "identity_mismatch"; return 0
  fi
  rm -f "$body"; echo "ok"; return 0
}

# K (D75): interrupted-run recovery — verify committed generation before restart
if [ -f "$INPROG" ]; then
  log "stale in_progress marker found — verifying committed generation"
  if [ -n "$IMPORT_DB" ] && [ -f "$IMPORT_DB" ]; then
    verify_db || { log "FATAL: committed generation fails verification after interruption"; exit 1; }
    log "committed generation verified intact"
  fi
  rm -f "$INPROG"
fi

# A+B (D59/D60): idempotent skip ONLY for committed checkpoints, and only after
# the live database passes integrity verification. C (D70): a configured
# import DB that is missing is an integrity failure, never a successful skip.
# I (D76): skip exits BEFORE writing in_progress — no stale marker remains.
LAST_STATUS="$(jfield "$CKPT" status)"
LAST_BUNDLE="$(jfield "$CKPT" bundle_id)"
LAST_DIGEST="$(jfield "$CKPT" dataset_sha256)"
if [ "$LAST_STATUS" = "committed" ] && [ "$BID" = "$LAST_BUNDLE" ] \
   && [ "$DDATA" = "$LAST_DIGEST" ]; then
  if [ -n "$IMPORT_DB" ]; then
    if [ ! -f "$IMPORT_DB" ]; then
      log "FATAL: checkpoint committed but database file MISSING — integrity failure"
      fail_rec integrity_mismatch "committed checkpoint but DB file absent"
      exit 1
    fi
    if verify_db; then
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

jwrite "$INPROG" "{\"bundle_id\":\"$BID\",\"dataset_sha256\":\"$DDATA\",\"started_at\":\"$(ts)\"}"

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
  IMPORT_RESULT="$STATE_DIR/.import-result.$"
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
  elif grep -qF "REACTIVATED $BID:" "$IMPORT_RESULT" \
       || grep -qF "IMPORTED+ACTIVATED $BID:" "$IMPORT_RESULT"; then
    IMPORT_CHANGED=1
    log "import changed the active bundle pointer"
  else
    rm -f "$IMPORT_RESULT"
    log "FATAL: import returned success without a recognized pointer-change result"
    fail_rec failed "import_result_unrecognized"; exit 1
  fi
  rm -f "$IMPORT_RESULT"
  log "import completed"

  # 3a. DB-level verification
  if ! verify_db; then
    log "FATAL: post-import verification failed — attempting guarded rollback"
    if rollback_db; then
      log "rolled back to previous verified generation"
    else
      rc=$?
      if [ "$rc" -eq 2 ]; then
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
      log "FATAL: SQL readback failed — attempting rollback"
      rollback_db || true
      fail_rec failed_generation "readback"; exit 1
    fi
  fi

  # 3c. D (D71): app health failure after import => rollback or blocked state
  if [ -n "$APP_URL" ]; then
    res=$(app_readback "$APP_URL/health" "")
    if [ "$res" != "ok" ]; then
      log "FATAL: app /health readback failed ($res) — rolling back"
      rollback_db || true
      fail_rec failed_generation "app_health"; exit 1
    fi
    if [ -n "$APP_PATH" ]; then
      res=$(app_readback "$APP_URL$APP_PATH" "$APP_EXPECT")
      if [ "$res" != "ok" ]; then
        log "FATAL: app endpoint $APP_PATH readback failed ($res) — rolling back"
        rollback_db || true
        fail_rec failed_generation "app_endpoint"; exit 1
      fi
      log "app endpoint $APP_PATH -> ok"
    fi
  fi
  log "verify-db + readbacks passed"
else
  python3 scripts/staging_release_refresh.py --manifest "$MANIFEST" \
    --payload-dir "$PAYLOAD" >>"$LOG" 2>&1
fi

# 4. F (D73)/I: freshness record BEFORE final commit. Preserve the last
# committed record until a complete replacement is atomically written below.
# The Python writer uses a sibling .tmp plus os.replace, so a failed refresh
# leaves the prior freshness evidence intact and does not publish partial data.
if ! python3 - "$STATE_DIR/freshness.json" "$MAX_AGE_H" "$IMPORT_DB" \
         "$CAL_FILE" "$CAL_THROUGH" <<'PY'
import json,sys,datetime,os,re
p,h,dbp,calfile,calthrough=sys.argv[1],float(sys.argv[2]),sys.argv[3],sys.argv[4],sys.argv[5]
now=datetime.datetime.now(datetime.timezone.utc)
rec={"last_refresh":now.isoformat(),"max_age_hours":h,
     "calendar_state":"UNKNOWN","calendar_through":None,
     "data_as_of":None,"stale":None,"production_recommendation":"BLOCKED"}
sessions=None
if calfile and os.path.isfile(calfile):
    try:
        cj=json.load(open(calfile))
        sessions=cj.get("sessions") or cj.get("trading_sessions") or cj
        if isinstance(sessions,dict): sessions=sessions.get("dates")
        sessions=sorted(str(s)[:10] for s in sessions) if sessions else None
    except Exception: sessions=None
# H (D74): calendar-through is trusted ONLY as a validated ISO date that is
# not future-dated; malformed/stale values degrade to UNKNOWN (production
# stays BLOCKED). A valid value newer than the calendar file is still only
# "KNOWN" for freshness bookkeeping — it never authenticates sessions.
cal_ok=False
if calthrough:
    try:
        cd=datetime.date.fromisoformat(str(calthrough)[:10])
        today=now.date()
        if cd<=today and (today-cd).days<=max(30.0,h/24.0):
            cal_ok=True
    except Exception: cal_ok=False
if cal_ok:
    rec["calendar_state"]="KNOWN"; rec["calendar_through"]=str(calthrough)[:10]
elif sessions:
    rec["calendar_state"]="KNOWN"
latest=None
if dbp and os.path.isfile(dbp):
    try:
        import duckdb
        con=duckdb.connect(dbp,read_only=True)
        views=[r[0] for r in con.execute(
            "SELECT view_name FROM duckdb_views() WHERE view_name LIKE '%ohlcv%'").fetchall()]
        for v in views:
            try:
                cols=[c[0] for c in con.execute('DESCRIBE "'+v+'"').fetchall()]
                dcol=next((c for c in cols
                           if c in ("trade_date","date","session_date","timestamp")),None)
                if not dcol: continue
                r=con.execute('SELECT max("'+dcol+'") FROM "'+v+'"').fetchone()[0]
                if r and (latest is None or str(r)>str(latest)): latest=r
            except Exception: pass
        con.close()
    except Exception as e:
        rec["readback_error"]=str(e)
if latest is not None:
    rec["data_as_of"]=str(latest)[:10]
    d=datetime.date.fromisoformat(rec["data_as_of"])
    if sessions:
        # Use a unit-tested point-in-time helper. No completed session
        # means stale is UNKNOWN, never false/fresh.
        sys.path.insert(0, os.getcwd())
        from scripts.staging_freshness import completed_session_freshness
        rec.update(completed_session_freshness(
            sessions, now=now, data_as_of=rec["data_as_of"]))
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
then
  if [ -n "$IMPORT_DB" ]; then
    log "FATAL: freshness write failed after import — rolling back to previous verified generation"
    rollback_db || true
  fi
  fail_rec failed "freshness"; exit 1
fi
if [ ! -f "$STATE_DIR/freshness.json" ]; then
  log "FATAL: freshness record missing after write — checkpoint NOT committed"
  if [ -n "$IMPORT_DB" ]; then rollback_db || true; fi
  fail_rec failed "freshness"; exit 1
fi

# 5. final commit — committed checkpoint ONLY after every gate passed
jwrite "$CKPT" "{\"status\":\"committed\",\"bundle_id\":\"$BID\",\"dataset_sha256\":\"$DDATA\",\"applied_at\":\"$(ts)\"}"
rm -f "$INPROG"
log "checkpoint committed for $BID"
log "orchestration complete"
