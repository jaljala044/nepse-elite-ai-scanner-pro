# Agent 11 — BT01–BT62 Enumeration Map
Date: 2026-12-03. Producer: Agent 3 `backtesting_engine.py`/`performance_analytics.py`.
Tested head: `b9c93a73` (engine v5); consolidation `fdb6e293` engine byte-identical.
Consumer: this document + `evidence/agent11_qa/test_agent11_independent_qa_v3.py` (40 tests) + Agent 3 suite (64 tests) — all green at pinned head.

## Method
Every BT ID actually referenced in engine source, Agent 3 commit messages, and
Agent 3's test suite is mapped below to its code anchor and independent test
evidence. IDs with no reference anywhere in the repository are listed as
UNMAPPED — the per-ID case text for BT01–BT62 was not present in any repo
artifact available to QA; definitions for unmapped IDs are an external
dependency (master task spec held by coordinator/ChatGPT Work).

## Referenced BT inventory (35 IDs)

| BT IDs | Area (per code/commit labels) | Code anchor | Independent evidence | Status |
|---|---|---|---|---|
| BT01 | Availability-timestamp authentication | `authenticate_timestamp` L44 | v3 suite: naive/missing/malformed/post-cutoff rejected | SYNTHETIC_TEST_PASS |
| BT02 | Cost-schedule authentication | L130 | forged cost schedule rejected | SYNTHETIC_TEST_PASS |
| BT03 | Decision-date look-ahead isolation | `check_lookahead` L89 | future bar/CA/fundamentals/sector → violation; missing mandatory fields fail closed | SYNTHETIC_TEST_PASS |
| BT04–BT07 | Execution realism: next-open entry, partial fills, circuit band, stop-gap, settlement lock, sizing | `simulate_order` L161, `evaluate_exit_path` L305 | entry-before-signal impossible; liquidity missing rejected; oversell rejected; unsettled proceeds cannot fund buys; settlement date not fabricated | SYNTHETIC_TEST_PASS |
| BT05/BT06 | Ledger accounting + MTM | `portfolio_ledger` L385 | mandatory accounting reference 100k→56.5k settled→106k MTM exact; case C 50k/55k/105k | SYNTHETIC_TEST_PASS |
| BT08 | Historical-segment eligibility (delegates to real gate; certified_eligible always []) | L119 | identity-only rejected; approved_backtest_eligible=False fail-closed | SYNTHETIC_TEST_PASS |
| BT09 | Purged/embargoed walk-forward partitions | L824 | disjoint ordered partitions; no future overlap | SYNTHETIC_TEST_PASS |
| BT10–BT12 | Analytics denominators/CI/NaN-safety | `performance_analytics` | missing returns excluded not zero; Wilson CI; JSON-safe `_clean`; case G math exact (33.333%/1.6667%/PF2) | SYNTHETIC_TEST_PASS |
| BT13 | Analytics metric set (Sharpe/Sortino/CAGR freq-gated, cost sensitivity, benchmark alpha/beta) | performance_analytics v4 | Sharpe rf-independent std; cost sensitivity pct→fraction fix; benchmark aligned by verified dates; conflicting duplicate dates rejected | SYNTHETIC_TEST_PASS |
| BT14 | Walk-forward end-to-end | `walk_forward_eval` | purge+embargo+horizon purge+frozen params | SYNTHETIC_TEST_PASS |
| BT15–BT23 | Order-level ledger: duplicate-ID rejection, oversell/unsettled-share rejection, settled vs unsettled buckets, pending-buy delivery locks, sector/position caps, daily MTM, zero-residual reconciliation | `portfolio_ledger` v3 L385 | per-order events; rejected order cannot modify positions; partial sell preserves qty; sector cap enforced | SYNTHETIC_TEST_PASS |
| BT24–BT26 | — | — | no reference in repo | UNMAPPED (spec dependency) |
| BT27/BT28 | Sector/position exposure = remaining qty × PIT marks; missing marks fail closed | L431, v5 mark-based | case B/F: exposure uses marks; missing sector mark blocks; no cost-basis substitution | SYNTHETIC_TEST_PASS |
| BT29 | — | — | no reference | UNMAPPED |
| BT30/BT31 | `orders_from_simulations` bridge: only filled sims become orders; actual sim fees transferred | L716 | case A rejected sim no ledger effect; zero fee only via explicit synthetic_zero_fee | SYNTHETIC_TEST_PASS |
| BT32 | — | — | no reference | UNMAPPED |
| BT33 | `independent_reconciliation` rebuilds holdings+cash from immutable events | L765 | case F independent reconciliation; combined-balance tampering detected (v5 per-account) | SYNTHETIC_TEST_PASS |
| BT34 | — | — | no reference | UNMAPPED |
| BT35–BT39 | v4 acceptance block (CASE A–H: fees, settlement split tamper, missing sector mark, mark validity, round, censored outcomes) | v4 commit cc69617d; tests L526+ | 64-test suite incl. CASE A–H all green | SYNTHETIC_TEST_PASS |
| BT40 | — | — | no reference | UNMAPPED |
| BT41 | Bridge integration into ledger | L716 | orders→ledger path verified in integrated pipeline | SYNTHETIC_TEST_PASS |
| BT42–BT44 | — | — | no reference | UNMAPPED |
| BT45 | Settlement advances only through VERIFIED session dates | L645 | case E unverified calendar settlement unresolved; no calendar-day offsets | SYNTHETIC_TEST_PASS |
| BT46/BT47 | — | — | no reference | UNMAPPED |
| BT48–BT51 | v5 acceptance block (fee transfer, per-account reconciliation, verified-session settlement, horizon windows, equity completeness) | v5 commit b9c93a73 | 64-test suite incl. CASE A–G + BT48-51 green | SYNTHETIC_TEST_PASS |
| BT52 | `run_integrated_pipeline` — ONE authoritative end-to-end pipeline, all 15 stages | L989 | end-to-end synthetic run green; single-engine confirmed on consolidation branch | SYNTHETIC_TEST_PASS |
| BT53–BT62 | — | — | no reference | UNMAPPED (spec dependency) |

## Coverage denominator (honest)
- Referenced IDs: 35 of 62 (BT01–BT23 minus none, BT27/28, BT30/31, BT33, BT35–BT39, BT41, BT45, BT48–BT52, plus BT12/BT13/BT14).
- UNMAPPED IDs: BT24, BT25, BT26, BT29, BT32, BT34, BT40, BT42, BT43, BT44, BT46, BT47, BT53–BT62 (27 IDs).
- All 35 referenced areas: SYNTHETIC_TEST_PASS at `b9c93a73` (104 tests total green).
- UNMAPPED IDs: NOT_STARTED — blocked on external BT case spec; cannot fabricate definitions.
- Real NEPSE backtesting: BLOCKED_EXTERNAL (no certified canonical manifests) — unchanged.
- Open defect: D-A3-02 (settled_cash staleness beyond last mark date) — MEDIUM, reported to Agent 3, retest pending patch.
