# A3 P0 Final Quantitative Acceptance — 2026-12-05

Branch: `agent3/p0-quantitative-runtime` @ `7a4cfafe` (PR #577)
Frozen L5 engine: `agent3/l5-historical-portfolio-validation` @ `9bd1f1da` — untouched, preserved.

## T11 — Quarantine end-to-end verification

- New `backend/tests/test_quarantine_e2e_adversarial.py` — 16 tests, all green:
  missing symbols, invalid session dates, unmapped broker rows cannot
  produce analytical signals; restricted records excluded from model
  training, portfolio valuation and backtest fills; explicit markers
  enforced; fail-closed behavior documented.
- `quarantine_guard` docstring corrected: unattributable rows make the
  ledger decision *inapplicable* (they cannot match `(symbol, day)`
  keys), not bypassed — markers and downstream contracts still apply.
- `portfolio_valuation.daily_portfolio`: explicit marker screening on
  marks/benchmark always rejects; `(symbol, date)` ledger keys applied
  to the valued security's marks when symbol is supplied.
- `historical_trade_simulation.simulate`: bars matching pinned
  `(symbol, session)` quarantine keys can never produce a fill;
  invalid configured ledger fails closed via `runtime_quarantine_keys`.

## T12 — PR #578 dependency reconciliation

- Root cause confirmed: PR #578 was cut from stale snapshot `bd7eb792`
  where `main.py`/`test_agent10_runtime_security_audit.py` referenced
  `consume_release_bundle`, absent from that tree's consumer.
- Latest integrated runtime (`agent10/p0-runtime-security-audit` @
  `017a1aa9`) repaired the contract: `main.py` imports
  `inspect_release_bundle`, which the consumer exports; zero remaining
  `consume_release_bundle` code references (only audit-doc mentions).
- The test-isolation fix is already upstream at `017a1aa9` — PR #578
  closed as redundant; nothing to integrate.

## T13 — Investment-horizon trade plan

- New `backend/app/investment_horizon_plan.py` + 10 tests, all green.
- Evidence contract (all required, `status: verified`): fundamentals,
  long-term trend (`window_sessions >= 126`), valuation vs own history,
  corporate-action state (`verified_clear` or explicit restrictions),
  verified support/resistance zones.
- Outputs only from verified geometry: accumulation range = verified
  support band; structural invalidation = sustained close below support;
  exit objectives = verified resistance zones; reward/risk computed only
  when fully justified. Missing/unverified -> `evidence_incomplete`,
  values stay `unavailable`/`None`.
- Corporate-action restrictions -> `plan_status: restricted`.
- Long-term downtrend flagged via `regime_warning`, never hidden.
- `action` is always `NO_TRADE`, `production_approved=False`,
  `classification=research_only`. No short-term assumptions (no stop
  percentages, no session-count holds). Scoring weights untouched.

## T14 — Final quantitative integration

- Verified against latest integrated runtime heads:
  `agent9/l3-final-application-qualification` @ `e56893fa`,
  `agent9/final-application-integration` @ `8f77d6fe`,
  `agent11/final-release-qualification` @ `6d89697d`.
- `portfolio_valuation.py` and `historical_trade_simulation.py`:
  integrated runtime contains no conflicting changes — this branch's
  screening additions apply cleanly on top.
- `scoring_engine.py`: identical across all heads (frozen weights).
- **Integration conflict flagged for Agent-9/Agent-11**:
  `quarantine_guard.py` diverged — integrated runtime added a
  `runtime_generation.artifact_authorized` generation-consistency pin
  (T09) AND retains `ledger_blocked` raising `ValueError` on
  unattributable market rows (the crash class fixed in PR #577).
  Merge must combine the T09 pin with the unattributable-row handling;
  neither side alone is correct.
- Exact-head hosted CI on `7a4cfafe`: **6/6 SUCCESS**
  (unit-tests, backend-unit-tests, evidence-audit, portfolio-tests,
  restart-persistence, tests-and-inventory).
- Local regression: 144 targeted tests green (quarantine E2E,
  investment plan, portfolio valuation, trade simulation, feature
  pipeline, capture pipeline, walk-forward, scenario validation,
  portfolio accounting, horizon outcomes).
- Invariants: `admitted_records=0`, production AI DISABLED,
  production BUY DISABLED, no scoring-weight changes, $0 spend,
  no merges.
