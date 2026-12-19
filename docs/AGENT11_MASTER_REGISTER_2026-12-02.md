# Agent 11 Master Independent Acceptance Register — 2026-12-02

| Agent | Area | Impl SHA | QA SHA | Defect/Case | Expected | Actual | Status | Blocker |
|---|---|---|---|---|---|---|---|---|
| 3 | Backtesting engine v3 | 74cc692c | 4543aa74+ | D-A3-01 pos merge | qty aggregates | qty=20 exact | FIX_VERIFIED | — |
| 3 | Ledger accounting | 74cc692c | same | case A/B | 98k/100k, 56.5k/106k | exact match | SYNTHETIC_TEST_PASS | certified data |
| 3 | Settlement calendar | 74cc692c | same | case C | session-index gaps | verified | SYNTHETIC_TEST_PASS | — |
| 3 | Execution realism | 74cc692c | same | D/E/F/G | partial fills, delays, net math, evidence gate | all pass | SYNTHETIC_TEST_PASS | — |
| 2 | Scoring weights | 8e1b5fd0 | same | 8-comp sum | 100% | 100 exact | SYNTHETIC_TEST_PASS | — |
| 2 | Missing SMC | 8e1b5fd0 | same | coverage | 95% → BUY blocked | confirmed | SYNTHETIC_TEST_PASS | — |
| 2 | Valuation math | 8e1b5fd0 | same | P/E,EBITDA-free ratios | exact refs | all 7 exact | SYNTHETIC_TEST_PASS | — |
| 2 | PIT fundamentals | 8e1b5fd0 | same | future pub | rejected_timing | confirmed | SYNTHETIC_TEST_PASS | — |
| 1 | Acquisition H49-62 | cf1ad4d4? | — | — | — | not run | NOT_STARTED | branch fetch pending |
| 4 | Corp actions C36-47 | 361e23a0? | — | — | — | not run | NOT_STARTED | — |
| 5 | Broker intel | latest? | — | — | — | not run | NOT_STARTED | latest head unknown |
| 6 | Market health M59-69 | 79cdc59e? | — | — | — | not run | NOT_STARTED | — |
| 7 | Chronology R43-51 | 2aad4286? | — | — | — | not run | NOT_STARTED | — |
| 8 | Admission A48-58 | 085ac026? | — | — | — | not run | NOT_STARTED | — |
| 9 | App/release D21-46 | bda0c10d | — | — | — | not run | PARTIAL | Agent9 owns browser |
| 10 | Anomaly register | 3581034 | — | N01-10 | — | not run | NOT_STARTED | — |

External blockers: certified canonical OHLCV manifests (all agents), primary NEPSE evidence, human release authorization for production.

## Update 2026-12-03 (continuation)

| Agent | Area | Impl SHA | QA SHA | Defect/Case | Expected | Actual | Status | Blocker |
|---|---|---|---|---|---|---|---|---|
| 1 | P322 ingestion path security | a9b92220→21bcfb3d | 2621bab1 (agent11/p322-qa) | D-P322-01 traversal/symlink/abs escape | reject/contain | wrote outside raw/ → FIXED | FIX_VERIFIED | — |
| 1 | P322 adversarial A–J | 21bcfb3d | same | C–J cases | dispositions, dry-run purity, calendar | 19/19 pass | SYNTHETIC_TEST_PASS | — |
| 1 | Real payload evidence | 21bcfb3d | same | sha256+bytes, txn recount, manifest | match evidence | 8/8 artifacts MATCH; 178,438 EXACT; verify_stored 0 problems | INTEGRATION_PASS | — |
| 1 | Per-contract dispositions | 21bcfb3d | same | all txns dispositioned | reconcile | 178,438 all ACCEPTED, 0 conflicts/malformed | INTEGRATION_PASS | — |
| 1 | P327 app integration | 21bcfb3d | — | orchestrator runs | Agent1-executed evidence | documented; independent consumer retest pending | PARTIAL | consumer retest |
| 3 | Engine v5 accounting | b9c93a73 | 27013884 | settled_cash 104,790, analytics refs | exact | all pass (40/40) | SYNTHETIC_TEST_PASS | certified data |
| 3 | settled_cash label | b9c93a73 | same | final settled vs last-obs | unambiguous | stale beyond last mark date | FAILED→reported D-A3-02 MEDIUM | Agent3 fix |
| 3 | BT01–BT62 enum | b9c93a73 | docs/AGENT11_BT_ENUMERATION_2026-12-03.md | per-ID map | 35/62 IDs code-referenced → all SYNTHETIC_TEST_PASS (104 tests green); 27 IDs UNMAPPED (no spec in repo) | PARTIAL — 35 verified, 27 spec-blocked | — |
| 2 | V54–V68 | latest? | — | — | — | not run | NOT_STARTED | head fetch pending |
| 4 | C48–C65 | latest? | — | — | — | not run | NOT_STARTED | — |
| 5 | Broker B-series | latest? | — | — | — | not run | NOT_STARTED | latest head unknown |
| 6 | M70–M88 | latest? | — | — | — | not run | NOT_STARTED | — |
| 7 | R52–R68 | latest? | — | — | — | not run | NOT_STARTED | — |
| 8 | A32–A69 | latest? | — | — | — | not run | NOT_STARTED | — |
| 9 | D47–D67 | 6c85524f (per p327) | — | — | — | not run | PARTIAL | Agent9 owns browser |
| 10 | N01–N18 | latest? | — | — | — | not run | NOT_STARTED | — |

