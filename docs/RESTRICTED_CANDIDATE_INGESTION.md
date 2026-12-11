# Restricted candidate ingestion (Agent 9)

Status: **restricted staging only — production HOLD, AI/BUY DISABLED.**
Certified records: **0**. Admitted records: **0**.

## Scope

Agent 9 produced a historical candidate database. It is not canonical market
data, not exchange-certified and not admitted. The ingestion path in
`backend/app/restricted_candidate_ingestion.py` copies it into a separate
restricted DuckDB store so later review can work from an immutable, auditable
copy without promoting anything.

The source database is opened read-only. Nothing in this path writes to the
production API database (`backend/data/nepse-api.duckdb`) or to
`daily_ohlcv`.

## Evidence pins

| Item | Value |
| --- | --- |
| Handover | `workspaces/agent9-handover/handover.json` |
| Source database | `workspaces/restricted_staging/nepse_candidates_1b42c06e5ef2aed6.duckdb` |
| Source database SHA-256 | `39821dc5a813109e242e0e1d922ae9c696b8913e91e8b03d3ddab7511f606b47` |
| Upstream source SHA-256 (receipt-recorded) | `1b42c06e5ef2aed628a36a285b6abf862b776468cafc3db31b8b36f750de1dee` |
| Source table | `restricted_candidates` |
| Source rows / distinct rows | 127777 / 127777 |
| Certified / admitted | 0 / 0 |

The database file digest was recomputed before and after ingestion and matched
the handover pin. The upstream source artifact was not supplied, so its digest
is only the value recorded in `restricted_staging/receipt.json`; it was **not**
re-hashed. This limitation is reported as `upstream_artifact_rehashed: false`.

## Controls

- **Schema pin:** the source table must expose exactly the 16 pinned candidate
  columns in order.
- **Row validation:** every row must have a non-empty symbol, a canonical
  `YYYY-MM-DD` trade date, and must not claim `ADMITTED` or `CERTIFIED`.
- **Deterministic identity:** `candidate_id` is SHA-256 over the exact 16 source
  values (fixed order, NULL sentinel, no coercion). Replays therefore reproduce
  the same identities.
- **Atomic write:** candidate rows and the import-batch receipt are written in a
  single DuckDB transaction; any failure rolls back both.
- **Duplicate protection:** `candidate_id` is the primary key and inserts use
  `ON CONFLICT DO NOTHING`. Re-imports insert 0 rows and report the duplicates.
- **Admission block:** imported rows are always `NOT_ADMITTED` with
  `certified = FALSE`. Table constraints reject any other admission status or
  any certified row. No automatic release path exists.
- **Production isolation:** `admitted_candidates()` returns only rows marked
  `ADMITTED` *and* certified, so it currently returns nothing. The status
  endpoint reports counts/checks only and never emits candidate payloads.

## Usage

```bash
cd backend
python3 import_restricted_candidates.py \
  --handover ../../agent9-handover/handover.json \
  --receipt ../../restricted_staging/receipt.json \
  --database data/nepse-restricted-candidates.duckdb \
  --report-json data/reports/agent9_restricted_import.json
```

Add `--verify-only` to recompute integrity without importing.

Read-only API status: `GET /v1/research/restricted-candidates/status`
(configure `NEPSE_RESTRICTED_CANDIDATE_DB`; defaults to the staged database in
`backend/data`). It returns `production: HOLD`, `ai_buy: DISABLED`,
`production_eligible: false` and `records_exposed: 0`.

## Observed run (2026-12-11)

- First import: 127777 inserted, 0 duplicates, 201 symbols, trade dates
  2015-01-01 through 2026-07-24, all integrity checks `true`.
- Replay: 0 inserted, 127777 duplicates, rows on disk unchanged at 127777.
- Integrity: duplicate-free, no certified records, no admitted records,
  production blocked.

The generated database and report are local staging outputs and are not
committed. Re-imports do not promote or certify any record.

## Not done

No certification, admission, canonical promotion, ranking, signal, backtest,
merge or deployment. Those require independent claim-specific evidence and
review under `docs/EVIDENCE_ACCEPTANCE_POLICY.md`.
