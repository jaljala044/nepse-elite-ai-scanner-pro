# Independent EMA 9/55 Colab qualification

This is a separate research-only reference harness for issue #633. It does not replace PR #624's indicator implementation and does not modify production scoring, API contracts, scanner admissions or recommendations.

## Scope

- Daily EMA 9/EMA 55 with SMA seeding and causal updates.
- Observed bullish crossover, a later completed confirmation candle above EMA 9, and next-session entry reference.
- Support must be marked explicitly; sideways-market and not-near-resistance context must be explicitly attested.
- No support inference, future-bar use, forward-fill, trade authorization or performance claims.
- Transaction-cost arithmetic requires explicit inputs and is separate from candidate eligibility.
- Volume thresholds, gap filters, corporate-action/news exclusions, stop/target, R:R, trailing stop and exit rules remain blocked until the owner-supplied original specification is reconciled.

## Run in Google Colab

Open `ema_9_55_independent_qualification.ipynb` in Colab and run all cells. The notebook checks out the pinned source commit, runs the independent Python unit tests and emits a JSON run manifest.

No credentials, market-data downloads, paid APIs or historical collection are used. The notebook uses synthetic fixtures only. The currently recorded real-data gate is `BLOCKED_REAL_DATA`; synthetic output is not a backtest or evidence of profitability.

## Reproducibility

The notebook's `PINNED_COMMIT` identifies the exact commit containing the reference module and tests. Update the pin only when those files change, then record the new commit and rerun the notebook. Colab execution status remains `NOT_EXECUTED` until a real Colab run produces its timestamped manifest and outputs.