### Release blockers (measurable)
1. Certified canonical OHLCV manifests — BLOCKS all real backtesting (all agents agree).
2. D-A3-02 settled_cash ambiguity — open with Agent 3 (MEDIUM, reporting only).
3. TASK03 cross-agent V/C/M/R/A/D/N adversarial runs — NOT_STARTED (heads need fetching).
4. TASK04 end-to-end consumer acceptance — PARTIAL (Agent 9 scope + independent retest pending).
5. Human release authorization — production BUY remains disabled.

## Update 2026-12-03b — Agent 8 canonical security acceptance

| Agent | Area | Impl SHA | QA SHA | Result | Status |
|---|---|---|---|---|---|
| 8 | A32–A76 canonical security | fd58c7da (local head, unpushed) | cb931a98 (agent11/a8-qa) | 83 own tests PASS; plaintext approval independently rejected (5 attestation errors); 29/29 REVIEW_READY evidence hashes resolve+reproduce; 10 packages DEFER-default admitted=0; 148+1 request accounting exact | SYNTHETIC_TEST_PASS + INTEGRATION_PASS |

Note: Agent 8 head `fd58c7da` is local-only on `agent8/admission-readiness` (not yet pushed); dirty worktree in md-agent8-release left untouched — QA ran in isolated `md-a8-qa-wt`.

TASK02 cross-agent (A1 H80-84, A2 V54-68, A4 C48-65, A5 broker, A6 M70-98, A7 R52-76, A10 N01-26): NOT_STARTED — heads identified (agent1/p328-p332@28c020db, agent10@2ca56c90, agent6 integration@d73d5807 moved) but adversarial runs not executed this session.
TASK03 BT01-62 + consolidation PRs #548/#554: PARTIAL (v5 core verified; D-A3-02 open).
TASK04 end-to-end app: NOT_STARTED.

## Update 2026-12-03c — Agent 4 CA spot acceptance + head movements

| Agent | Area | Impl SHA | Result | Status |
|---|---|---|---|---|
| 4 | CA adjustment engine C26–C57 | 52e02cb6 (md-p163) | 61/61 own tests PASS; independent Decimal recompute: BONUS 3%→0.9708737864, RIGHTS DORDI→0.5834724541, BNHC→0.5950209046 all exact vs formulas | SYNTHETIC_TEST_PASS (spot; C48–C65 full enum PARTIAL) |
| 4 | full CA suite | 52e02cb6 | this session | 68/68 p_agent4 tests PASS; C48 conflicting-approval quarantine present in engine; signer auth/source-byte/Decimal recompute covered by suite | SYNTHETIC_TEST_PASS (spot; C48–C65 enum PARTIAL) |
| 8 | A32–A76 retest @ce766ce1 | ce766ce1 | 0a56cbeb (agent11/a8-qa) | 83 tests PASS; plaintext still rejected; **146/146 REVIEW_READY verified (411 files re-hashed, 0 fail)**; byte recovery T02-T05 confirmed real | SYNTHETIC_TEST_PASS + INTEGRATION_PASS |
| 1 | newest | d5328ac9 `agent1/p333-p337-final-data-reconciliation` | H80–H84 not run | NOT_STARTED |
| 3 | consolidation @fdb6e293 | fdb6e293 | this session | single engine confirmed (only backtesting_engine.py defines ledger/simulate/run; engine byte-identical to b9c93a73); 141 tests green (40 A11 + 64 A3 + 37 B06-B10); D-A3-02 still open (engine untouched) | SYNTHETIC_TEST_PASS; BT01-62 PARTIAL |
| 6 | market intel @293f8ac1 | 293f8ac1 (/private/tmp/agent6-wt) | this session | 92/92 agent6 tests PASS; independent breadth spot-check: certified-session windows, eligible denominators, NaN preserved, pct_above20/coverage math exact on synthetic fixture | SYNTHETIC_TEST_PASS (spot; M70–M98 full enum PARTIAL) |
| 10 | head moved | c6abf3f7 | N01–N26 not run | NOT_STARTED |
| 7 | contract-ID claim | agent7-wt b177fafb local; "2,313,342 IDs/207 partitions" claim NOT found in this worktree — likely newer unpushed delivery | NOT_STARTED |
| 5 | broker intel | /private/tmp/nepse-p256 fe652de9 | not run | NOT_STARTED |
| 9 | heads moved | 8f77d6fe + 44946762 (pwa-release) | TASK04 not run | NOT_STARTED |

