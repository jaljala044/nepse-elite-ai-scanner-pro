# P-market.3 — Broker Summary Archive Cross-Validation (2026-11-29)

Continuation of item 7 (P2 market/broker intelligence). Validates the
`nepse-history-starter` `scanner_inputs/broker_summary/` archive (44 daily
files, per-symbol per-broker aggregates) against the local floorsheet
transaction archives.

## Method

Re-aggregated each local floorsheet CSV by `(symbol, broker)` for
buy/sell quantity and value, then compared row-by-row against the matching
`broker_summary` date file. Quantities must match exactly; values within
0.01 (float representation noise only — all 270 initial diffs were
sub-cent rounding).

## Results

| Date | Floorsheet pairs | Broker-summary pairs | Common | Qty mismatches | Value mismatches >0.01 |
|---|---|---|---|---|---|
| 2026-11-18 | 11,326 | 11,353 | 11,326 | **0** | **0** |
| 2026-11-19 | 11,265 | 11,276 | 11,265 | **0** | **0** |

**22,591 common symbol-broker pairs, zero mismatches.** The
`broker_summary` archive is a faithful aggregation of floorsheet
transactions.

## Coverage deltas (broker_summary ⊋ floorsheet)

- `broker_summary` includes non-equity instruments the local floorsheet
  file omits: `ICFCD89`, `NMLBBLP` (2026-11-18), `RSY2` (both dates).
- The floorsheet file itself contains 66 non-equity symbols
  (debentures `CBLD88`, rights `GBILD86/87`, `GBIMESY2`, etc.) — instrument
  coverage differs by source vintage, not by error.

## Verdict

`broker_summary` is **validated as a derived aggregate** for the two
overlapping sessions. It can be used for broker-level analysis with the
caveat that identity mapping still depends on the current-state CDSC
directory (no dated effective history).

## Artifacts

- `data/reports/broker_summary_cross_validation_2026-11-29.json`

## Remaining gaps

- 42 of 44 `broker_summary` dates have no local floorsheet for row-level
  comparison (source archive only reachable via the history-starter repo).
- Hash-pinning of `broker_summary` files against their upstream acquisition
  source is not established in this pass.
