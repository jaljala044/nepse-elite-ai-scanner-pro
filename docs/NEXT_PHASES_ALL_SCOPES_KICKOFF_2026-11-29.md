# Next Phases — All Scopes Kickoff (2026-11-29)

Branch `p4114/2024-post-boundary-lifecycle-cohort` (PR #469). User requested starting
all four phase scopes (A: Phase 3–5, B: Roadmap Phase 1–3, C: data gates, D: earlier
Phase 1–3). This kickoff merges them into one safe order. Data-quality gates remain
upstream: research, scanner/backtest, portfolio and product work must not promote
unverified data.

## Merged phase order

### Phase N1 — Data acquisition & verification gates (scopes B-Phase1 remainder + C)
Goal: complete verified-data coverage before any analytical promotion.
- Bounded Urek download → per-file/session manifests, quarantine + independent audit.
- Kaggle legacy archive staging/validation using owner-configured credentials only.
- Parquet schema/row inspection → normalize separately → reconcile overlaps/conflicts.
- Trading-calendar-aware coverage matrix + authoritative OHLCV reconciliation.
- Corporate-action ledger: candidates verified (P4.11.24); still needs dated primary
  notices before adjustment admission.
Blockers: external credentials/network/storage; no fabrication of dates/rows.

### Phase N2 — Methodology validation (scope A-Phase3 + D-Phase3)
Goal: formalize and test SMC / Wyckoff / VSA / IDPAT / ICT definitions.
- Inventory existing contracts: `SMC_STRUCTURE_MULTITIMEFRAME.md`,
  `WYCKOFF_CANDIDATE_EVENTS.md`, `VOLUME_VSA_FEATURES.md`,
  `TREND_AND_RELATIVE_STRENGTH.md`, `RELATIVE_STRENGTH_FEATURE_CONTRACT.md`.
- Define pass/fail fixtures and look-ahead-bias checks for each methodology.
- Extend broker/floorsheet provenance beyond P-market.1–4 only where coverage is proven.
- Reconcile 281 active equities vs the 309-stock universe target
  (`UNIVERSE_AND_SYMBOL_RECONCILIATION_REVIEW_2026-11-26.md`).

### Phase N3 — AI scanner & backtesting (scope A-Phase4)
Entry gate: N1 data gates passed for the symbols/windows used; N2 methodology fixtures pass.
- Use existing immutable signal/outcome store (`P4_6_IMMUTABLE_SIGNAL_OUTCOME_STORE.md`)
  and scoring coverage gate (`SCORING_COVERAGE_GATE.md`, `STAGE1_RUNTIME_EVIDENCE_GATE.md`).
- Walk-forward evaluation only; no look-ahead; report coverage and missing-data handling.
- Keep AI trading recommendations disabled until evidence gates pass.

### Phase N4 — Portfolio intelligence (scope A-Phase5)
Entry gate: N3 scanner outputs have validated outcomes and risk fields.
- Build on `PORTFOLIO_INTELLIGENCE_DATA_MODEL_THREAT_PRIVACY_DESIGN.md` and
  `PORTFOLIO_INTELLIGENCE_SLICE_A.md`; keep privacy/threat model constraints.

### Phase N5 — Product (scope B-Phase3)
Entry gate: analytical interfaces stable; data quality gates pass.
- Persistent DB/migrations, web dashboard/charting, Android client, authN/Z,
  private deployment/backups/monitoring/audit logs, scheduled scans last.

## First concrete tasks started now
1. This register commits the merged order and gates.
2. Universe reconciliation: compare 281 active equities to the 309-stock target and
   document the delta before scanner/backtest scoping.
3. Methodology fixture inventory: list existing SMC/Wyckoff/VSA/IDPAT docs and mark
   which have executable tests vs prose-only definitions.
4. External data readiness: record credential/network blockers for Urek and Kaggle
   without attempting unauthenticated bulk downloads.

## Guardrails
- No raw historical data modified; no canonical/training promotion.
- `canonical_promotion_allowed` and `training_promotion_allowed` remain false.
- Unresolved mismatches stay visible; no neutral-50 scoring for missing data.
- Automated trading remains out of scope.
