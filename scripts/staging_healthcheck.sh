#!/usr/bin/env bash
# staging_healthcheck.sh — executable operational checks for NEPSE staging.
# Prints NAME=OK|FAIL|SKIP|UNKNOWN. Exit 1 if any check FAILs.
# UNKNOWN data freshness is not a service failure, but blocks data-release readiness.
# Loopback/VPN only — never expose output publicly.
set -uo pipefail
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

BASE="${STAGING_BASE:-http://127.0.0.1:8000}"
DOMAIN="${STAGING_DOMAIN:-}"
DATA_DIR="${STAGING_DATA_DIR:-/srv/private}"
BACKUP_DIR="${STAGING_BACKUP_DIR:-}"
MAX_BACKUP_AGE_H="${STAGING_MAX_BACKUP_AGE_H:-26}"
MAX_DATA_AGE_DAYS="${STAGING_MAX_DATA_AGE_DAYS:-10}"
fails=0
unknowns=0
ck() { # ck NAME command...
  local name="$1"; shift
  if "$@" >/dev/null 2>&1; then echo "$name=OK"; else echo "$name=FAIL"; fails=$((fails+1)); fi
}

ck service_health curl -fsS --max-time 5 "$BASE/health"
ck api_readiness curl -fsS --max-time 5 \
  -H "x-nepse-proxy-secret: ${NEPSE_PROXY_SECRET:?set NEPSE_PROXY_SECRET}" \
  -H "x-nepse-subject: ${NEPSE_SUBJECT:-monitor}" \
  "$BASE/v1/research/readiness"
ck auth_gate_rejects bash -c "
  code=\$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 '$BASE/v1/research/readiness')
  [ \"\$code\" = '401' ]"
ck disk_capacity bash -c "
  avail=\$(df -Pk / | awk 'NR==2{print \$4}'); [ \"\$avail\" -gt 2097152 ]"
ck memory_headroom bash -c "
  if docker inspect nepse-elite-ai-scanner-pro >/dev/null 2>&1; then
    docker stats --no-stream --format '{{.MemPerc}}' nepse-elite-ai-scanner-pro | tr -d '%' | awk '{exit (\$1>90)}'
  else exit 0; fi"

if [ -f "$DATA_DIR/market.duckdb" ]; then
  ck db_integrity python3 "$SCRIPT_DIR/duckdb_validate.py" "$DATA_DIR/market.duckdb"
else
  echo "db_integrity=SKIP (no market.duckdb at $DATA_DIR)"
fi

# Missing session evidence is UNKNOWN, never a freshness pass. This healthcheck
# remains non-fatal for service liveness; release readiness must separately
# require data_freshness=OK and checks_unknown=0.
if resp=$(curl -fsS --max-time 10 --connect-timeout 5 \
  -H "x-nepse-proxy-secret: ${NEPSE_PROXY_SECRET:?set NEPSE_PROXY_SECRET}" \
  -H "x-nepse-subject: monitor" "$BASE/v1/research/readiness" 2>/dev/null); then
  freshness=$(printf '%s' "$resp" | python3 "$SCRIPT_DIR/staging_data_freshness.py" \
    --max-age-days "$MAX_DATA_AGE_DAYS" 2>/dev/null || true)
else
  freshness="INVALID"
fi
case "$freshness" in
  FRESH)
    echo "data_freshness=OK"
    ;;
  STALE)
    echo "data_freshness=FAIL (session older than $MAX_DATA_AGE_DAYS days)"
    fails=$((fails+1))
    ;;
  FUTURE)
    echo "data_freshness=FAIL (future-dated session)"
    fails=$((fails+1))
    ;;
  UNKNOWN)
    echo "data_freshness=UNKNOWN (no verified session date)"
    unknowns=$((unknowns+1))
    ;;
  *)
    echo "data_freshness=FAIL (invalid readiness payload or session date)"
    fails=$((fails+1))
    ;;
esac

if [ -n "$BACKUP_DIR" ] && [ -d "$BACKUP_DIR" ]; then
  ck backup_age bash -c "
    newest=\$(find '$BACKUP_DIR' -name MANIFEST.sha256 -printf '%T@\\n' 2>/dev/null | sort -n | tail -1)
    [ -n \"\$newest\" ] && [ \$(( $(date +%s) - ${newest%.*} )) -lt $((MAX_BACKUP_AGE_H*3600)) ]"
else
  echo "backup_age=SKIP (STAGING_BACKUP_DIR unset)"
fi

if [ -n "${RELEASE_MANIFEST:-}" ]; then
  ck release_manifest_integrity python3 scripts/staging_release_refresh.py \
    --manifest "$RELEASE_MANIFEST" --payload-dir "${RELEASE_PAYLOAD_DIR:-.}" --dry-run
else
  echo "release_manifest_integrity=SKIP (RELEASE_MANIFEST unset)"
fi

echo "checks_failed=$fails"
echo "checks_unknown=$unknowns"
exit $((fails>0))
