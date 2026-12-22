#!/usr/bin/env bash
# staging_healthcheck.sh — executable operational checks for NEPSE staging.
# Prints one line per check: NAME=OK|FAIL detail. Exit 1 if any FAIL.
# Loopback/VPN only — never expose output publicly.
set -uo pipefail

BASE="${STAGING_BASE:-http://127.0.0.1:8000}"
DOMAIN="${STAGING_DOMAIN:-}"
DATA_DIR="${STAGING_DATA_DIR:-/srv/private}"
BACKUP_DIR="${STAGING_BACKUP_DIR:-}"
MAX_BACKUP_AGE_H="${STAGING_MAX_BACKUP_AGE_H:-26}"
fails=0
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
  ck db_integrity python3 scripts/duckdb_validate.py "$DATA_DIR/market.duckdb"
else
  echo "db_integrity=SKIP (no market.duckdb at $DATA_DIR)"
fi

ck data_freshness bash -c "
  latest=\$(curl -fsS --max-time 10 -H 'x-nepse-proxy-secret: ${NEPSE_PROXY_SECRET}' -H 'x-nepse-subject: monitor' '$BASE/v1/research/readiness' | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get(\"latest_session\",d.get(\"as_of\",\"\")))' 2>/dev/null)
  [ -n \"\$latest\" ]"

if [ -n "$BACKUP_DIR" ] && [ -d "$BACKUP_DIR" ]; then
  ck backup_age bash -c "
    newest=\$(find '$BACKUP_DIR' -name MANIFEST.sha256 -printf '%T@\n' 2>/dev/null | sort -n | tail -1)
    [ -n \"\$newest\" ] && [ \$(( $(date +%s) - ${newest%.*} )) -lt $((MAX_BACKUP_AGE_H*3600)) ]"
else
  echo "backup_age=SKIP (STAGING_BACKUP_DIR unset)"
fi

if [ -n "${RELEASE_MANIFEST:-}" ]; then
  if [ -z "${RELEASE_MANIFEST_SHA256:-}" ]; then
    echo "release_manifest_integrity=FAIL (RELEASE_MANIFEST_SHA256 is required)"
    fails=$((fails+1))
  else
    ck release_manifest_integrity python3 scripts/staging_release_refresh.py \
      --manifest "$RELEASE_MANIFEST" \
      --expected-manifest-sha256 "$RELEASE_MANIFEST_SHA256" \
      --dry-run --require-quarantine
  fi
else
  echo "release_manifest_integrity=SKIP (RELEASE_MANIFEST unset)"
fi

echo "checks_failed=$fails"
exit $((fails>0))
