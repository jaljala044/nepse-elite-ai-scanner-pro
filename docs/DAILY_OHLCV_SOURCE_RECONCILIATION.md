# Daily OHLCV source reconciliation

The source-daily reconciler now distinguishes share volume from rupee turnover
and reports exact HLCV matches separately from full OHLCV matches.

## Input CSV

Each input file has one or more rows with these required columns. Supply the publisher/source ID in a source_id column, or use the CLI form source_id=path (for example, ShareSansar=data.csv):

- source_id
- symbol
- date (ISO-8601 calendar date)
- open, high, low, close
- volume (shares)

The optional turnover column is the value traded in NPR. If it is absent or
blank for any row in a source/date group, that group's turnover total is
reported as null, not zero. Volume is never used as a proxy for turnover.

## Run

From the backend directory, run:

    python reconcile_ohlcv_source_daily.py --input ShareSansar=data/source-a-daily.csv --input SocrateAI=data/source-b-daily.csv --control-totals data/source-daily-controls.csv --output data/reports/source-daily-reconciliation.json

The optional control CSV requires source_id,date,row_count,total_volume and
may additionally contain total_turnover_npr. An empty input file is rejected
unless its source ID is explicitly supplied (for example, source_id=path); an
explicitly identified empty archive can then be reported as missing source rows
when a control total exists. Turnover control checks run
only when the control provides a total; a supplied turnover control fails if
the source rows do not all carry turnover.

## Comparison output

For each date/symbol with at least two sources, the report records:

- exact full OHLCV matches;
- exact HLCV matches where open differs;
- partial matches and field-by-field differences;
- turnover comparability and equality as a separate field;
- all source values, duplicates, row counts, volume totals and turnover totals.

A missing turnover value is not a zero observation. A source's reported total
is never overwritten by another source's value. The report also pins each input file path, source ID, byte count and SHA-256
for exact-byte reproducibility. The report is descriptive only: it does not
select a winner, correct data, certify an exchange session, infer publisher
independence, or permit canonical/training/backtest admission.
