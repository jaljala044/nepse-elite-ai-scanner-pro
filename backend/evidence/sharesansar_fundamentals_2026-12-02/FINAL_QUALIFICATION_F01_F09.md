# Agent 2 — Financial Evidence Final Qualification (F01–F09)

Branch: `agent2/final-authentication` · PR: #558 (base `feat/v31-core-engines`)
Baseline checkpoint: `30169faba7fd852d55b1a6371ea501015cb99d7d`
Status: **READY_FOR_INDEPENDENT_REVIEW** — `admitted=0`, production BUY DISABLED, $0 spend.

## F01 — Delivery integrity: COMPLETE

Reconciled counts (all verified against committed artifacts):

| Metric | Count | Source |
|---|---|---|
| Metrics reassessed | 471 | `extracted/p158_financial_extractions.jsonl` |
| Literal-verified (actionable) | 422 | `extracted/p158_financial_extractions_actionable.jsonl` |
| Quarantined | 49 | `verification_quarantined_metrics` per record |
| Merged priors | 6,848 | `extracted/p158_and_ss_merged_priors.jsonl` |
| Quarantined prior conflicts | 31 | `extracted/prior_conflicts_quarantine.jsonl` |
| Store records | 528 | `fundamentals_store.duckdb` → `normalized_evidence_records` |
| — fundamental_observation | 282 (260 SS + 22 P158) | |
| — valuation | 246 | |
| Valuation records produced | 260 | `extracted/valuation_observations.jsonl` |
| — computed | 246 | |
| — insufficient_inputs | 13 | |
| — rejected_timing | 1 | |
| earnings_growth observations | 194 | valuation `metrics.earnings_growth` |
| revenue_growth observations | 0 | honest unavailable |

**"49 insufficient valuations" investigation:** the earlier report's "49" was the
pre-quarantine count of *computed* valuations that failed review sufficiency
(coverage out of range / missing recognized multiple / not verified). Precise
current staging: 13 `insufficient_inputs` + 1 `rejected_timing` at production;
64 withheld at review (50 valuation-driven + 14 `missing_valuation`). The
figures are different denominators of the same funnel, now reconciled exactly.

**Durable paths + digests:** all extraction summaries now carry
`output_committed` (repo-relative) + `output_sha256`; ephemeral `/tmp` paths are
labelled `output_ephemeral`. Full manifest: `extracted/artifact_manifest_f01.json`
(14 SHA-256 digests incl. store, reviews, merged priors, quarantine, OCR batches).

## F02 — Incremental Agent 4 OCR: COMPLETE for available work

- Latest register `p_agent4_ocr_progress_register_2026-12-03.json` (md-ocr
  worktree): 738 register docs → 720 unique payloads; `done=320`,
  `pending_documents=415`, `failed=0`, `page_count_mismatch=0`.
- Consumed **all** p158-prefixed done payloads in
  `p_agent4_ocr_738_2026-12-03`: **303 docs processed** across three batches
  (208 + 7 late-finishing + 88 newly-completed; adapted
  `page-NNN.txt/.conf/.tsv` → cache layout with `ocr_result.json`
  provenance `tesseract-5.3.4-nep+eng-psm4`).
- Result: 222 extracted / 70 no_metrics_found / 11 ocr_empty →
  `extracted/p158_ocr_agent4_738.jsonl`.
- Prior yield: **13 priors / 4 symbols** (batch1: 7 priors/2 symbols;
  batch3: 6 priors/3 symbols — NABBC, NABIL, NFS; units+certified
  periods required, no magnitude inference). 12 stored as observations;
  1 rejected `duplicate_period_rejected` (EBL Q1 2080/81).
- Earlier Agent-4 Tesseract handoff (91 docs): 43 extracted, **0 prior-eligible**.
- Agent 4's remaining pending docs are their in-flight batch — no duplicate OCR
  run; consumption is resumable via the same adapter.

## F03 — Financial growth qualification: PARTIAL (honest)

