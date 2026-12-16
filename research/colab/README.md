# EMA 9/55 Colab execution runner

This notebook is an execution wrapper for the existing, pinned implementation and synthetic regression suite in PR #624. It intentionally contains **no second EMA implementation**, does not duplicate PR #624 and does not modify its implementation.

## Reproducible run

- Pinned source: PR #624, branch `chatgpt/phase8-ema9-55-research`, commit `d7c8c8e2069e291c1f7fe57b085230a75d913abe`.
- Runs the existing `test_ema9_55_research.py` suite (23 synthetic tests at the checkpoint) and `test_scanner_backtest_comparison.py`.
- Uses only Python's standard library and the repository's existing tests; no market-data download, paid API, credentials or historical collection.
- Detects whether the notebook is actually running in Google Colab and writes `NOT_EXECUTED_IN_COLAB` otherwise.

## Qualification boundary

The original full strategy prompt was not recovered. PR #624 deliberately keeps exit/stop/target rules blocked and always returns `NO TRADE`. The real-data gate remains `BLOCKED_REAL_DATA` (zero reviewed rows and zero admitted symbols). Synthetic tests are not a backtest, performance result or evidence of profitability.

After a genuine Colab run, preserve the printed JSON manifest and attach the notebook execution metadata/output to Issue #633. Do not change the pinned commit without recording a new source SHA.
