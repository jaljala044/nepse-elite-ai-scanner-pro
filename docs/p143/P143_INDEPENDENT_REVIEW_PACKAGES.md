# P143 — Independent-review packages

Date: 2026-11-30 · Prepared for human reviewers. Devin-authored changes are
marked; packages distinguish author work from owner/third-party commits.
**No self-approval is claimed or implied.** GitHub review requests could not be
assigned: the only collaborator identity (`jaljala044`) is also the PR author
identity for these branches, and GitHub rejects self-review requests.

Authorized reviewer: repo owner `jaljala044` (sole collaborator, admin).
A second reviewer would need collaborator access added by the owner.

---

## PR #526 — Docker persistence recreate CI (Devin-authored)

- **Head:** `78ff5f1161a9ae62e88478f2bf29931f1a937843` · base `main` (`e2e28960`)
- **Scope:** extend `scripts/verify_docker_persistence.py` with a
  `--force-recreate` phase; upgrade `.github/workflows/docker-persistence.yml`
  with `push: main` + `workflow_dispatch`, step-summary and artifact evidence.
- **Files:** 3 changed, +56/−10 — workflow, `P4_29_DOCKER_PERSISTENCE_TEST.md`,
  drill script. Nothing else.
- **Tests:** `python3 -m py_compile scripts/verify_docker_persistence.py`;
  54/54 `test_evidence*` at head; CI `restart-persistence` + `unit-tests`.
- **CI:** run https://github.com/jaljala044/nepse-elite-ai-scanner-pro/actions/runs/46481018181 — `restart_and_recreate_persistence_passed`, batch `0a02d0a4-48bd-485c-b706-d3d35f77326e`.
- **Risks:** minimal — synthetic data only, disposable stack, `down -v` always.
  Adds a CI job that runs on backend-touching main pushes (~5–10 min each).
- **Limitations:** single-container restart/recreate only; not host-loss,
  volume-deletion, backup/restore or multi-replica durability.
- **Reviewer checklist:** triggers correct; same named volume across recreate;
  row asserted 3×; evidence captured; teardown unconditional; no secrets;
  failures fail the job.

## PR #527 — P4.29 retention audit + restore-drill log port (Devin-authored port of #83)

- **Head:** `10806c119647f6127353e7b4b6f52a3603a1ec1d` · base `main`
- **Scope:** cherry-pick #83's 3 unique files onto current main.
- **Files:** `backend/app/evidence_backup_operations.py` (new),
  `backend/tests/test_evidence_backup_operations.py` (new),
  `docs/P4_29_BACKUP_RETENTION_OPERATIONS.md` (new). +519.
- **Tests:** `cd backend && PYTHONPATH="../../nepse-smc-data" python3 -m unittest tests.test_evidence_backup_operations` → 8/8 on main base.
- **CI:** all checks green on `10806c11` incl. Docker drill — run 46486888050.
- **Risks:** advisory audit only — `deletion_performed: false`; drill log is
  tamper-evident not tamper-proof (documented); `fcntl` requires POSIX local fs.
- **Limitations:** no real backup/restore/scheduling/encryption implemented or
  claimed; `production_eligible=false`.
- **Reviewer checklist:** retention never deletes; hash chain verified;
  unverified restores rejected; symlink/concurrent-append tests; doc non-claims
  accurate; imports compatible with main's hardened `evidence_backup.py`.

## PR #522 — owner-scoped portfolio web CRUD (mixed authorship)

- **Head:** `1a9627f8720898546afb7e170ab5c6d2a9e48af7` · base `main` · **draft**
- **Scope:** portfolio create/rename/soft-delete in web dashboard via existing
  `/v1/portfolios` API; newest commit adds transaction + holding-preference UI.
- **Devin contribution:** `e009ad24` strengthened `frontend/portfolio.test.cjs`
  (duplicate-submit suppression, 401 session loss, PATCH-500 recovery).
- **Files:** frontend portfolio UI/JS/tests + backend portfolio routes (owner
  isolation already on main).
- **Tests:** `frontend/portfolio.test.cjs` via Electron-bundled Node v24 — PASS;
  33 backend portfolio tests pass; CI build+unit-tests green on `1a9627f8`.
- **Risks:** owner-isolation is the critical invariant — verify every mutation
  path scopes by owner; fabricated valuation must never appear without price
  evidence.
- **Reviewer checklist:** owner scoping on POST/PATCH/DELETE; duplicate-submit
  suppression; session-loss handling; API-failure recovery; no valuation without
  evidence; dashboard refresh correctness.

## PR #523 — HRL ledger regression fixture (test-only)

- **Head:** `a4bed74396a71a0c6bb43996ec291ffac621b8fe` · base `main` · **draft**
- **Scope:** `tests/test_ohlcv_exception_ledger.py` fixture gains HRL
  `project_owner_context`; asserts discrepancy stays `quarantined_unresolved`.
- **Verification:** test FAILS on `main` (missing context + wrong assertion),
  all 5 ledger tests pass on branch — regression fix premise confirmed.
- **CI:** build-and-validate + unit-tests green on `a4bed743`.
- **Reviewer checklist:** fixture matches real HRL record shape; quarantine
  semantics unchanged; no validator weakening.

## PR #525 — P01 staged-archive session evidence (docs/evidence)

- **Head:** `f89133884b2c8db7ce5138dd76a5bc25834042bc` · base `main`
- **Scope:** `docs/p01-recovery-20261130/staged_archive_session_evidence_2026-11-30.{md,json}` — per-date staged-archive findings for the 5 unresolved P01 dates, SHA-256 manifest, 09-03/09-04 label-conflict quantification.
- **CI:** unit-tests green on `f8913388`.
- **Risks:** none to runtime — documentation only; explicitly does NOT apply
  the calendar ruling.
- **Reviewer checklist:** archive hashes match `data/staging/`; lineage caveats
  (kaggle==nepse_historical_floorsheet byte-identical; hf_indices secondary)
  accurate; no session invented; `admitted_records: 0`.

## PRs #469 / #471 — lifecycle (context, not in review package scope)

- #469 head moved to `e86b94de` (merge of main); 62 unverified reproduced — see
  lifecycle matrix. #471 `3cc95909` overlaps lifecycle CSVs/tests; semantic
  rebase needed for whichever lands second. Both draft; coordination comment
  posted on #471.
