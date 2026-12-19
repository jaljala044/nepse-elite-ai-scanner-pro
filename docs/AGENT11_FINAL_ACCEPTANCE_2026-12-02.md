# Agent 11 — Final Independent System Acceptance (2026-12-02)

## TASK01 — QA methodology corrected to Agent 3 v3 (PR #545 @74cc692c)

- v3 `portfolio_ledger` rewritten: order-level API (`orders=`), position aggregation, verified-calendar settlement (`session_dates`), pre-trade sector/position caps, duplicate order_id rejection, sellable-qty settlement lock, per-date MTM equity with reconciliation.
- Independent acceptance suite updated to current API: **38 tests, ALL PASS** (`evidence/agent11_qa/test_agent11_independent_qa_v3.py`).
- Mandatory references verified: A (2×BUY 10@100 → qty 20, cash 98,000, equity 100,000) ✅; B (100@500+20@500, sell 30@550 → cash 56,500, qty 90, equity 106,000) ✅; C (5-session purge + 3-session embargo as session-index gaps) ✅; D (thin bar → partial fill qty drops) ✅; E (entry vs exit delay → different events/timestamps) ✅; F (gross 10% − cost 2% → net 8%) ✅; G (missing mandatory cost evidence → certified rejected) ✅.
- **D-A3-01 reclassified FIX_VERIFIED**: v2 position-overwrite defect corrected — `p["qty"] += qty` aggregation confirmed by case A test.
- Agent 3 own suite: 44 tests PASS @74cc692c.

## TASK02 — Q28 scanner mathematical acceptance (PR #547 @8e1b5fd0)

`evidence/agent11_qa/test_agent11_q28_scanner_math.py` — **12 tests, ALL PASS**:
- 8 components, weights sum exactly 100 (wyckoff 25, trend 25, RS 15, broker 10, volume 10, liquidity 5, sector 5, smc 5)
- Missing SMC → coverage 95% → provisional → BUY blocked ✅
- Full coverage + HIGH + confirmed + liquidity + tradeable + R:R≥2 → BUY ✅
- Valuation references exact: P/E 20, EY 0.05, P/B 2.5, ROE 0.008, ROA −0.005, D/E 1.5, L/E 4.0 ✅
- Missing inputs → unavailable (never zero); future publication → rejected_timing; naive as_of → ValueError; negative ROA preserved ✅
- Net R/R < gross R/R under costs verified mathematically ✅
- Status: SYNTHETIC_TEST_PASS. V22–V53 full enumeration: PARTIAL (12 core math cases executed; remaining IDs map to Agent 2's own V-series tests — not independently re-enumerated this session).

## TASK03 — Data-producer acceptance (PRs #55/#48/#54/#50/#45/#54/#Agent10)

PARTIAL/BLOCKED_EXTERNAL: producer branches span multiple repos (nepse-smc-data, master-data, others). Exact heads listed in assignment not yet fetched/verified this session. No independent adversarial runs executed against H49–H62, C36–C47, M59–M69, R43–R51, A48–A58, N01–N10 — recorded as NOT_STARTED→PARTIAL, not claimed.

## TASK04 — Application acceptance (PR #546 @bda0c10d)

PARTIAL: Agent 9 owns browser/deployment; code-level checks from prior round stand (synthetic labelling, admitted_records=0). D21–D46 independent re-verification against new head NOT_STARTED.

## TASK05 — Master register
See AGENT11_MASTER_REGISTER_2026-12-02.md.

## Statuses
- Agent3 engine v3: SYNTHETIC_TEST_PASS (independent), defect D-A3-01 FIX_VERIFIED.
- Agent2 scanner math: SYNTHETIC_TEST_PASS (12 cases).
- Real-data backtesting: BLOCKED_EXTERNAL (certified canonical manifests absent — all agents agree).
- Production BUY: disabled. No self-awarded VERIFIED_COMPLETE.

## Continuation 2026-12-03 — v5 retest + new defect

- Agent 3 head advanced to **v5 `b9c93a73`** (real fee transfer, per-account reconciliation, verified-session settlement, integrated pipeline). Independent suite re-run: **40/40 PASS**; Agent-3 suite 64/64 PASS.
- New reference cases verified independently: settled cash **104,790** (fees 100/110), analytics n=2 / WR 50% / expectancy 2.5% / PF 2, R4 56,500/90/106,000.

### Defect D-A3-02 (reported to Agent 3, MEDIUM)

- **Commit:** `b9c93a73` — `backend/app/backtesting_engine.py::portfolio_ledger`
- **Function:** chronological driver builds `all_dates` from order dates ∪ mark_prices dates only; `session_dates` is used for settlement lookup/mark certification but does NOT extend the valuation calendar.
- **Effect:** if the last verified settlement date has no order or mark, `_settle_through` never runs for it. Top-level `settled_cash` and `unsettled_proceeds` reflect the last valuation observation, not the end of the verified session calendar. `final_equity` remains CORRECT (includes unsettled proceeds), but the `settled_cash` label is ambiguous/misleading to consumers.
- **Repro:**
  ```python
  sess=[2026-01-05..2026-01-16]; orders=BUY 100@500 fee100 (01-05), SELL 100@550 fee110 (01-08)
  led=portfolio_ledger(initial_capital=100000, orders=orders, session_dates=sess,
                       settlement_sessions=2)   # no mark_prices
  # led["settled_cash"]=="49900", unsettled_proceeds non-empty (settle 01-10)
  # led["final_equity"]=="104790" (correct)
  # with mark_prices={sess[-1]:{"X":"550"}} -> settled_cash=="104790" (correct)
  ```
- **Expected:** `settled_cash`/`unsettled_proceeds` reported as of verified-calendar end, or explicitly labelled "as of last valuation date"; ideally equity curve extends through session_dates.
- **Actual:** settled_cash=49900, unsettled list non-empty although settlement date (01-10) precedes calendar end.
- **Severity:** MEDIUM — equity math correct; reporting ambiguity only.
- **Owner:** Agent 3. QA does not modify engine.
- **Distinction requested by program:** cash-at-last-valuation (buckets, correct per date) vs unsettled proceeds (correct per date) vs "final" settled_cash (stale — defect) vs final_equity (correct).
