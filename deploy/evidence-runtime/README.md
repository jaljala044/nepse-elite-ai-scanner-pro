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
| `NEPSE_SECURITY_MASTER_PROVENANCE_JSON` + `_SHA256` | Sidecar emitted by the security-master adapter; required before any verification flag resolves | yes when flags present |
| `NEPSE_RUNTIME_GENERATION_JSON` + `_SHA256` | `runtime_generation_manifest.v1` pinning all runtime artifacts | optional consistency boundary |
| `NEPSE_CORPORATE_ACTIONS_JSON` | Master-data pipeline, post-admission | no (review-only status) |
| `NEPSE_SMTP/SMS/PUSH_CONFIG` | Operator/provider credentials | no (notifications stay queued/simulated) |

Sector membership is **not** an env file: it is stored as admitted
`sector_membership` records inside the evidence database and resolved
point-in-time under the same rights/quarantine/identity boundary.

## Producing artifacts

| Artifact | Producer (fail-closed converters included) |
|---|---|
| `NEPSE_SECURITY_MASTER_JSON` | `backend/build_security_master_runtime_config.py --input <master-data>/security_master/security_master.csv --expected-sha256 <sha256-of-input> [--admission <manifest> --admission-sha256 <sha256>] [--approval-authorities <registry> --approval-authorities-sha256 <sha256> --approval-key-file <key>] --output <path>` — accepts both the legacy `{"admitted_security_ids": [...]}` manifest and Agent 1's `authenticated_admission_manifest.v1` (schema auto-detected from digest-verified bytes). v1 entries carry normalized decision fields plus a `p150.approval.v1` HMAC attestation (`hmac-sha256:<hex>` over canonical JSON of `{approval_schema, decision_kind, authority_id, key_id, decision}`) that must verify against a digest-pinned `p150.approval_authorities.v1` registry and an externally held key — asserted `APPROVED`/reviewer fields alone never authorize, and an empty registry authorizes nothing. Grants must additionally bind security identity, approved lifecycle interval, evidence ids, source-artifact digest, independent decision id, authorized reviewer, approval timestamp, `p150.authorization.v1` policy, an identity-authorizing `permitted_use`, `APPROVED` + `independent_review`, and carry no revocation/supersession; the grant interval must cover the row's lifecycle interval or no flag is set. Malformed lifecycle dates, duplicate/conflicting identities and overlapping intervals are rejected (PA-02/03); empty exports and non-canonical security IDs are rejected (PA-07/08); inputs are hashed and parsed from the same verified bytes; output + `.provenance.json` sidecar publish atomically (PA-06) |
| `NEPSE_QUARANTINE_LEDGER` (+SHA256) | `backend/build_runtime_quarantine_ledger.py --input <ohlcv-exception-ledger-1.1.json> --expected-sha256 <sha256-of-input> [--resolutions <quarantine_resolution_manifest.v1> --resolutions-sha256 <sha256>] [--approval-authorities <registry> --approval-authorities-sha256 <sha256> --approval-key-file <key>] --output <path>` — carries `quarantined_unresolved` dispositions; records claiming `resolved_with_nepse_field_evidence` / `resolved_with_user_authoritative_evidence` are **held quarantined** unless a digest-pinned resolution manifest binds their exact `exception_id` + quarantine key (`security_id`, `symbol`, `trade_date`, `price_basis`) to an authorized independent `RELEASE_FROM_QUARANTINE` decision whose `p150.approval.v1` HMAC attestation verifies against the pinned authority registry and external key (T05). Disposition names alone never release. Input SHA-256 must match the trusted pin (PA-05); atomic publication preserves the previous ledger on failure (PA-06); prints the output SHA-256 to pin as `NEPSE_QUARANTINE_LEDGER_SHA256` |
| `NEPSE_CORPORATE_ACTIONS_JSON` | No approved producer yet — zeuton-derived actions carry unresolved BS-year dates (`UNVERIFIED_SOURCE_ONLY`); absent config correctly reports `unavailable`. The master-data PR #8 reference bundle's 6,501 candidates are all `scanner_record_eligible=false`/`adjustment_eligible=false` and are **rejected for runtime use** by the consumer |
| Sector membership records | No approved per-symbol membership source exists yet; the PR #8 bundle adapter reports `unavailable` (`no_canonical_sector_membership_source_in_master_data`) — enforced, never emitted |
| Broker identities | No verified registry exists; the PR #8 bundle adapter reports `unavailable` (`no_verified_broker_identity_registry`) — enforced, never emitted |
| `NEPSE_EVIDENCE_DATABASE` | Approved OHLCV ingestion pipeline (`persist_evidence_batch`) |

