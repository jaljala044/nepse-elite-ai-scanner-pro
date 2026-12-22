# NEPSE V3.1 — Release Modes & Zero-Cost Operations

Date: 2026-12-03 · Branch: `agent9/full-system-release-integration`
Status: READY_FOR_INDEPENDENT_REVIEW (Agent 11)

Five independently testable deployment modes. Each has an env template in
`deploy/modes/`. All modes share the same artifacts: `backend/requirements-lock.txt`
(reproducible pinned install), `deploy/staging/compose.staging.yaml`,
`scripts/staging_backup.sh`, `scripts/staging_healthcheck.sh`,
`scripts/staging_data_freshness.py`, `frontend/` PWA.

| Mode | Env template | Data writes | Auth | Recommendations |
|------|--------------|-------------|------|-----------------|
| A Research-only | `research-only.env.example` | ingest open (dev) | none | disabled (code) |
| B Read-only dashboard | `dashboard-readonly.env.example` | none (admin subjects empty; proxy GET-only) | proxy identity | disabled (code) |
| C Paper-trading | `paper-trading.env.example` | portfolio ledger only | proxy identity + admin data op | disabled (code) |
| D Canonical release | `canonical-release.env.example` | certified bundle import only | proxy identity + gate evidence + digest binding | disabled (code) |
| E Production AI recs | `production-recommendations.env.example` | n/a | n/a | **BLOCKED_EXTERNAL — no enable path exists** |

Mode E is intentionally non-functional: `production_recommendations_enabled=false`
is hard-coded in every research payload (`app/main.py:689-690`,
`scanner_signal_qualification.py:76`, `idpat_*`, `backtest_dashboard_export.py:177`).
Activation requires independent acceptance + owner authorization + a reviewed
code change — not configuration.

## Common operations (all modes)

- **Install:** `pip install -r backend/requirements-lock.txt` (uv-compiled
  py3.12 pins incl. CI-pinned `nepse-shared-validation`); frontend
  `npm ci && npm run build`.
- **Start:** `cd backend && uvicorn app.main:app --host 127.0.0.1 --port 8000`
  with the mode env file sourced. DBs auto-initialize on first connect
  (`NEPSE_API_DATABASE` DuckDB, `NEPSE_PRIVATE_DB`/`NEPSE_PORTFOLIO_DB` SQLite).
- **Backup/restore (Compose-backed staging only):** `scripts/staging_backup.sh <dir>` — quiesced stop-copy-start of the named Compose volume, SHA-256 manifest, DuckDB/SQLite validation, restore to a recovery volume then swap (`RESTORE=1`). This script does **not** back up host paths used by Mode C.
- **Mode C host-path backup:** stop the host-run Uvicorn process first; then back up every configured database path (not just the Compose volume):
  ```bash
  BACKUP_DIR=/absolute/path/to/mode-c-backup
  mkdir -p "$BACKUP_DIR/duckdb" "$BACKUP_DIR/sqlite"
  cp "$NEPSE_API_DATABASE" "$BACKUP_DIR/duckdb/"
  cp "$NEPSE_EVIDENCE_DATABASE" "$BACKUP_DIR/duckdb/"
  sqlite3 "$NEPSE_PRIVATE_DB" ".backup '$BACKUP_DIR/sqlite/accounts.sqlite3'"
  sqlite3 "$NEPSE_PORTFOLIO_DB" ".backup '$BACKUP_DIR/sqlite/portfolio.sqlite3'"
  sqlite3 "$BACKUP_DIR/sqlite/accounts.sqlite3" "PRAGMA integrity_check;"
  sqlite3 "$BACKUP_DIR/sqlite/portfolio.sqlite3" "PRAGMA integrity_check;"
  (cd "$BACKUP_DIR" && find duckdb sqlite -type f -print0 | sort -z | xargs -0 shasum -a 256 > MANIFEST.sha256)
  ```
  Verify the SQLite checks each return `ok` and retain the manifest with the backup. Do not run the Compose-volume backup as a substitute for this host-path backup.
- **Health:** `scripts/staging_healthcheck.sh` — service, auth, freshness,
  backup-age checks; UNKNOWN freshness blocks data-release readiness.
- **Data freshness:** `scripts/staging_data_freshness.py` — certified-calendar
  basis; malformed/stale calendar => `calendar_state=UNKNOWN` and
  `production_recommendation=BLOCKED`.
