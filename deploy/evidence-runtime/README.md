# Evidence-runtime provisioning

Configuration templates for the fail-closed portfolio evidence boundary.
Nothing in this directory authorizes production use by itself — every
artifact must originate from the approved evidence pipeline and pass the
runtime validators before verified valuations become available.

## Dependencies and order

| Dependency | Source | Required for verified valuation? |
|---|---|---|
| `NEPSE_EVIDENCE_DATABASE` | Approved OHLCV / `sector_membership` ingestion (evidence store) | yes (schema reachable) |
| `NEPSE_QUARANTINE_LEDGER` + `NEPSE_QUARANTINE_LEDGER_SHA256` | Pinned quarantine overlay artifact | yes |
| `NEPSE_SECURITY_MASTER_JSON` | Master-data pipeline, post-admission | yes |
| `NEPSE_CORPORATE_ACTIONS_JSON` | Master-data pipeline, post-admission | no (review-only status) |
| `NEPSE_SMTP/SMS/PUSH_CONFIG` | Operator/provider credentials | no (notifications stay queued/simulated) |

Sector membership is **not** an env file: it is stored as admitted
`sector_membership` records inside the evidence database and resolved
point-in-time under the same rights/quarantine/identity boundary.

## Producing artifacts

| Artifact | Producer (fail-closed converters included) |
|---|---|
| `NEPSE_SECURITY_MASTER_JSON` | `backend/build_security_master_runtime_config.py --input <master-data>/security_master/security_master.csv --expected-sha256 <sha256-of-input> [--admission <admission-manifest.json>] --output <path>` — maps lifecycle evidence status to tiers; `verified_primary_notice` rows set identity/date flags **only** for `security_id`s listed in an independent admission manifest (PA-01); malformed lifecycle dates, duplicate/conflicting identities and overlapping lifecycle intervals are rejected (PA-02/03); empty exports and non-canonical security IDs are rejected (PA-07/08); output is published atomically and a previous valid artifact is preserved on any failure (PA-06) |
| `NEPSE_QUARANTINE_LEDGER` (+SHA256) | `backend/build_runtime_quarantine_ledger.py --input <ohlcv-exception-ledger-1.1.json> --expected-sha256 <sha256-of-input> --output <path>` — carries only `quarantined_unresolved` dispositions plus explicitly authorized `resolved_with_nepse_field_evidence` / `resolved_with_user_authoritative_evidence` exclusions (PA-04); input SHA-256 must match the trusted pin (PA-05); atomic publication preserves the previous ledger on failure (PA-06); prints the output SHA-256 to pin as `NEPSE_QUARANTINE_LEDGER_SHA256` |
| `NEPSE_CORPORATE_ACTIONS_JSON` | No approved producer yet — zeuton-derived actions carry unresolved BS-year dates (`UNVERIFIED_SOURCE_ONLY`); absent config correctly reports `unavailable` |
| Sector membership records | No approved per-symbol membership source exists yet; ingest `sector_membership` records via the evidence pipeline only when admitted |
| `NEPSE_EVIDENCE_DATABASE` | Approved OHLCV ingestion pipeline (`persist_evidence_batch`) |

## Provisioning steps

1. Produce artifacts via the approved pipelines (master-data repo for
   security master / corporate actions; evidence ingestion for the store
   and quarantine overlay). Do not hand-author production records.
   Both converters require `--expected-sha256` of the exact input bytes —
   compute it from the approved artifact (`shasum -a 256 <file>`) and pin
   it in the provisioning record. Security-master verification flags
   additionally require an independent admission manifest
   (`{"admitted_security_ids": [...]}`) produced by the admission pipeline;
   without it the export contains zero verified identities by design.
2. Copy `env.example` values into the deployment secret store.
3. Compute `sha256sum` of the quarantine ledger and pin both env vars.
4. Start the service; check the startup log line
   `evidence-runtime diagnostics` and/or call authenticated
   `GET /v1/portfolios/evidence-runtime` (or run
   `python -m app.evidence_runtime_config` from `backend/`).
5. `valuation_ready: true` requires evidence DB + quarantine + security
   master all `configured`. `unconfigured`/`invalid` stay fail-closed —
   verified valuations report `unavailable`, never fabricated values.

## Validation

- `python -m app.evidence_runtime_config` prints the same diagnostics as
  the endpoint, safe for ops (statuses and counts only).
- Schema violations in the JSON artifacts surface as `invalid`.
- A partial quarantine pin (path without SHA-256 or vice versa) is
  `invalid`.

## Portfolio database migrations and backup

- `NEPSE_PORTFOLIO_DB` (SQLite) migrates idempotently at connect:
  `CREATE TABLE IF NOT EXISTS` plus `PRAGMA`-guarded additive columns
  (`deleted_at`, `ledger_sequence`) and self-repairing sequence backfill.
  The notification outbox migration preserves queued rows.
- Backup: `sqlite3 <db> ".backup <dest>"` for a consistent copy (or stop
  the service and copy the file). Evidence DB (DuckDB) is append-only —
  use the evidence-store backup/restore procedure
  (`docs/P4_27_EVIDENCE_BACKUP_RESTORE.md`).
- Rollback of this feature set is code-revert to the merge-base; all
  portfolio tables are additive and owner-scoped.

## Rollback

- Removing or unpinning any core dependency returns the boundary to
  fail-closed `unavailable` states; no data migration is required.
- The evidence database is append-only; rollback of ingestion is handled
  by the evidence-store backup/restore procedure (see
  `docs/P4_27_EVIDENCE_BACKUP_RESTORE.md`), not by this template.
- Notification transports can be disabled by unsetting their config;
  pending outbox rows for disabled destinations are cancelled.