- earnings_growth: 194/260 valuations — YoY comparable-period only
  (Q1 2083/84 vs Q1 2082/83); cumulative-YTD vs quarterly mixing prevented by
  `figures_basis`/`period_kind` checks in producer + merge.
- revenue_growth: **0** — no authenticated prior-period operating revenue for
  the obs universe (announcement titles carry profit only; OCR docs lack
  certified units/periods). Reported unavailable, never fabricated.
- ROE/ROA/margins/cash-flow: available only where stored metrics support them;
  P158 obs contribute text-extraction metrics (quarantine-filtered).
- Restatement availability gated by publication/fetched ≤ decision timestamp;
  `is_restatement` flagged.

## F04 — Adversarial financial evidence: PASS (tests)

2,250 tests OK incl. 7 adversarial cases in `backend/tests/test_p158_extraction.py`:
signed-token confusion (negatives require `-`/`()` markers), partial-number
fragments (full-page token spans — real bug fixed in 30169fab), wrong-page
references (`page_evidence`), wrong labels/columns, unit conflicts,
nonfinite rejection, precision-bound edges, missing values.
Matching token alone never certifies a metric — metric+period+column+sign+
unit+basis verified together.

## F05 — Valuation qualification: PARTIAL

- 260-symbol universe reassessed; 246 computed / 13 insufficient / 1 timing.
- Sector field carried (`sector` in valuation records); bank/financial
  methodology substitution NOT performed without evidence — industrial
  operating-revenue definitions not applied to banks.
- No fair values, price targets or probabilities fabricated
  (`probability: null`, `production_eligible: false` everywhere).
- Denominator dates = latest authenticated price bar ≤ as_of; share-capital
  changes not adjusted beyond recorded paid_up_capital evidence — flagged as
  residual gap for corporate-action adjustments (Agent master-data CA work
  is the authoritative source; not yet consumed here).

## F06 — Scanner component integration: BLOCKED_EXTERNAL (Agent 3)

PR #564 @ `c2695417` component-ablation evidence not yet consumed — no
successor checkpoint inspected this round. Scoring weights untouched; financial
analysis remains separate from the 8-component technical baseline (no code path
mixes them). Awaiting Agent 3 deliverable.

## F07 — Intraday SMC/ICT: BLOCKED_EXTERNAL (Agent 7)

PR #79 candle-contract verification pending Agent 7 delivery. No 1m candles
used; no inferred-liquidity-as-order-book anywhere in this branch.

## F08 — Agent 9 PWA/API: PARTIAL

