# FINAL APPLICATION CONSOLIDATION — F01–F07

**Date:** 2026-12-04 · **Agent:** 9 · **Budget:** $0
**Branch:** `agent9/l3-final-application-qualification` (PR #566,
base PR #563 @ `c73ef4bc`)
**Head at freeze:** `b3655109` (+ this doc commit)
**Hosted CI at assignment start:** 7/7 SUCCESS on `13d301f1`;
staging acceptance 8/8 jobs SUCCESS.

## F01 — Latest-head consolidation: INTEGRATION_PASS

Latest qualified heads discovered via `git ls-remote` and merged on the
isolated branch (never main):

| Agent | Commit | Content |
|---|---|---|
| 11 | `ca677472` | L5 operational qualification — matrix v3.1 (156 rows), OPS-21..33, CA math audit 20/20, decision JSON v3.1 |
| 3 | `06fc76f2` | L5 historical portfolio validation — correction-ledger restrictions, replay verification, ablation/risk matrix |
| 2 | `5d26e1d6` | final-authentication F01–F09 — remaining Agent-4 OCR consumption, delivery reconciliation (63 files) |
| 8 | `32b455bc` | L4 release-status API + PWA panel (PR #565) — merged with conflicts resolved into unified service (F03) |

Already-integrated heads confirmed ancestors: agent9 `8f77d6fe`,
agent11 `6d89697d`. Producer-side latest heads inspected in
Nepse-master-data: agent1 `f03b49e0`, agent8 `c3e68300` (consumed in
F02), agent7 `d9eb6c06`, agent10 `0778d113`, agent11 `7942d099`,
agent5 `d80bf55b`, agent6 `1007911b`, agent4 `e1c55a9a` — consumer
contract unchanged; no unverified research values admitted.

Merge commits: `a2f6dcd4`, `e6259bd9`, `f983feee`, `83310d0f`.

## F02 — Canonical data path: INTEGRATION_PASS

Consumed the **regenerated full historical research bundle**
`staging_bundle_rel-2026-12-02n_2026-12-03w` (producer agent8
`c3e68300`) on consumer head `83310d0f`:

- dry-run OK (24 files / 633,339 declared rows)
- certified import: **21 typed tables / 633,338 rows**,
  `previous=None`
- `--verify-db` VERIFY-OK; idempotent resubmit
- sequence on second DB: s→w switch (`obsolete_views_dropped=1`),
  w→s rollback, s→w rollback — state and views verified each step
- **turnover payload verified as typed data**:
  `canonical_record_turnover_2026_12_03w` = **83,534 rows**,
  certification ledger = 211,311 rows, `eligible_records=0`
- **session_date contract**: compatible — producer requires
  `session_date == trade_date`; consumer preserves both columns
  (`DESCRIBE ohlcv_2026` → `trade_date`, `session_date`)
- **549,804 vs 549,805 reconciled — NOT a defect**:
  `files[].rows` sums include the certification summary JSON
  (`rows=1`); the consumer imports CSV files only (3 JSON payloads
  are hash-verified, never row-tables). w: 633,339 declared →
  633,338 typed (549,804 + 83,534 sidecar = 633,338 ✓)

Evidence: `deploy/staging/evidence/f02_canonical_bundle_w_2026-12-04.json`
(digest `d893e3d3…3872`, manifest `db7229d0…0cf2`).

## F03 — Single release-status implementation: VERIFIED_COMPLETE

PR #565 (agent8 `32b455bc`) and PR #566 (agent9 `66e70d70`) both shipped
a release-status endpoint+panel. Consolidated into **one authoritative
service**:

- `backend/app/release_status.py` rewritten as unified
  `nepse-release-status/1`: generation state + per-generation manifest
  digests (agent8), certification ledger eligible/blocked (both),
  latest certified session (ledger `trade_date` → ohlcv fallback),
  turnover sidecar + corroboration EXACT_AGREE (agent8), held/
  duplicate restriction counts (agent9), pending human decisions merged
  from held queue + owner decision package, CA/suspension restrictions,
  certification layers + blockers from `NEPSE_RELEASE_EVIDENCE_DIR`,
  app ingest session, `admitted_records=0` with reason,
  `authorized_records=UNKNOWN`, production DISABLED.
- Env aliases: `NEPSE_STAGING_DB` ≡ `NEPSE_RELEASE_STATUS_DB`;
  `NEPSE_RELEASE_EVIDENCE_DIR` optional.
- Routes: `/v1/release-status` canonical;
  `/v1/research/release-status` kept as identical-payload alias
  (single service, no divergent implementations).
- `frontend/release-status.js` rewritten: renders flat + nested fields,
  UNKNOWN/UNAVAILABLE never shown as success.
- Agent8's hardcoded `missing_data_warnings` statistic removed —
  warnings now only from actual artifacts.
- Tests: merged suite **8/8 pass** covering both fixture shapes
  (view-discovery and manifest-driven), evidence-dir absent →
  UNAVAILABLE not fabricated, alias identity, both routes.

## F04 — Dashboard functionality: INTEGRATION_PASS

Retested all 33 probes post-merge
(`dashboard_dataflow_verify.py`): **9 DATA_BEARING / 24 honestly
RESTRICTED / 0 ERROR** — unchanged verdicts on the merged tree.
Restricted endpoints remain restricted (missing dependencies
documented per-probe); no fabricated data introduced. No intraday-chart
endpoint exists — still documented as absent rather than implemented
against an unsupported contract.

## F05 — Owner staging access: READY_FOR_INDEPENDENT_REVIEW

`docs/OWNER_STAGING_ACCESS_2026-12-04.md`: secured read-only staging on
existing zero-cost infra — compose.staging + Caddy basic-auth +
`NEPSE_DEPLOYMENT_MODE=private`; owner subject deliberately excluded
from `NEPSE_ADMIN_SUBJECTS` (read-only); LAN/tailnet or free-tier host
options; credentials never committed; physical-device checklist
referenced; **no public deployment performed or authorized**.

## F06 — Performance and resilience: INTEGRATION_PASS

- Fresh reproducible local benchmark on merged head `83310d0f`:
  11 endpoints × 10/50/100 users × 60 reqs = **1,980 requests, 0
  unexpected errors**, raw CSV + summary in
  `deploy/staging/evidence/load_f06/` (bound to git_head).
  Worst local p99: `symbol_data@50` 514 ms (bare-metal, consistent
  with prior local-vs-CI caveat — CI container numbers govern).
- Agent 11 OPS coordination: their L5 branch `ca677472` merged —
  OPS-21..33 added, OPS rows updated with independent injection
  evidence (denominator 143→156).
- Historical p99 101 ms vs 121 ms discrepancy: **remains UNRESOLVED** —
  no committed artifact contains 121 ms; CI logs admin-gated (403).
  Recorded, not silently selected.

## F07 — Final acceptance & freeze

Continuous E2E executed with latest producer+consumer heads:

- **Real research leg**: w-bundle import/verify/switch/rollback above
  (F02) + prior P341 s-bundle leg (20 tables, NBL readback) —
  `admitted_records=0` throughout.
- **Synthetic certified leg**: release rehearsal 31/31 + positive-path
  qualification 68/68 (unchanged, still valid on merged tree —
  release-status consolidation does not touch scanner/backtest paths).
- Exact SHAs, hashes, evidence paths in this doc +
  `AGENT9_L3_ACCEPTANCE_HANDOFF_2026-12-03.md` + register.

**Freeze:** after this commit, only confirmed defect repairs and
authorized data updates continue. No merge, no deployment, no
production admissions, no paid services, production AI recommendations
DISABLED.

## Standing financial declaration

Additional development expenditure: **$0**.
Additional monthly operating expenditure: **$0**.
Paid services activated: **NONE**.
Financial blockers: NONE.
Production AI recommendations: **DISABLED**.
