# N1 Universe Reconciliation — 281 equities vs 309-stock target (2026-11-29)

Branch `p4114/2024-post-boundary-lifecycle-cohort` (PR #469). Executes kickoff task 2
(`docs/NEXT_PHASES_ALL_SCOPES_KICKOFF_2026-11-29.md`). Scope: reconcile the active
equity manifest to the "309-stock universe" target without forcing counts.

## Verified counts

| Artifact | Rows | Composition | Status |
|---|---:|---|---|
| `data/reference/nepse_active_equity_manifest_2026-11-26.csv` | 281 | `instrument_type=Equity` ×281 | active-equity manifest |
| `data/reference/nepse_target_universe_candidates_2026-11-26.csv` | 325 | Equity 278 + Mutual Fund 47 | `current_candidate_not_lifecycle_verified` |
| `data/reference/nepse_equity_candidate_additions_2026-11-26.json` | — | base 278E/47MF → candidate 281E/47MF | `manifest_verified=false` |

The three bridge symbols are `NESDO` (ID 8041, listing 2022-03-27, first trade
2022-03-28), `ULBSL` (ID 8063, 2022-05-26/27) and `YMHL` (ID 9342, 2026-06-19/22),
each with provider listing/first-trade evidence in the additions JSON.

## 309-stock target status

"309-stock universe" appears only as a ROADMAP/scanner target
(`docs/ROADMAP.md`, `docs/PIPELINE_STATUS_2026-11-23.md`,
`docs/MASTER_PRIORITIES_2026-11-25.md`). **No authoritative 309-member manifest or
dated membership table exists in the repo.** The evidenced candidate universe is
325 records (278E + 47MF); the evidenced active-equity set is 281. The delta to 309
is therefore undefined and must not be forced.

## Decision / next gate

- Do **not** promote the 281-equity manifest to canonical or claim a 309-stock
  universe yet.
- Next gate: dated, instrument-type-verified membership reconciliation (equity vs
  mutual fund vs debt) plus stable-ID/effective-date continuity, per
  `docs/UNIVERSE_AND_SYMBOL_RECONCILIATION_REVIEW_2026-11-26.md` remaining work.
- Historical filename aliases (29 unresolved) and NICEF first-trade acquisition stay
  open; no raw OHLCV changes.

## Evidence refresh note

After merging `origin/p4114/2024-post-boundary-lifecycle-cohort` (P4.12 typed-event
semantics), `data/reports/identity_readiness_2026-11-29.json` was regenerated:
lifecycle remains **200 dated / 81 undated**; typed events remain **127** but now
split as `first_executed_trade` 69 + `exchange_reported_trading_start_reference` 52
(+ merger/listing types), `primary_notice_count` 54. All admission/promotion flags
remain false.