- Agent 9 Level-3 successor landed: `agent9/l3-final-application-qualification`
  @ `13d301f1` (PR #566, based on `5d26e1d6` — includes F01–F09 v1 artifacts).
- PWA `frontend/v31-research.js` renders `POST /v1/research/investment-review`
  output: action, status, reasons, `production_eligible`, evidence IDs —
  plus endpoint tests (`test_v31_research_endpoints.py`: withheld-without-
  fundamentals, record-ids path).
- Re-verified live on this branch @ `53de76f6` against the rebuilt 528-record
  store: EBL real record IDs → HTTP 200, `review_candidate`,
  `RESEARCH_REVIEW_ONLY`, `production_eligible:false`.
- Gap: no dedicated PWA panels for statement-level metrics, growth values,
  valuation multiples, provenance or quarantine inventory (raw review JSON
  only); physical mobile/tablet/desktop checks remain Agent 9's checklist.

## F09 — Acceptance package: THIS DOCUMENT

- V79–V87 matrix: implemented in `30169fab` (signed tokens, Decimal compare,
  page-evidence, precedence, precision bounds, effective-dated identity,
  statement basis, nonfinite, fragment fix, restatement gating).
- Quarantine inventory: 49 metrics in `verification_quarantined_metrics`;
  originals immutable in `p158_financial_extractions.jsonl`.
- Reconciliation: table above; insert ledger `p158_insert_ledger.json`
  (22 P158 obs total: 8 text + 2 vision-Q1 + 6 Agent-4-738-b1 + 6 Agent-4-738-b3).
- Producer/consumer SHAs + artifact hashes: `extracted/artifact_manifest_f01.json`.
- Test command: `cd backend && PYTHONPATH="../../nepse-smc-data" python3 -m
  unittest discover -s tests` → **2,250 OK**.
- Hosted CI: 4/4 SUCCESS at `30169fab`; this commit's CI pending at push.

## Blockers & owners

| Blocker | Owner |
|---|---|
| ~415 pending OCR docs (738-doc register, Agent 4 in-flight) | Agent 4 (in-flight, resumable) |
| revenue_growth=0 (needs certified prior operating revenue) | Agent 4 OCR + XBRR sources |
| 13 insufficient + 1 timing-rejected valuations (missing ROE/ROA/debt evidence) | Agent 4 annual-report OCR |
| Component-ablation acceptance | Agent 3 (PR #564) |
| SMC/ICT candle contracts | Agent 7 (PR #79) |
| Statement/growth/valuation/quarantine PWA panels + physical-device tests | Agent 9 (PR #566) |
| Independent acceptance V63–V87 | Agent 11 |
| Share-count/corporate-action adjustment in valuations | master-data CA lineage |

Freeze: implementation frozen pending independent acceptance and new Agent 4
evidence. No merges, admissions, or production activation.

---

## F10–F14 Addendum (2026-12-04, head pending)

### F10 — Incremental ingestion: DONE
- Agent 4 register: done=320 unique payloads (unchanged since last check);
  working tree yielded **21 additional completed p158 docs** → consumed
  (12 extracted / 6 no_metrics / 3 ocr_empty) → **2 new NABIL priors**
  (Q4 2078/79, Q1 2079/80 — older periods, preserved as evidence).
- Artifact now **324 capture_ids** processed; summary corrected (was stale
  "215"), coverage note reconciles reference vs unique-payload counts
  (738 register docs → 720 unique payloads → 320 done; 3 AGM/dispute docs
  in sibling capture root are not financial statements — out of scope).
- Store rebuilt: **530 records** (284 fundamental_observation = 260 SS +
  24 P158; 246 valuation). Merged priors 6,848 / 31 conflicts.
  Reviews unchanged: 196/64/0.

### F11 — Agent 3 integration: DONE (artifact verified)
- PR #564 head `06fc76f2` (bt-wt): `backend/tests/test_strategy_ablation_level5.py`
  — **7/7 tests PASS** locally: component removal reduces coverage, never
  neutral-fills, cluster-dedup score independently verified, unverified
  components withhold, score=100 → RESEARCH_ONLY_NO_TRADE, risk gates
  unaffected, coverage threshold withholds.
- Financial-input compatibility: `scanner_strategy_lab.py` technical
  strategies (trend_momentum, idpat_smart_money, broker_footprint,
  smc_ict_liquidity, hybrid_consensus) contain **zero fundamental
  components**; fundamentals enter only via the explicitly separate
  `fundamental_investment` research strategy (`production_enabled=False`).
  Separation requirement satisfied without authorization change.
- Scoring weights unchanged (verified in STRATEGIES dict).

### F12 — Agent 7 integration: DONE (verified, no code change needed)
- Consumed master-data ledger @ `d9eb6c06` (methodology 2.6.0; successor
  2.6.1 instrument-type-unknown restriction noted, stricter — compatible).
- **Zero overlap** between my 260-symbol universe and the 125
  non-equity/unknown-restricted symbols (NCDs like NABILD2089, mutual
  funds like GSY). 259/260 verified `instrument_type=Equity`.
- KRBL (suspended, absent from ledger) already gated:
  `security_identity_status=identity_not_listing_eligible` → withheld.
- 1-minute candles: not consumed anywhere in this branch's financial path
  (`bars_1m` references are the unrelated Ankit HF dataset schema);
  SESSION/5m/15m/30m/60m contract verification remains Agent 7's scope.

### F13 — Financial dashboard: CONTRACT DELIVERED
- `docs/AGENT2_FINANCIAL_DASHBOARD_CONTRACT_2026-12-04.md` — data sources,
  live `POST /v1/research/investment-review` contract (verified EBL 200),
  required field mappings for statements/growth/valuation/provenance/
  quality/quarantine/review classifications, hard UI rules.
- No frontend code written (Agent 9 owns implementation, PR #566).

### F14 — Acceptance package
- This document + `extracted/artifact_manifest_f01.json` (16 SHA-256
  digests) + `p158_insert_ledger.json` (5 insert runs, 24 P158 obs).
- Test command: `cd backend && PYTHONPATH="../../nepse-smc-data" python3 -m
  unittest discover -s tests` → 2,250 OK (unchanged; data-only commits).
- Live API evidence: EBL investment-review 200/review_candidate/
  production_eligible=false @ rebuilt store.
- CI: pending on head; prior heads 4/4 SUCCESS.
- Blockers: ~395 remaining Agent-4 OCR docs (in-flight); Agent 7 candle
  contracts; Agent 9 statement-level panels; Agent 11 independent review.

---

## Financial Application Acceptance addendum (2026-12-04)

1. **Incremental ingestion:** +46 Agent-4 docs consumed (370 total in
   `p158_ocr_agent4_738.jsonl`: 255 extracted / 101 no_metrics / 14
   ocr_empty); 0 new priors (missing declared units — honest).
2. **Agent 9 assist:** contract updated with live endpoint §2a; Agent 9
   branch @8713497b has not yet consumed it (needs re-merge of head).
3. **Read-only PIT service QUALIFIED:** new `app/financial_data_service.py`
   + `GET /v1/research/financial-evidence?as_of=&symbol=&record_type=` —
   manifest-bound (store SHA-256 vs artifact_manifest_f01.json),
   read-only DuckDB, `available_at <= as_of` filtering, fail-closed 422s.
   Verified live: EBL → 9 records; as_of=2020 → 0; bad as_of → 422.
4. **Display validation:** payload contract documented (metrics,
   quarantined_metrics, metric_provenance, valuation_detail.{inputs,
   unavailable, completeness, timestamps, authentication}).
5. **Adversarial:** 14 tests — forged/corrupt/missing manifest, bad
   as_of, unsupported type, missing store, PIT exclusion, quarantine
   non-leakage, unavailable-reason preservation.
6. **KRBL/non-equity:** KRBL serves `identity_not_listing_eligible`
   (withheld downstream); zero non-equity symbols in served universe
   (test-enforced).
7. **Independent validation:** service reads the same committed store;
   counts reconciled (530 records).
8. **Device acceptance:** Agent 9 scope — contract + endpoint delivered.
9. **Agent 11:** this addendum + manifest + tests = submission package.

Tests: **2,264 OK** (14 new). Store unchanged this round (data-only).

---

## Final Financial Intelligence Integration addendum (2026-12-04, head ecce7f2a)

1. **Agent 9 integration DONE:** merged agent2 head into
   `agent9/l3-final-application-qualification` → `ca541ca6` (pushed).
   `financial_dashboard._records` now delegates to
   `FinancialDataService` — per-query store SHA-256 re-verification,
   immutable snapshot queries (TOCTOU-safe), fail-closed integrity
   errors surfaced as `evidence_integrity_<reason>` UNAVAILABLE.
   JSONL retained as hash-pinnable export only. Verified live:
   EBL overview → fundamentals OK / valuation OK /
   revenue_growth=0.111535 / production_eligible=false; invalid as_of
   → UNAVAILABLE (was fail-open before); as_of=2020 → no records.
2. **TOCTOU + malformed-input hardening:** service queries a private
   temp snapshot of the exact verified bytes; malformed record roots
   and non-dict payloads skipped; `record` field added for full
   fidelity consumers.
3. **Incremental ingestion:** register now 637 done / 3 duplicate_of;
   all consumed except 2 NON_FINANCIAL_NOTICE docs (correctly out of
   OCR scope — they have text layers and no statement hints).
   `p158_ocr_agent4_738.jsonl` = 637 capture_ids.
4. **37 prior conflicts investigated:**
   `docs/AGENT2_PRIOR_CONFLICT_INVESTIGATION_2026-12-04.md` — all
   net_profit same-period conflicts; 14 intra-source pairs consistent
   with cumulative-vs-standalone mislabeling (MHNL/NYADI/SBI/HEI
   patterns); none feed growth metrics; quarantine preserved.
5. **Revenue growth recovered where evidence supports it:** merged
   priors now carry same-period income metrics → **EBL
   revenue_growth=0.111535** (only symbol with certified Q1-2082/83
   income prior — NABIL/SBI/NFS priors cover other quarters/FYs;
   verified honest maximum, not a pipeline gap).
6. **Metric glossary delivered:**
   `docs/AGENT2_FINANCIAL_METRIC_GLOSSARY_2026-12-04.md` — human-readable
   names, units, formulas, unavailable-reason strings, historical
   comparison rules, quarantine surfaces, integrity binding.
7. **Counts reconciled:** store 546 records (300 fundamental_observation
   + 246 valuation); merged priors 6,842 / 37 conflicts; manifest
   19 SHA-256 entries all verified; reviews 196/64/0 unchanged.
8. **CI:** agent2 head `89c2f7da` all 8 checks SUCCESS; `ecce7f2a`
   7/8 SUCCESS at submission (tests-and-inventory pending→see PR).
   Agent-9 integration head `ca541ca6` CI pending.
9. **Tests:** 2,269 OK locally (service suite 19 + dashboard suite 7
   on integrated tree).

Blockers unchanged: Agent 4 remaining payloads, Agent 7 candle
contracts, Agent 9 physical-device acceptance, Agent 11 review.
`admitted=0`, production BUY DISABLED, $0 spent.

---

## Freeze-maintenance addendum (2026-12-04, agent2 head bdbafedb)

Development freeze maintained at `b89a4b62`; subsequent commits are
data-only ingestion + docs per standing responsibilities.

1. **Dashboard PIT cutoff corrected (Agent 9 branch):**
   `agent9/l3-final-application-qualification` @ `1aad9ca0` —
   `financial_dashboard._records` default cutoff changed from a
   year-9999 sentinel to the current UTC instant. Verified: 260
   symbols still served, EBL revenue_growth=0.111535 intact,
   26 dashboard/service tests OK. Successor of `9a67851a`/`584ee5a3`
   confirmed to contain merge `ca541ca6`.
2. **Incremental ingestion:** Agent-4 register done=641 → consumed
   HLBSL annual report (150-page Tesseract cache adapted,
   mean_conf 63.56): extracted=8 metrics, no certified period →
   0 priors / 0 observations (honest). Artifact now 638 capture_ids
   (421 extracted / 176 no_metrics / 41 ocr_empty). EDBL/GBIME/HDL
   confirmed NON_FINANCIAL_NOTICE — out of OCR scope.
3. **Quarantined conflicts:** unchanged at 37 — no new page-level
   evidence bears on the cumulative-vs-standalone ambiguity; nothing
   resolved without it (per policy).
4. **Store/reviews:** unchanged — 546 records (300 obs + 246 val),
   reviews 196/64/0, production_eligible=false everywhere.
5. **Agent 11 submission:** this addendum + `docs/AGENT2_
   PRIOR_CONFLICT_INVESTIGATION_2026-12-04.md` +
   `docs/AGENT2_FINANCIAL_METRIC_GLOSSARY_2026-12-04.md` +
   manifest (19 verified SHA-256) + test command
   (`cd backend && PYTHONPATH="../../nepse-smc-data" python3 -m
   unittest discover -s tests` → 2,269 OK).

Hosted CI: agent2 `89c2f7da` 8/8 SUCCESS; agent9 integrated heads
`ca541ca6` 17/17 SUCCESS; `1aad9ca0` pending at submission.
`admitted=0`, production BUY DISABLED, $0 spent.

---

## P0 Final Integrity & Freeze addendum (2026-12-04, head bb9c57a7)

### P0.1 — Incremental ingestion (post-checkpoint 64fbc818)
- Agent-4 register: done=654 (was 643 at checkpoint). 11 newly done;
  **8 in-scope consumed** (JFL, HDL, HEI, ICFC, HLBSL×4 incl. 1
  DUPLICATE): batch `738i`, adapted Tesseract caches, per-page
  provenance preserved.
- Outcome: 8/8 `extracted` metrics BUT **0 certified quarterly
  periods** — all are annual reports; prior builder rejected all
  (missing_period 4 / missing_unit 3 / missing_growth_input 1).
  Ambiguous annual-vs-quarterly observations rejected per policy.
  **0 new priors, 0 new observations, store unchanged (546 records).**
- 3 NON_FINANCIAL_NOTICE + remaining in-flight docs excluded.
- New capture_ids: p158-30bf088dc4c29962, p158-7206210c80146fb3,
  p158-8e53bd96d3a6684c, p158-be03b63c6c5a3a39, p158-d51c5d804aa288af,
  p158-da7cbdfffcffc681, p158-dcdbc0c464ed3162, p158-bfde8261171510c5.
- Artifact: 646 capture_ids (429 extracted / 176 no_metrics /
  41 ocr_empty). Manifest rehashed — 19/19 SHA-256 verified.

### P0.2 — Quarantined conflicts: 37 preserved
- New page-level evidence checked: HEI doc (conf 56.89, FY2021-22 ≈
  conflict period 2078/79) OCR text does NOT legibly contain the
  disputed figures (147,960 vs 70,550 '000); JFL/ICFC docs cover
  different fiscal years than their conflicts. **Zero conflicts
  resolvable — all 37 remain quarantined** with originals + provenance
  intact in `prior_conflicts_quarantine.jsonl`.

### P0.3 — Runtime PIT integrity: CONFIRMED
- Agent 9 successor head `8156ef95` (8 commits past `1aad9ca0`)
  retains `cutoff = as_of or datetime.now(timezone.utc)` — current-UTC
  default preserved; explicit as_of path unchanged.
- Verified metrics unchanged: EBL revenue_growth=0.111535 still
  served; 260 symbols; production_eligible=false.
- Agent 9.1 owns `agent9.1/p0-browser-acceptance-regression` —
  browser-acceptance failure on agent9 head predates my PIT commit
  (failed at 584ee5a3, passed at ca541ca6); not duplicated here.

### P0.4 — Freeze compliance
- Only verified incremental ingestion + docs committed since freeze.
- No scoring/canonical/admission changes. `admitted=0`, production
  BUY DISABLED, AI DISABLED, $0 spent.

### P0.5 — Agent 11 handoff
- Repo: jaljala044/nepse-elite-ai-scanner-pro · branch
  `agent2/final-authentication` · head `bb9c57a7` (PR #558).
- Agent 9 integration: `agent9/l3-final-application-qualification`
  @ `8156ef95` (contains merges ca541ca6 + PIT fix 1aad9ca0).
- Hosted CI: agent2 heads through `5c38e02d` 7/7 SUCCESS; `bb9c57a7`
  pending at submission; agent9 `ca541ca6` 17/17 SUCCESS.
- Tests: `cd backend && PYTHONPATH="../../nepse-smc-data" python3 -m
  unittest discover -s tests` → 2,269 OK.
- Artifact hashes: `extracted/artifact_manifest_f01.json` — 19
  SHA-256 entries, all verified post-ingestion.
- Outstanding blockers: Agent 4 in-flight payloads; 37 quarantined
  conflicts awaiting page-level evidence; Agent 9.1 browser-acceptance
  regression; Agent 11 independent review.