Note: engine `compute_factor` uses float+round(10); authenticated wrapper recomputes via strict Decimal — consistent results on all 3 curated events.

## Update 2026-12-03d — TASK04 smoke + session totals

- Backend smoke (scanner-qa-wt, PR #549 head): FastAPI app imports, 43 routes; `/health` → `mode: research_only`; `/v1/market-health` → `insufficient_evidence` + `preserve_capital` (fail-closed, no fabricated data). POST research endpoints exist (405 on GET as expected). Full pipeline/browser/load-test acceptance: NOT_STARTED — requires Agent 9 integrated staging head (8f77d6fe/44946762).
- Agent 6 @293f8ac1: 92/92 tests + independent breadth math verified.
- Agent 4 @52e02cb6: 68/68 tests + independent Decimal factor recompute.

Session totals: Agent 8 VERIFIED (146/146), Agent 4/6 spot-verified, Agent 3 consolidation single-engine verified, D-P322-01 FIX_VERIFIED, D-A3-02 open. BT01-62 enum PARTIAL; V/C/M/R/A/D/N full series PARTIAL; TASK04 PARTIAL(smoke); TASK05 register current.

## Update 2026-12-03e — continuation execution

| Agent | Area | Impl SHA | Result | Status |
|---|---|---|---|---|
| 8 | A77–A94 owner-signing + review UI | 7291ce41 | 94/94 tests PASS; localhost bind enforced; HTML escaping OK; argv-safe subprocess; **HIGH defect D-A8-01: POST /decide has no Origin/CSRF check — live-verified forged signed APPROVE via cross-origin-style POST (synthetic key, artifact removed)** | SYNTHETIC_TEST_PASS; D-A8-01 OPEN-HIGH |
| 9 | orchestrator D68–D76 | 44946762 (pwa-release) | 41/41 staging tests PASS; fail-closed flock+mkdir lock, rollback on verify failure, idempotent skip gated on DB integrity, skip-before-in_progress; bash syntax OK | SYNTHETIC_TEST_PASS (suite); browser/viewport/load NOT_STARTED |
| 7 | contract-ID + candle audit | c13a6044 (PR #63) | t22 ledger: 2,405,047 recovered / 16,268 CONFLICT exclusions across 32 dates; t21 audit: 207 pairs claimed 0 mismatch — independent re-derivation RUNNING (~30/207 OK so far); 59 t12-t14 tests PASS | IN_PROGRESS |
| 1 | H-series @edca9e11 | edca9e11 (p338-p342) | 80 tests PASS (ingest 15 + p314-318 suites); evidence p330-p341 present | SYNTHETIC_TEST_PASS (suite); H85-H100 enum PARTIAL |
| 10 | N-series @3f5ea72f | 3f5ea72f (final-authenticated-correction-integration) | 33/33 tests PASS (authenticated gate, correction gates, session filter) | SYNTHETIC_TEST_PASS (spot; N01-N26 enum PARTIAL) |
| 5 | broker intelligence @fe652de9 | fe652de9 | 74/74 tests PASS; independent dup_group_class: IDENTICAL→KEEP_FIRST_EXCLUDE_REST, CONFLICT(seller diff)→QUARANTINED with field-diff evidence | SYNTHETIC_TEST_PASS (spot) |

| 2 | scanner/valuation @b3a6c05a | b3a6c05a (agent2/final-authentication) | 58 valuation + 25 scoring tests PASS; my Q28 suite 12/12 PASS on new head (no regression) | SYNTHETIC_TEST_PASS (spot; V54-V68 enum PARTIAL) |

D-A8-01 detail: `tools/human_review_server.py::do_POST` accepts unauthenticated cross-origin form POSTs and invokes owner signing; reproduced live with synthetic key (signed APPROVE written, then removed). Evidence: `agent11/a8-qa` evidence/agent11_a8_a77_a94_acceptance_2026-12-03.json @6033b1d4.

## Update 2026-12-03f — D-A3-02 retest @25880264 (PR #556 head 0ce793b4)

Agent 3 delivered repair `25880264`: portfolio_ledger now reports `final_settled_cash`, `available_trading_cash`, `unsettled_proceeds`, `last_valuation` snapshot, `final_equity` separately. 64/64 engine tests + 38/38 Agent-11 v3 suite PASS.

**Retest verdict: PARTIALLY_FIXED — defect remains OPEN (MEDIUM).**
Independent repro: BUY 100@500 sess[0], SELL 100@550 sess[5], settlement_sessions=2, verified session_dates through sess[14], marks ONLY through sess[5].
- marks-all-sessions control: settled=105,000, unsettled=[] — correct.
- marks-early: `final_settled_cash`=50,000, s1 proceeds still listed unsettled although verified settle_date sess[7] has passed with no mark and no trade.
Root cause persists: `all_dates` = order dates ∪ mark dates only (engine L475); `_settle_through` is invoked per all_dates (L644-648), never iterating verified `session_dates`. The new labels honestly distinguish last-valuation vs final, but `final_settled_cash`/`available_trading_cash` still reflect settlement only through the last mark date — NOT "after ALL verified settlements through the last session" as documented. Mandatory case "last settlement session has no trade and no mark price" FAILS.
Required repair: drive settlement through the verified session calendar (union of all_dates and session_dates, bounded by verified sessions), keeping mark-bounded equity observation. Owner: Agent 3. Latest head 0ce793b4 adds only `backtest_dashboard_export.py` — engine unchanged.

## Update 2026-12-03g — D-A8-01 retest @59c0902b (PR #68 head, agent8/final-owner-security-acceptance)

Agent 8 delivered `73ebc370` (A88–A92 server hardening) + `59c0902b` (A88–A94 evidence + turnover sidecar verifier).

**D-A8-01 → FIX_VERIFIED.** Live retest against running server (synthetic keyring /private/tmp/a8keys):
- POST /decide no tokens → 403 "missing session"
- POST /decide Origin: https://evil.example → 403 "bad Host/Origin"
- POST /decide valid Origin, no session/csrf → 403 "missing session"
- No approval artifacts created by forged requests.
Controls now present (code-verified): per-process random session token, session-bound CSRF token required on every POST, strict Host/Origin localhost validation, SameSite=Strict cookie, 64KB body cap, sign lock, replay/overwrite protection, verified-decision display.

Suite at 59c0902b: test_operator_sign_a77 11 OK, test_admission_security_a70 20 OK (1 skip), test_human_review_server 5 OK (incl. 5 adversarial CSRF/session tests), test_canonical_release 52 OK, test_release_gate 11 OK — 99 tests green.
Agent 8 also added `tools/verify_turnover_sidecar.py` claiming all 83,534 sidecar values re-derived Decimal-exact — independent rerun IN_PROGRESS.

## Update 2026-12-03h — candle audit COMPLETE + scoring/RS verification

**Agent 7 t21 candle audit: COMPLETE — 207/207 date-source pairs independently re-derived, ALL OK, 0 mismatched candles.** Agent 7's "207 candle partitions, 0 mismatch" claim VERIFIED. Ledger t22: 2,405,047 contract IDs recovered (2,388,779 DIRECT + 16,268 CONFLICT exclusions) across 32 dates. Note: claimed "2,313,342 IDs" figure not reproduced — actual verified total is 2,405,047.

**V3.1 scoring model independently verified** (`evidence/agent11_qa/test_agent11_scoring_model.py`, 34 tests PASS on PR #549 head):
- Weights exact: wyckoff 25 / trend 25 / RS 15 / broker 10 / volume 10 / liquidity 5 / sector 5 / smc 5 = 100
- Exact weighted math verified incl. partial-coverage normalization (missing never zero-imputed)
- Bounds: [-0.1,100.1,NaN,inf,bool,non-numeric] all rejected; boundaries 0/100 accepted
- Coverage gates: <80% insufficient→Unrated, <100% provisional→no BUY
- Rating bands exact at all 7 floors + boundary decimals
- BUY gate: perfect 100 score still blocked by missing component, LOW/MEDIUM/UNKNOWN stage1, liquidity_ok=False, market_tradeable=False, structure_confirmed=False, RR<2/None, any hard_block (distribution/false-breakout/CA/pending-announcement → NO_TRADE)
- probability always None + "not a calibrated probability" — unsupported probability suppression verified
- Ranking stability: identical inputs → identical output; monotonicity delta exact (broker +80 → +8.0)
- Pipeline fail-closed verified at code level: feature_pipeline calls score_feature_bundle with stage1 UNKNOWN/structure False/liquidity False/market False/rr None + 3 hard_blocks → research_only, ranking_eligible=False, NOT_RATED; no Top20/10/5 candidate-inventing path exists

**Relative-strength math independently verified** (`test_agent11_relative_strength.py`, 12 tests PASS):
- PERIODS 1w=5/1m=21/3m=63/6m=126 sessions; weights .20/.30/.30/.20 sum 1.0
- Excess return = stock_return − benchmark_return per period; weighted aggregation exact (fixture: flat benchmark → excess = stock returns)
- Mid-rank percentile verified: values {100,0,0} → scores {100.0, 50.0, 50.0}, ranks {1,2,2}
- Fail-closed: <127 benchmark sessions → insufficient; <2 eligible → no scores; missing exact session → symbol excluded; bad sha256/price-basis/CA-status → excluded; duplicate session → ValueError; coverage <80% → insufficient
- "not a probability" interpretation label enforced

**ISA-BT spec v1.0** committed @cc4a4824: 27 requirements, 22 PASS / 2 PARTIAL / 1 FAILED(D-A3-02 residual) / 1 NOT_IMPLEMENTED(regime) + 11 independent tests (10 pass, 1 expectedFailure documenting settlement defect).

## Update 2026-12-03i — FINAL ACCEPTANCE PACKAGE DELIVERED

Deliverables committed @6bc7a7dd (PR #549):
- `docs/NEPSE_V31_INDEPENDENT_RELEASE_ACCEPTANCE.md`
- `evidence/nepse_v31_acceptance_matrix.csv` (14 requirement rows)
- `evidence/nepse_v31_release_decision.json`

Decisions: A research-only CONDITIONAL; B dashboard CONDITIONAL (physical devices pending owner); C paper-trading CONDITIONAL (D-A3-02 must be repaired); D canonical release HOLD (0 owner approvals, by design); E production AI FAILED/DISABLED.

Category completion: highest = security identity ~85%, portfolio accounting ~80%, canonical release security ~80%; lowest = sector rotation 0%, production ops ~35%, PWA physical ~40%.

Outstanding dependencies: D-A3-02 repair (Agent 3); ISA-BT025 regime contract; BT/series UNMAPPED IDs need external spec; physical-device acceptance needs owner hardware; canonical release needs owner signing ceremony; Agent 9 rehearsal should re-run vs producer 59c0902b.

## Update 2026-12-03j — LEVEL 3 release qualification

Branch `agent11/final-release-qualification` @bbae9c43+.
- ISA-BT corrected: 23 PASS/2 PARTIAL/1 FAILED/1 NOT_IMPLEMENTED = 27.
- Matrix: 144 requirement rows, 16 domains, no placeholders.
- D-A3-02 retest @5a419d8e: STILL OPEN — settlement mark-bounded; Agent 3 test_settlement_after_last_valuation codifies defect (asserts unsettled at verified settle session). Repair = iterate verified session_dates in settlement driver.
- Agent 7 @adbea843: R85-R89 evidence inspected (honest restrictions; bijection claim pending independent rerun).
- Agent 10 @23eaa1d3: 44 tests green.
- p99: committed doc=101ms scan_post@100u run47080756039; claimed 121ms not in any committed artifact — UNRESOLVED, no silent selection.
- TASK04: OPS-01..20 in matrix; 6 INTEGRATION_PASS via rehearsal, 13 pending.
- TASK06: release_decision.json v2.0 per-mode detail; decisions A/B CONDITIONAL, C HOLD(D-A3-02), D HOLD(owner ceremony), E FAILED/disabled.

## Update 2026-12-03k — LEVEL 5 heads

Agent 3 `23c1b9bf` (PR #561 successor, agent3/quantitative-strategy-validation): D-A3-02 closure suite 7 tests + corporate_action_ledger.py (CA simulation: bonus/split/dividend/rights/merger/suspension, Decimal accounting, cash-in-lieu, fail-closed marks) + robustness 6 scenarios + risk-gated integration. Agent-11 suites re-run: isa_bt 11 + v3 38 + da3 7 + robustness 6 + riskgate 7 + CA 27 = green. ISA-BT006 upgraded to SYNTHETIC_TEST_PASS pending deeper independent audit of CA ledger math.

## Update 2026-12-03l — AGENT 9 L3 FINAL APPLICATION QUALIFICATION

Branch `agent9/l3-final-application-qualification`; draft PR #566 (base PR #563 @c73ef4bc).
- T06 merges: agent3 75c4a4b5, agent2 84d49ec4, agent11 f86dada1; producer agent8 ed9ef0c5.
- T07 REAL P341 import: bundle rel-2026-12-02n_2026-12-02s, 20 tables/549,805 rows, VERIFY-OK, idempotent, gen switch+rollback, NBL readback 2,490 rows; eligible=0 admitted=0. Original handoff rejection reproduced (fail-closed live_chain).
- T08 certification isolation: 12/12 adversarial tests @59ecdbac.
- T09 contract compat: verified_turnover.py (nepse-turnover-reader/1) adopted; RELEASE_CONTRACT_COMPAT doc; /2-only schema rule.
- T10 release-status panel + /v1/release-status (66e70d70); T11 dataflow 9 DATA_BEARING/24 RESTRICTED/0 err.
- T12 positive-path qualification 68/68 @54aef0cd (8 components, 4 horizons, costs, settlement, independent expected values).
- T13 ops resilience 9/9 executed @a22d5aa3; T14 load evidence raw CSV + CI artifact upload + p99 doc @0e720467 (101-vs-121ms remains UNRESOLVED, no silent selection).
- T15 inventory/security audit @46c70c70: 185MB evidence retained (manifest-bound), no credentials, Mode E hard-disabled, dataflow evidence slimmed 1.5MB->24KB.
- T16 E2E bound: docs/L3_FINAL_E2E_2026-12-03.md — Leg A real zero-admission + Leg B synthetic certified.
- T17 handoff: docs/AGENT9_L3_ACCEPTANCE_HANDOFF_2026-12-03.md — full acceptance matrix, SHAs, evidence, financial declaration ($0).
Pending: Agent 11 independent qualification; owner physical-device acceptance; exact-head CI on PR #566.

## Update 2026-12-04a — AGENT 9 FINAL APPLICATION CONSOLIDATION (F01-F07)

Branch agent9/l3-final-application-qualification (PR #566), head b3655109+.
- F01 merges: agent11 ca677472 (L5 OPS 143->156 rows), agent3 06fc76f2 (L5 portfolio validation), agent2 5d26e1d6 (F01-F09 auth+OCR), agent8 32b455bc (L4 release-status, conflicts resolved).
- F02 canonical w-bundle rel-2026-12-02n_2026-12-03w (producer c3e68300) consumed: 21 tables/633,338 typed rows, VERIFY-OK, idempotent, s->w switch, w->s + s->w rollbacks; turnover sidecar typed-verified 83,534 rows; session_date compatible; 549,804-vs-549,805 reconciled (summary JSON rows=1 not a table). Evidence f02_canonical_bundle_w_2026-12-04.json.
- F03 single release-status service: unified nepse-release-status/1 merging agent8 nested + agent9 flat; /v1/release-status canonical + /v1/research/release-status alias; 8/8 tests; hardcoded warning stat removed.
- F04 dataflow retest: 9 DATA_BEARING / 24 RESTRICTED / 0 err post-merge.
- F05 owner staging access doc (read-only, zero-cost, no public deploy).
- F06 fresh benchmark 1,980 reqs 0 errors @83310d0f (load_f06/); p99 101-vs-121ms still UNRESOLVED.
- F07 freeze doc FINAL_CONSOLIDATION_2026-12-04.md; admitted=0; prod AI DISABLED; $0.
Pending: Agent 11 final qualification on frozen head; owner physical-device acceptance; exact-head CI on PR #566.
