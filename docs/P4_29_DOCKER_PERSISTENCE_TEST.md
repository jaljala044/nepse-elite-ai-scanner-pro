# P4.29 — Isolated Docker persistence acceptance

Run only on a disposable Docker daemon or with a newly generated isolated project and volume. Never use the retained default volume.

```sh
(
  set -eu
  export COMPOSE_PROJECT_NAME="nepse-drill-$(python -c 'import secrets; print(secrets.token_hex(12))')"
  export NEPSE_DATA_VOLUME="$COMPOSE_PROJECT_NAME"
  export NEPSE_API_PORT=18080
  export NEPSE_PROXY_SECRET="$(python -c 'import secrets; print(secrets.token_hex(32))')"
  if docker volume inspect "$NEPSE_DATA_VOLUME" >/dev/null 2>&1; then
    echo "Refusing existing volume" >&2
    exit 1
  fi
  export NEPSE_DRILL_FRESH=1
  docker compose up --build -d
  python scripts/verify_docker_persistence.py
  # Remove only this newly created isolated project after saving evidence.
  docker compose down --volumes
)
```

Use an unused loopback port. Do not run cleanup against an existing installation. If a command fails, inspect the isolated project's containers and volume before cleanup. Keep the credential in the same shell; never reuse production credentials or print them.

The verifier checks the configured and actual mounted volume, Compose ownership, explicit fresh-volume preflight and credential before writing. It verifies synthetic OHLCV, watchlist, portfolio ledger, retry identity and access isolation before and after restart and recreation.

## Existing installations and rollback

Do not change database bindings on an existing installation until its actual database paths and retained records have been inventoried. Stop all writers before any migration; use SQLite's backup API rather than copying a live database or discarding WAL files. Preserve the original store and a verified backup, reject any existing destination or ambiguous source, verify integrity and exact owner/symbol records, and obtain explicit migration authorization. Never merge conflicting stores automatically.

For rollback of application code, retain the volume-backed NEPSE_PRIVATE_DB binding and valid proxy credential through a separately retained Compose override or equivalent deployment configuration. Verify authenticated owner watchlist and portfolio reads and cross-owner denial before declaring rollback healthy. Never delete the new volume or point back to stale data.

## Boundaries

Synthetic restart/recreation does not establish host-loss recovery, backup/restore, physical migration, production readiness or throughput superiority. Production eligibility remains false.
