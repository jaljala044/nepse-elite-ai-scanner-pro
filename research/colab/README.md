# EMA 9/55 Colab execution runner

This notebook is an execution wrapper for the existing, pinned implementation and synthetic regression suite in the clean-stack replacement PR #789. It intentionally contains no second EMA implementation and does not duplicate the strategy.

## Reproducible free-CPU Colab run

1. Open research/colab/ema_9_55_independent_qualification.ipynb in Google Colab.
2. Select Runtime → Change runtime type → CPU. Do not enable a paid accelerator.
3. Run every cell from a fresh runtime with internet access to the public GitHub repository.
4. The notebook verifies that the pinned PR #789 commit resolves exactly and is reachable from the declared source branch before running either test suite.
5. It runs the existing test_ema9_55_research.py and test_scanner_backtest_comparison.py suites; it does not reimplement EMA calculations.
6. Preserve run_manifest.json, run_report.md, raw test logs and run_bundle.zip from the generated /content/ema955-colab-results/<run-id>/ directory as a new immutable artifact on the PR/issue qualifying this exact #789 runner revision; never replace or relabel the historical #624 bundle.

## Reproducibility and safety

- Current runner pin: replacement PR #789, branch chatgpt/phase8-ema9-55-research-rebased-20261221, commit caeb9553938ebd617cff8246bcbc661928414810.
- Historical Colab evidence bundle `20261219T114609Z-0b8b342c` remains immutable and records execution against the former PR #624 commit `b1485d6ba0b8929f61523db729dffbfffaaae506`; its 34 EMA + 8 scanner tests and output hashes remain historical evidence for that exact revision, not a claim that the rebased PR #789 was executed in Colab. The original manifest and ZIP are preserved unchanged in [the historical #718 capture commit](https://github.com/jaljala044/nepse-elite-ai-scanner-pro/tree/f0bdef8bf385e628e95e6dc13e0f68b6952d2c70/research/colab/evidence/20261219T114609Z-0b8b342c); this current-main port does not duplicate or rewrite that bundle.
- Only Python's standard library and the repository's existing tests are used; no market-data downloads, paid API, credentials or historical collection.
- The manifest records the actual checked-out commit, source branch tip, actual execution environment, UTC timestamps, per-suite test counts/results, and SHA-256 plus byte counts for every saved log/report output.
- A run outside Google Colab is explicitly marked NOT_EXECUTED_IN_COLAB; a local run is not accepted as the required Colab execution evidence.
- The user's recoverable chat-specified EMA 9/55 rules are documented in `docs/PHASE8_2_EMA9_55_RESEARCH_2026-12-14.md`; the original prompt artifact itself remains missing. The manifest therefore records `CHAT_SPECIFICATION_RECONCILED_ORIGINAL_ARTIFACT_MISSING`, not source-artifact recovery.
- Real-data qualification remains BLOCKED_REAL_DATA (zero reviewed rows and zero admitted symbols).
- The pinned implementation reports three research-only exit triggers: first resistance reached, trailing stop hit, and a completed daily close below EMA 9. It records `stop_target_status=NOT_REQUIRED_BY_BASELINE` and returns `NO TRADE`. Synthetic tests do not establish historic or expected performance.
- A failed suite still writes the manifest, report and logs before the notebook raises an error.

Do not change the pinned commit without recording and reviewing a new source SHA. The archived run manifest must never be rewritten to impersonate a run against a different commit. Do not use the notebook to authorize trades, change the strategy, or enable production signals.
