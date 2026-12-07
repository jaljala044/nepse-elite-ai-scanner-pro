# P143 — Real-backup operational readiness checklist

Date: 2026-11-30 · Status: **code ready, operational run NOT performed**.
Synthetic Docker persistence evidence exists (PR #526 run 46481018181); that is
NOT a real backup or restore. `production_eligible=false` everywhere.

## What exists on main today (verified)

- `backend/app/evidence_backup.py` — `create_evidence_backup` (verified
  inventory + SHA-256 manifest, never overwrites, destination/source
  overlap + distinct-filesystem guards via `_validate_backup_source_destination`),
  `verify_evidence_backup`, `restore_evidence_backup` (isolated staging,
  post-restore integrity audit, path rebind).
- `scripts/create_evidence_backup.py` — fail-closed operator CLI (P4.30 via #392):
  requires mounted destination (`os.path.ismount`), distinct `st_dev`,
  writer-quiesced attestation, emits JSON report, non-zero on failure.
- `compose.yaml`/`Dockerfile` — single-instance persistent volume `nepse-api-data`.
- Pending #527: `evidence_backup_operations.py` — retention audit (advisory,
  never deletes) + hash-chained restore-drill log.

## Operational checklist — each item needs owner/ops execution + evidence

| # | Requirement | Current state | Evidence needed to close |
|---|---|---|---|
| 1 | Off-host mount & destination | Guarded in code (`ismount`, `st_dev` distinct) but no real destination configured | `findmnt`/`stat -f` output + destination path record on target host |
| 2 | Writer quiescence | `--writers-quiesced` is operator attestation, not a lock | Documented stop/resume procedure + timestamps for every writer (API, capture workflows) |
| 3 | Encryption & key management | Not implemented | Encryption choice, key custody, recovery test record |
| 4 | Backup integrity verification | `verify_evidence_backup` re-reads every payload + SHA-256 | JSON report from a real run on target host |
| 5 | Isolated restore | `restore_evidence_backup` stages + audits before publish | Restore-drill JSONL event (`record_restore_drill`) from a real run |
| 6 | Recovery verification & audit trail | Drill log is tamper-evident append-only (POSIX flock) | Audit output `audit_restore_drill_log` = verified; note: not off-site signed |
| 7 | Retention policy execution | Advisory candidates only (#527); no automated deletion | Owner-approved retention/legal-hold policy + execution log |
| 8 | Scheduling/alerting | None — manual operator runs only | Scheduler config + alert routing decision (owner) |

## Safe paths already tested synthetically

- Docker restart + force-recreate persistence: PASSED on runner (runs
  46480486061, 46481018181, 46486888050).
- Backup create→verify→isolated-restore unit path: covered by
  `test_evidence_backup_restore.py`, `test_evidence_recovery.py`,
  `test_evidence_backup_operator.py` (54 `test_evidence*` pass on main head).

## Explicit non-claims

No real backup has run against production data. No off-host copy exists. No
restore drill has executed outside unit tests. No encryption, immutability or
geographic separation is in place. Until items 1–6 produce verifiable artifacts,
backup posture is **unproven** — fail-closed.