## PR #8 reference bundle consumer (review-only)

`backend/consume_scanner_reference_bundle.py` validates the master-data
`scanner_reference_bundle.v1` export (PR #8, commit `c331be7`) and emits
exactly one artifact: `security_master.review-only.json` — the 281
records with **all verification flags false**.

```
python consume_scanner_reference_bundle.py \
    --bundle <master-data>/evidence/scanner_reference_bundle_2026-12-01.json \
    --expected-sha256 <sha256-of-bundle> \
    --bundle-root <master-data-repo-root> \
    --output-dir <dest> [--admission <manifest.json>] \
    [--approval-authorities <registry.json> \
     --approval-authorities-sha256 <sha256> \
     --approval-key-file <key-file>]
```

Consumer-side enforcement (fail-closed):

- Bundle envelope must declare `admitted_records: 0` and
  `production_activation: false`; every artifact's pinned SHA-256 is
  verified against the file under `--bundle-root`.
- Any security-master record arriving with `stable_id_verified` or
  `effective_date_verified` set **fails the entire export** — bundle
  flags are never production authorization. An `--admission` manifest is
  digest-pinned via `--admission-sha256`, validated and reported
  (`admitted_matches_in_bundle`) but cannot
  upgrade review-only records: the bundle carries no primary-tier
  lifecycle evidence, so verified identities still require the
  CSV-pipeline adapter (`build_security_master_runtime_config.py`) with
  an authenticated admission manifest.
- Corporate-action candidates must all be fully ineligible; no
  `NEPSE_CORPORATE_ACTIONS_JSON` is produced.
- `sector_membership`/`broker_identities` adapters must report
  `unavailable`; `quarantine` must report `quarantined`; all
  `source_rights` entries must have `admission_allowed: false`; the
  `release_gate` must have `canonical_security_master_admission: false`.
- Outputs publish atomically; failures preserve previous artifacts and
  still write `consumer_report.json` for ops forensics.
- Embedded authorization manifests carrying decision entries must have
  each entry's `p150.approval.v1` HMAC attestation verify against the
  `--approval-authorities`/`--approval-authorities-sha256` registry pin
  and `--approval-key-file`/`NEPSE_APPROVAL_KEY` key. Without a
  configured trust anchor any non-empty manifest fails the export;
  empty manifests (`NO_AUTHORIZED_*`) authorize nothing and need no
  key.

Verified against the real PR #8 bundle: 26 pinned artifacts digest-
verified, 281 review-only records emitted, all adapter contracts
enforced; the emitted file loads through `_load_security_master` with
zero verified identities.

Updated for the HMAC producer head (master-data PR #8 head
`6a174e85`, which adds `p150.approval.v1` signed decisions and the
`p150.approval_authorities.v1` trusted-authority registry):
28/28 artifacts digest-verified including the pinned
`authenticated_admission_manifest` (`0c163eef…`, status
`NO_AUTHORIZED_ADMISSIONS`) and `quarantine_resolution_manifest`
(`7e8d369a…`, status `NO_AUTHORIZED_RESOLUTIONS`); bundle SHA-256
`240d6e47…`; 281 review-only records emitted; 6,501 corporate-action
candidates rejected for runtime; acceptance record
`integration_result: passed` (`authorization_acceptance.v1`). The
committed `evidence/approval_authorities.json` registry is empty
(`authorities: []`) — it authorizes nothing, and production stays
fail-closed until the approval owner activates real authority entries
and supplies the external HMAC key. Against the real 1.1 exception
ledger (1,339 records) the quarantine adapter still **holds** the 7
claimed-resolved dispositions quarantined — no resolution manifest
authorizes them yet.

## Runtime generation manifest (atomic activation, T09)

`runtime_generation_manifest.v1` pins the complete runtime artifact set
(security master, provenance sidecar, quarantine ledger, corporate
actions) by environment variable and SHA-256, preventing a mixed
generation — e.g. a newly provisioned master paired with a stale
quarantine ledger or a revoked approval sidecar.

```
python verify_runtime_generation.py check \
    --manifest /etc/nepse/runtime_generation.json \
    --expected-sha256 <sha256-of-manifest>
python verify_runtime_generation.py activate \
    --manifest /etc/nepse/runtime_generation.json \
    --expected-sha256 <sha256-of-manifest> \
    --pointer /etc/nepse/active_generation.json
python verify_runtime_generation.py status --pointer /etc/nepse/active_generation.json
```

- `check` validates schema, per-artifact digests on disk, revocation
  (`revoked_at`/`superseded_by`/`status`), and `valid_until` expiry.
- `activate` publishes `active_generation.json` atomically **only**
  after every artifact verifies; a failed run preserves the previous
  pointer, so rollback = re-activating the prior manifest.
- Runtime enforcement: set `NEPSE_RUNTIME_GENERATION_JSON` +
  `NEPSE_RUNTIME_GENERATION_SHA256`. Every tracked artifact
  (`NEPSE_SECURITY_MASTER_JSON`, `NEPSE_SECURITY_MASTER_PROVENANCE_JSON`,
  `NEPSE_CORPORATE_ACTIONS_JSON`, `NEPSE_QUARANTINE_LEDGER`) must then
  match its manifest digest or fail closed. Diagnostics expose the
  generation under `runtime_generation` in `diagnose()`.

## Provisioning steps

1. Produce artifacts via the approved pipelines (master-data repo for
   security master / corporate actions; evidence ingestion for the store
   and quarantine overlay). Do not hand-author production records.
   Both converters require `--expected-sha256` of the exact input bytes —
   compute it from the approved artifact (`shasum -a 256 <file>`) and pin
   it in the provisioning record. Security-master verification flags
   additionally require an independent admission manifest
   (`{"admitted_security_ids": [...]}`) or Agent 1's
   `authenticated_admission_manifest.v1` produced by the authorization
   pipeline, pinned by `--admission-sha256`; without it the export
   contains zero verified identities by design. Quarantine exclusions
   additionally require `--resolutions` + `--resolutions-sha256`
   (`quarantine_resolution_manifest.v1`); without it every
   claimed-resolved record stays quarantined. All verified inputs are
   parsed from the same bytes that were hashed — there is no
   hash/parse substitution window.
2. Copy `env.example` values into the deployment secret store. When a
   generation manifest is used, run `verify_runtime_generation.py
   check`/`activate` first and pin `NEPSE_RUNTIME_GENERATION_*`.
3. Compute `sha256sum` of the quarantine ledger and pin both env vars.
4. Start the service; check the startup log line
   `evidence-runtime diagnostics` and/or call authenticated
   `GET /v1/portfolios/evidence-runtime` (or run
   `python -m app.evidence_runtime_config` from `backend/`).
   Diagnostics now distinguish `review_only`,
   `independently_authorized`, `authorization_unavailable` and
   `authorization_rejected` (with `authorization_reason`, e.g.
   `revoked_or_superseded`, `authorization_expired`,
   `missing_admission_binding`, `generation_mismatch`) plus the
   `runtime_generation` block — an unavailable dependency is never
   reported healthy (T18).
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
- Authorization artifacts (admission manifests, resolution manifests,
  provenance sidecars, generation manifests and the
  `active_generation.json` pointer) are immutable, digest-pinned files —
  back them up alongside the artifacts they describe. Recovery must
  re-pin the **same digests**; a restored sidecar whose
  `revoked_at`/`superseded_by`/`status` marks the approval invalid, or
  whose `valid_until` has elapsed, continues to fail closed — recovery
  never reactivates revoked or unauthorized evidence (T17).
- Rollback of this feature set is code-revert to the merge-base; all
  portfolio tables are additive and owner-scoped. For artifact
  rollback, re-run `verify_runtime_generation.py activate` against the
  previous generation manifest — the atomic pointer swap restores the
  prior authorized set without touching user data.

## Rollback

- Removing or unpinning any core dependency returns the boundary to
  fail-closed `unavailable` states; no data migration is required.
- The evidence database is append-only; rollback of ingestion is handled
  by the evidence-store backup/restore procedure (see
  `docs/P4_27_EVIDENCE_BACKUP_RESTORE.md`), not by this template.
- Notification transports can be disabled by unsetting their config;
  pending outbox rows for disabled destinations are cancelled.
