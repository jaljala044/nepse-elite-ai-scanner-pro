# NEPSE V3.1 — Independent Release Acceptance
Date: 2026-12-03. Owner: Agent 11 (independent QA).
Register checkpoint: `4cafe047`+ on `b06-b10-backtest-qa-pr` (PR #549).
Companion files: `evidence/nepse_v31_acceptance_matrix.csv`,
`evidence/nepse_v31_release_decision.json`.

This document consolidates ALL independent acceptance executed across the
program. No self-awarded VERIFIED_COMPLETE; every status cites evidence.

## 1. Executed independent verification (this program)

| Area | Result | Evidence |
|---|---|---|
| P322 ingestion path security | D-P322-01 FIX_VERIFIED; 8/8 artifact hashes; 178,438 txns dispositioned ACCEPTED | `agent11/p322-qa` @2621bab1, `evidence/agent11_p322_disposition_audit_2026-12-03.json` |
| Agent 8 canonical security A32–A95 | 99 tests green @59c0902b; plaintext rejection, signature/revocation/expiry/scope verified; 146/146 REVIEW_READY evidence hashes independently re-verified (411 files re-hashed); **D-A8-01 CSRF → FIX_VERIFIED** (live forged-POST retest: 3×403) | `agent11/a8-qa`; register 2026-12-03g |
| Turnover sidecar (83,534 rows) | INDEPENDENTLY VERIFIED: ok=true, values_checked=83,534, bad_values=0, bad_source_hash=0, bijection exact, 0 fabricated for 127,777 missing | `verify_turnover_sidecar.py --stamp v --gen rel-2026-12-02n` rerun by QA |
| Agent 7 chronology/candles | t21: 207/207 pairs re-derived OK, 0 mismatch; t22: 2,405,047 IDs recovered (16,268 conflict exclusions) | `md-a7-qa-wt` audit log; register 2026-12-03h |
| Backtesting engine v5+repair | 141 tests green; ISA-BT spec v1.0: 22 PASS / 2 PARTIAL / 1 FAILED / 1 NOT_IMPLEMENTED; **D-A3-02 retest: PARTIALLY_FIXED — settlement still mark-bounded, defect OPEN** | `docs/AGENT11_BT_ENUMERATION_2026-12-03.md`, `docs/AGENT11_ISA_BT_SPEC_2026-12-03.md`, `test_agent11_isa_bt.py` (10 pass + 1 expectedFailure) |
| Scoring model (8 components) | 34/34 independent tests: exact weights 25/25/15/10/10/5/5/5=100, weighted math, bounds, coverage gates, rating bands, BUY gate never bypassed, probability suppressed | `test_agent11_scoring_model.py` |
| Relative strength | 12/12 independent tests: period windows/weights, excess-return math, mid-rank percentile, fail-closed coverage/provenance | `test_agent11_relative_strength.py` |
| Agent 9 application | 41/41 orchestrator tests; backend smoke 43 routes fail-closed; release rehearsal evidence 24/24 steps ok=true (producer head 7291ce41 — predates A88–A94, noted); browser CI 43/43 (emulation); load-test CI artifacts inspected | PR #557 @b55f08e2 docs + evidence JSON |
| Agents 1/2/4/5/6/10 | Suites green at pinned heads (A1 80, A2 58+25+Q28-12, A4 68, A5 74, A6 92, A10 33); independent spot math verified (A4 Decimal CA factors, A5 dedup classification, A6 breadth denominators) | register updates 2026-12-03c–h |

## 2. Open defects

| ID | Severity | Status | Owner |
|---|---|---|---|
| D-A3-02 residual | MEDIUM | OPEN — `final_settled_cash` still bounded by last mark date; settlement must iterate verified session calendar. expectedFailure test committed | Agent 3 |
| ISA-BT025 regime sensitivity | — | NOT_IMPLEMENTED — no regime contract exists | Agent 3 + Agent 6 |
| ISA-BT018 recovery metric | — | PARTIAL — drawdown verified, no recovery factor | Agent 3 |
| ISA-BT006 engine CA-adjustment guard | — | PARTIAL — producer-side verified; engine has no unadjusted-bar detection | Agent 3/4 |

## 3. Category completion (accepted / defined inventory)

Honest denominators — untested/blocked items are NOT counted complete.

| # | Category | Accepted | Inventory | % | Basis |
|---|---|---|---|---|---|
| 1 | Historical market data | ingestion+chronology+candles verified on real payloads | canonical certified manifests | ~60% | research staging verified; 0 certified canonical |
| 2 | Security identity | A8 chain + sidecar + signing workflow | owner approvals | ~85% | synthetic pass; 0 real approvals (by design) |
| 3 | Corporate actions | factor math + quarantine | C48–C65 full enum | ~50% | spot-verified |
| 4 | Financial fundamentals | valuation/scoring suites | V54–V78 enum | ~40% | spot-verified |
| 5 | Transaction chronology | t21 207/207 + t22 ledger | R52–R84 enum | ~60% | core verified |
| 6 | Broker intelligence | dedup/participation math | B01–B21 enum | ~50% | spot-verified |
| 7 | Market intelligence | breadth/regime math | M37–M98 enum | ~45% | spot-verified |
| 8 | Sector rotation | — | full | 0% | NOT_STARTED |
| 9 | Quantitative scanner | scoring+RS model exact | component producers/end-to-end | ~55% | engine verified; producers partial |
| 10 | Backtesting | ISA-BT 22/27 + BT35 mapped | BT24-26/29/32/34/40/42-44/46-47/53-62 unmapped | ~45% | spec-gap documented |
| 11 | Portfolio accounting | ledger math exact | D-A3-02 settlement window | ~80% | one open defect |
| 12 | Canonical release security | A8+A9 rehearsal 24/24 | real owner-signed release | ~80% | synthetic pass; owner approval pending |
| 13 | Daily data continuity | orchestrator 41 tests | live multi-day soak | ~50% | suite pass; no soak |
| 14 | API and database | smoke + rehearsal import/readback | full contract suite | ~60% | fail-closed verified |
| 15 | PWA and mobile | CI browser 43/43 emulation | physical devices | ~40% | emulation only; physical PENDING owner |
| 16 | Production operations | load-test CI evidence | independent reproduction + runbooks | ~35% | artifacts inspected, not reproduced |

## 4. Release decisions (see JSON for machine-readable detail)

- **A. Research-only application: CONDITIONAL** — fail-closed verified; pending full D21–D77 enum + sector-rotation coverage.
- **B. Read-only market dashboard: CONDITIONAL** — browser emulation 43/43; physical-device acceptance PENDING owner.
- **C. Paper-trading simulation: CONDITIONAL** — engine math verified; D-A3-02 settlement defect must be repaired first.
- **D. Authenticated canonical data release: HOLD** — 0 owner approvals; admission correctly fail-closed; requires genuine owner signing ceremony.
- **E. Production AI recommendations: FAILED/HOLD** — remains DISABLED; mandatory gates (canonical admission, physical acceptance, defect closure) not all pass.

A release recommendation is not authorization to deploy. Production BUY
remains disabled. $0 expenditure maintained; no paid services activated.


## Level-3 update (2026-12-03, branch agent11/final-release-qualification)

- **Matrix expanded**: `evidence/nepse_v31_acceptance_matrix.csv` now 144
  requirement-level rows across all 16 domains; no placeholders; statuses:
  69 SYNTHETIC_TEST_PASS, 12 VERIFIED_COMPLETE, 10 INTEGRATION_PASS,
  11 PARTIAL, 3 FAILED, 1 NOT_IMPLEMENTED, 3 BLOCKED_EXTERNAL, 35 NOT_STARTED.
- **ISA-BT count corrected**: 23 PASS + 2 PARTIAL + 1 FAILED + 1
  NOT_IMPLEMENTED = 27 (was misreported as 22 PASS).
- **D-A3-02 persists at latest head `5a419d8e`**: settlement still
  mark-bounded (final_settled_cash=50,000 vs true 105,000 on mark-free
  verified settle session). Agent 3's new `test_settlement_after_last_valuation`
  asserts the defective behavior — defect is now codified in their suite.
  Actual accounting repair still required.
- **New heads verified**: Agent 7 `adbea843` (R85–R89 identity evidence
  inspected — honest restrictions preserved; independent bijection rerun
  pending); Agent 10 `23eaa1d3` (44 tests green incl. ledger_v5 provenance).
- **p99 reconciliation**: committed Agent 9 doc shows worst p99=101ms
  (scan_post, 100 users, run 47080756039 @c304e196). The claimed 121ms
  exists in NO committed artifact; CI logs need admin rights. Recorded
  UNRESOLVED in release_decision.json — no silent selection.
- **TASK04 resilience**: 20 ops cases now rows OPS-01..20 in matrix;
  6 INTEGRATION_PASS via Agent 9 rehearsal evidence (tamper, bad sig,
  revocation, digest, cross-gen, rollback), 1 VERIFIED_COMPLETE
  (production restriction), 13 NOT_STARTED/PARTIAL pending dedicated
  failure-injection runs.