- **Refresh/rollback:** `scripts/staging_release_refresh.py` (typed import,
  `--verify-db`, `--rollback`) driven by
  `scripts/staging_refresh_orchestrator.sh` (flock/mkdir lock, committed-only
  checkpoints, app-readback gate, freshness-before-commit).

## Mode-specific notes

- **A:** fastest zero-cost path; PWA installable; portfolio endpoints 401.
  Suitable for local review and free static+app hosting within provider limits.
- **B:** pair with `deploy/staging/Caddyfile.example` (basic-auth reverse proxy
  injecting `x-nepse-proxy-secret`/`x-nepse-subject`, stripping client copies).
  Empty `NEPSE_ADMIN_SUBJECTS` makes ingest/import unreachable (403).
- **C:** portfolio ledger writes require authenticated subject; valuations
  remain UNKNOWN without verified marks — by design, never estimated.
- **D:** full chain exercised end-to-end by `scripts/release_rehearsal.py`
  (31/31 PASS, evidence `deploy/staging/evidence/agent9_release_rehearsal_l2_synthetic.json`)
  and failure suite `scripts/failure_scenarios.py` (12/12 PASS). Real
  `admitted_records` stays 0 until genuine owner authorization.
- **E:** see table — selection must fail verification today.

## Free-hosting feasibility (published limits, $0)

- **PWA static shell + API on one free tier** (e.g., Oracle Cloud Always-Free
  VM, Fly.io/Render free tiers): feasible for Mode A/B at review scale.
  DuckDB+SQLite footprints are small; the 15 MiB CSV ingest cap bounds uploads.
- **Constraints to respect:** free tiers suspend idle services, have no SLA,
  and may prohibit commercial redistribution of market data — Mode D/E
  licensing review is required before any public deployment. No domain or
  certificate purchase is needed (Caddy auto-HTTPS or platform-provided TLS).
- **Not feasible at $0:** guaranteed-uptime production hosting, paid market
  data feeds, Apple Developer Program ($99/yr) for iOS App Store distribution —
  PWA Add-to-Home-Screen is the $0 iPhone path.

## Android PWA owner checklist (existing device, Chrome)

1. Serve the app over HTTPS (or localhost for testing).
2. Open in Chrome → menu → "Install app" / "Add to Home screen".
3. Verify icon, standalone window, splash via `manifest.webmanifest` +
   `icons/` (3 valid PNG sizes shipped).
4. Enable airplane mode → relaunch → offline shell loads (SW caches app
   shell only; API data is never cached — stale-data warnings shown).
5. Reconnect → data refreshes; SW update applies on next launch
   (`sw.js` is versioned; `pwa-contract.test.cjs` guards the contract).
6. Confirm no confidential portfolio payloads persist in Cache Storage.

## iPhone PWA owner checklist (existing device, Safari)

1. Open the HTTPS URL in Safari → Share → "Add to Home Screen".
2. Launch from home screen; verify standalone mode and responsive layout
   at 390×844.
3. Airplane-mode launch → offline shell; reconnect → fresh data.
4. After a deploy, reopen twice to pick up the new service worker; verify
   no stale recommendations are displayed as current (API failure states
   are explicit UNKNOWN, never fabricated).

Physical-device acceptance is PENDING_INDEPENDENT_ACCEPTANCE — browser
emulation (Playwright 1440×900 / 768×1024 / 390×844, 43 checks) is CI
evidence only, not device testing.

## Owner operation instructions (summary)

1. Choose a mode; copy the matching `deploy/modes/*.env.example` to `.env`.
2. `pip install -r backend/requirements-lock.txt`; `cd frontend && npm ci && npm run build`.
3. Initialize data: Mode A/B empty start is honest (UNKNOWN states);
   Mode C/D ingest via authenticated CSV or certified bundle import.
4. Schedule `staging_refresh_orchestrator.sh` (cron/systemd) for certified
   refreshes; it enforces locking, checkpoint atomicity, readback gating,
   freshness-before-commit and rollback-on-readback-failure.
5. Monitor via `staging_healthcheck.sh` + `staging_data_freshness.py`.
6. Backup daily via `staging_backup.sh`; test restore quarterly.
7. Never set production-recommendation flags — none exist; never admit
   real records without owner-signed gate approval.

## Financial declaration

Additional development expenditure: $0. Additional monthly operating
expenditure: $0. Paid services activated: NONE. Licensing restrictions:
DOCUMENTED (market-data redistribution rights reviewed per mode; free-tier
hosting limits above). Financial blockers: public production deployment may
require paid hosting only if free-tier limits are exceeded — owner decision.
Production AI recommendations: DISABLED.
