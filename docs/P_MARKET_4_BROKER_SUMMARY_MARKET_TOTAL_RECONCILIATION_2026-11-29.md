# P-market.4 — Broker Summary Full-Date Market-Total Reconciliation (2026-11-29)

Extends P-market.3: instead of row-level floorsheet comparison (limited to
2 overlapping dates), reconciles **market totals** for all 44
`broker_summary` dates against two independent expected sources.

## Method

For each `scanner_inputs/broker_summary/YYYY-MM-DD.csv`: summed `buy_qty`
and `buy_value` across all symbol-broker rows (each contract counted once
on the buy side), then compared to:

1. `floorsheet_reconciliation.csv` + `backfill_broker_reconciliation_
   2026-11-22.csv` expected totals (SocrateAI floorsheet source)
2. `market_summary_daily.csv` published `traded_shares`/`turnover_npr`

## Results

| Check | Dates compared | Exact matches | Mismatches |
|---|---|---|---|
| vs floorsheet reconciliation | 41 | **41** | 0 |
| vs market_summary_daily | 44 | **44** | 0 |

- 3 dates (2026-11-23/24/25) postdate the floorsheet reconciliation but
  match `market_summary_daily` exactly.
- Turnover matched within 0.01 on every comparable date.
- Coverage window: 2026-07-24 → 2026-11-25, all sessions.

## Verdict

The `broker_summary` archive is now verified at **two levels**:

- **Row level** (P-market.3): 22,591 symbol-broker pairs, 0 mismatches on
  the 2 dates with local floorsheet transactions.
- **Market-total level** (this phase): all 44 dates reconcile exactly to
  independently published market totals.

Broker-level analysis on this archive is evidence-backed for the full
coverage window. Remaining caveat: broker *identity* (code→name) still
depends on the current-state CDSC directory.

## Artifact

`data/reports/broker_summary_market_total_reconciliation_2026-11-29.json`
