# Release manifest — PR #522 portfolio web CRUD + evidence boundary

Branch: `feat/private-portfolio-web-crud`
Repository: `jaljala044/nepse-elite-ai-scanner-pro`
Verified head: `25f747fd8d07949e94f7841167dfdb4c11c6c97e` (+ staging-test commit)
Status: implementation-complete, pending independent technical review.
No merge, self-approval, canonical admission or production activation has
been performed or is implied by this manifest.

## Scope delivered

- Owner-scoped private portfolio web CRUD (Issue #85): create, rename,
  soft-delete, positions, transactions, holding preferences.
- Portfolio analytics: dashboard aggregates, cost-basis concentration
  (top-1/top-3, HHI), effective-dated sector exposure, holding analysis,
  plans, position sizing, alerts with history/acknowledgement/pause,
  CSV exports (formula-injection safe), review-only report.
- Evidence boundary (fail-closed): point-in-time `as_of` cutoffs
  (Asia/Kathmandu), observation/available_at/session-date enforcement,
  approved-rights allow-list, pinned quarantine overlay (SHA-256),
  permanent security identity via security master (ticker-reuse safe),
  effective-dated sector membership, review-only corporate actions,
  crossing-event breakout alerts.
- Notification outbox: atomic claim leases, crash recovery, retry
  backoff, dead-letter, destination cancellation, real SMTP/webhook
  transports (simulated log transport never reported as delivered).
- Runtime provisioning diagnostics: `app/evidence_runtime_config.py`,
  authenticated `GET /v1/portfolios/evidence-runtime`, startup log,
  ops CLI `python -m app.evidence_runtime_config`.
- Deployment templates: `deploy/evidence-runtime/` (env example, JSON
  artifact templates, provisioning/rollback README).

## Exact-head verification

| Check | Result |
|---|---|
| Backend suite | 2,004+ tests OK locally (`PYTHONPATH=<nepse-smc-data> python3 -m unittest discover -s tests`) |
| Frontend | `portfolio.test.cjs` 2/2; `portfolio-format` 11 cases; `portfolio-allocation` 14 assertions |
| Staging acceptance | `test_portfolio_staging_acceptance.py` 5/5 (synthetic fixtures, full pipeline) |
| Hosted CI @ `25f747fd` | 8/8 check-runs success (build ×2, backend-unit-tests ×2, unit-tests, portfolio-tests, evidence-audit, restart-persistence) |
| Performance | evidence PK lookup 46.5ms vs 149.0ms full scan @ 20,001 records (measured locally) |

## Runtime evidence dependencies (fail-closed)

| Variable | Artifact | Required |
|---|---|---|
| `NEPSE_EVIDENCE_DATABASE` | Approved evidence store (OHLCV + `sector_membership` records) | yes |
| `NEPSE_QUARANTINE_LEDGER` + `_SHA256` | Pinned quarantine overlay | yes |
| `NEPSE_SECURITY_MASTER_JSON` | Post-admission security master | yes |
| `NEPSE_CORPORATE_ACTIONS_JSON` | Post-admission corporate actions | no (review-only) |
| `NEPSE_SMTP/SMS/PUSH_CONFIG` | Provider credentials | no |

Until all three core dependencies are pinned, verified valuations
correctly report `unavailable`; the system never fabricates prices.

## Rollback

- Code: revert to the merge-base of this branch; all portfolio tables
  are additive (`portfolio_*`, `notification_*`) and owner-scoped —
  dropping them loses only user-entered accounting data.
- Evidence: append-only store; restore via the evidence-store
  backup/restore procedure (`docs/P4_27_EVIDENCE_BACKUP_RESTORE.md`).
- Config: unsetting any core dependency returns the boundary to
  fail-closed `unavailable`; pending notifications for disabled
  destinations are cancelled automatically.

## Independent acceptance checklist (for reviewers)

- [ ] Diff review of `backend/app/portfolio_*.py`, `evidence_store.py`,
      `evidence_runtime_config.py`, `main.py` route ordering.
- [ ] Confirm no caller-supplied `verified` flag, price or sector map is
      ever trusted (POST bodies accept evidence IDs only).
- [ ] Confirm quarantine/rights/identity failures are fail-closed.
- [ ] Confirm partial valuation is never reported as complete
      (`partial_market_value` separation).
- [ ] Confirm outbox claims are atomic and simulated != delivered.
- [ ] Confirm owner isolation on every route (cross-owner → 404).
- [ ] Re-run backend suite + frontend suites on the exact head.
- [ ] Verify hosted CI check-runs on the exact head SHA.
- [ ] Confirm production provisioning remains an ops task; no
      provisional evidence was admitted by this PR.

## Cross-repository dependencies

- `nepse-master-data` PR #3 (P131 lifecycle sweep): open, mergeable,
  independent of this PR; supplies future security-master/CA artifacts.
- Scanner PRs #469/#471/#523/#525/#526/#527/#529: all open and mergeable;
  none conflict with portfolio files. Recommended merge order is by
  dependency, not PR number — #522 has no hard dependency on them.
- PR #533: unavailable (GitHub 404); removed from backlog.
