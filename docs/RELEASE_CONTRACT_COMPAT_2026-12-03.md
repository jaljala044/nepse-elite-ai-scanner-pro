# Release Contract Compatibility — T09

Date: 2026-12-03 · Consumer head: this branch · Producer: `md-agent8-release` @ `ed9ef0c5` (`agent8/l3-final-release-hardening`, contains L2 `6ce240a7`)

## Reported configurations reconciled

| Source | files[] entries | CSV payload tables | Notes |
|---|---|---|---|
| Agent 8 "15 files / 12 typed tables" | — | — | Older/pre-sidecar bundle shape; not present in current producer evidence. Treated as legacy report, superseded by measured manifests below. |
| Agent 8 real bundles (rel-2026-12-02k/m/n/p/q/r/s) | 21–23 | 19–20 | No turnover sidecar yet; newest `..._2026-12-02s` = 23 files / 20 CSV |
| Agent 9 synthetic L2 rehearsal bundle | 24 | 21 | Adds `certification/canonical_record_turnover_<stamp>.csv` sidecar + one extra held/cert artifact vs real shape |
| Agent 9 consumer typed import | — | 21 views | One DuckDB staging table/view per CSV in `files[]` |

The counts differ because they measure different things:

- **files[] entries** = every hash-bound payload artifact, including
  non-CSV members (`scanner_manifest.json`, `held/duplicate_reconciliation.json`,
  certification summary JSON).
- **CSV payload tables** = `files[]` members ending `.csv`; the consumer
  creates exactly one typed staging table per CSV (sanitized stem).
- **"12 typed tables"** = logical canonical coverage: 12 yearly
  `canonical/ohlcv_YYYY.csv` partitions are ONE logical OHLCV table
  partitioned by year — plus dataset/held/certification relations.

## Bundle composition (nepse-release-manifest/2, current)

Mandatory payload groups:

| Group | Paths | Required? |
|---|---|---|
| Canonical OHLCV | `canonical/ohlcv_2015.csv` … `ohlcv_2026.csv` (12 yearly partitions; only years with admitted rows emitted) | Required (≥1) |
| Pre-2011 archive | `archive_pre2011/ohlcv_pre2011.csv` | Optional (only when pre-2011 admitted rows exist; hard-excluded from canonical) |
| Datasets | `datasets/{floorsheet,broker_aggregates,market_indices,sector_indices,sector_history,corporate_actions}/*.csv` | Emitted per producer availability; each carries `dataset_admission_states` (RESEARCH_ONLY/REFERENCE_BOUND/BLOCKED) |
| Held ledgers | `held/held_records.csv`, `held/duplicate_groups.csv`, `held/duplicate_reconciliation.json` | Required |
| Certification | `certification/canonical_record_certification_<stamp>.csv` + `_summary_<stamp>.json` | **Mandatory** — bound via `record_eligibility.{certification_ledger,certification_summary}{,_sha256}` |
| Turnover sidecar | `certification/canonical_record_turnover_<stamp>.csv` | Optional-but-bound — when present, `record_eligibility.{turnover_sidecar,turnover_sidecar_sha256}` must match `files[]` exactly (consumer now enforces, `nepse-turnover-reader/1`) |
| Scanner manifest | `scanner_manifest.json` | Required |

## Schema versions

- Producer emits `schema: "nepse-release-manifest/2"`, `schema_version: 1`.
- Consumer `staging_release_refresh.py` accepts **only** `/2` + `schema_version==1`;
  `/1` and any other value are rejected as unsupported (fail-closed).
- Producer-side `tools/bundle_contract.py` (`nepse-release-contract/1`) accepts
  `/1|/2` for forward compatibility validation; it additionally enforces
  staging_only/research_only/production_activation=false/
  admitted_records=0/generation_immutable/release-gate-required/self-activation
  guards that the consumer re-checks independently.

## Compatibility rules (consumer-enforced)

1. `files[]` path safety: relative, no `..`, no symlinks, no duplicates.
2. Every `files[]` entry's `sha256` must match payload bytes; `payload_sha256`
   coverage must be complete in both directions.
3. `dataset_sha256` recomputed from verified files must equal manifest value;
   `--expected-digest` binds an independently supplied digest.
4. Certification ledger + summary paths and sha256 must match
   `record_eligibility` bindings; summary `canonical_files_sha256` must match
   recomputation over canonical files.
5. `dataset_admission_states`: only RESEARCH_ONLY / REFERENCE_BOUND / BLOCKED
   allowed; PRODUCTION/ADMITTED/CANONICAL states fail.
6. `admitted_records != 0` always rejected; `eligible_records > 0` requires
   `--allow-eligible-records` + bound `--release-gate-evidence`.
7. Turnover sidecar: declared path+sha256 must appear in `files[]` with exact
   sha256 (added this cycle); readers must use `scripts/verified_turnover.py`
   (`nepse-turnover-reader/1`) — hash-verified, duplicate-free, Decimal-exact,
   MISSING never zero; `eligible_only` mode restricts to ELIGIBLE ledger keys.
8. Unsupported schema versions and missing mandatory files reject before any
   DB write; import is transactional (single tx, ROLLBACK on error).

## Turnover reader adoption

`scripts/verified_turnover.py` is Agent 8's `tools/verified_turnover.py`
(`nepse-turnover-reader/1`) ported verbatim into the consumer repo so
application-side consumers share the single authenticated join point:
sidecar bytes must sha256-match `record_eligibility.turnover_sidecar_sha256`
or `--expected-sha256`; keys unique; Decimal-exact; absent keys → MISSING.
