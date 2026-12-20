# Staging operations: monitoring, data refresh, recovery

Companion to `STAGING_DEPLOYMENT_GUIDE.md`. Covers T07–T09 acceptance items.

## Monitoring (T09)

No metrics stack is deployed for Phase 1 staging. Minimum viable checks,
run manually or via cron on the host:

| Check | Command | Expected |
|---|---|---|
| Liveness | `curl -fsS https://$DOMAIN/health` | 200 `{"status":"ok"}` |
| Auth gate | `curl -s -o /dev/null -w '%{http_code}' https://$DOMAIN/v1/research/readiness` (no creds) | 401 via proxy |
| Container health | `docker inspect --format '{{.State.Health.Status}}' nepse-elite-ai-scanner-pro` | `healthy` |
| Memory | `docker stats --no-stream nepse-elite-ai-scanner-pro` | < 1 GiB typical |
| Disk | `df -h /var/lib/docker` | > 20% free |
| Data freshness | compare latest bar date in UI/API vs last NEPSE session | within 1 session |
| DB integrity | `python -c "import duckdb; duckdb.connect('/srv/private/market.duckdb', read_only=True).execute('PRAGMA integrity_check')"` inside container | `ok` |

Alerting: none configured. For Phase 1, a daily cron that curls `/health`
and the auth-gate check, mailing/ntfy on failure, is sufficient. Do NOT
expose operational detail publicly — keep checks loopback/VPN-only.

## Data refresh (T07)

Canonical market data is produced by the master-data release pipeline
(`Nepse-master-data`, release manifests + hashes). Staging NEVER creates
canonical admissions or promotes research-only/quarantined rows.

The supported refresh is an **offline, hash-bound import**. Do not use
`/v1/imports` as a release shortcut. The API must be stopped for the entire
apply and readback operation.

1. Obtain the exact immutable release manifest and CSV payload, plus the
   independently published SHA-256 of the manifest, from the release owner.
   The digest must arrive through a separate trusted channel; never calculate
   the expected digest from the manifest being checked.
2. Configure the staging database path and the independently pinned quarantine
   ledger path, SHA-256 and source commit pins. The refresh refuses an apply
   when the quarantine ledger is not pinned.
3. Run a dry run with the separate digest:
   ```sh
   export RELEASE_MANIFEST_SHA256='<independently published manifest SHA-256>'
   export NEPSE_API_DATABASE=/srv/private/market.duckdb
   python3 scripts/staging_release_refresh.py \
     --manifest /srv/releases/release.json \
     --expected-manifest-sha256 "$RELEASE_MANIFEST_SHA256" --dry-run
   ```
4. Stop the staging stack, then run the importer as a one-shot container so it
   uses the actual nepse-staging-data named volume mounted at /srv/private.
   Mount the immutable release directory read-only. Compose interpolation must
   use the same env file for stop, run and start. The chained commands
   intentionally leave staging stopped if stop or import fails:
   ~~~sh
   set -e
   COMPOSE="docker compose -f deploy/staging/compose.staging.yaml --env-file deploy/staging/.env.staging"
   $COMPOSE stop nepse-staging &&
   $COMPOSE run --rm --no-deps \
     --volume /srv/releases:/srv/releases:ro \
     -e RELEASE_MANIFEST_SHA256="$RELEASE_MANIFEST_SHA256" \
     nepse-staging python3 scripts/staging_release_refresh.py \
       --manifest /srv/releases/release.json \
       --expected-manifest-sha256 "$RELEASE_MANIFEST_SHA256" --offline-confirmed &&
   $COMPOSE start nepse-staging
   ~~~
   Do not run the host-side importer against a guessed /srv/private path.
   The one-shot container and serving container must use the same named volume.
5. The importer verifies the manifest bytes, CSV payload digest, exact
   manifest-to-payload row coverage, server-owned canonical approvals,
   reviewed row values, point-in-time eligibility and the pinned quarantine
   ledger before writing. It then reads back each persisted OHLCV row, the
   deterministic ingestion batch and runtime-visible state. A digest-bound
   readback receipt is published only after every readback succeeds.
6. Before the database write, the importer creates a durable write-ahead
   binding from release version to manifest SHA-256 in the database-scoped
   sidecar. This binding is fsynced and is intentionally retained even if
   persistence or readback fails: only a retry with the same manifest bytes
   and digest may proceed. A different digest cannot reuse that version.
   The successful readback receipt is separate and is published only after
   physical and runtime readback both pass.
7. The database batch identity is derived from the manifest digest. Re-running
   the exact same release is idempotent, including after restoring a database
   backup taken before the release. A receipt is historical evidence, not proof
   that the current restored database contains the release. The supported
   restore copies forward the current database-scoped binding/receipt sidecar
   into the verified recovery volume before swapping it into service. If the
   restored backup and current sidecar contain different digests for the same
   version, both pins remain present and the importer fails closed.
8. The refresh serializes all release versions targeting the same database across processes.
   Its lock, immutable version bindings and digest-bound receipts live beside
   the exact target DuckDB file in a database-scoped sidecar directory on the
   same named volume, not beside the manifest. This prevents a second manifest
   directory from bypassing a version binding. If any validation or readback
   fails, no success receipt is published, but the version binding remains.
   Preserve the manifest, payload, database and logs; investigate, then retry
   with the exact same bytes and digest. Do not delete bindings/receipts or edit
   the database manually to force a retry.

The healthcheck validates a configured release only when both
`RELEASE_MANIFEST` and the independently supplied
`RELEASE_MANIFEST_SHA256` are present. A manifest without its trusted digest
is a failed integrity check, not a skipped check. The healthcheck also requires
pinned quarantine evidence, even though the standalone diagnostic dry-run
can run without those pins.

Until a real certified release is supplied and independently approved,
staging continues to serve the snapshot baked into the image
(`data/reference/`) — honest `insufficient_evidence` statuses, not
fabricated live data. No live staging host or persistent release target is
implied by CI acceptance.

## Backup & recovery (T08)

`scripts/staging_backup.sh <dir>` — stop-copy-start backup of the
`/srv/private` volume (DuckDB + SQLite + unified-research) plus config.
Secrets (`.env.staging`) are excluded unless `BACKUP_SECRETS=1`.

Restore: `RESTORE=1 scripts/staging_backup.sh <dir>` on a stopped stack.
Always verify `/health` + a known-symbol query after restore.
Stop-copy-start prevents concurrent-write corruption of DuckDB/SQLite.
