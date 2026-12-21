"""Regression tests for run-cutoff filtering of PIT backtest signals."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import historical_backtest_runner as runner  # noqa: E402
from app.backtesting_engine import HORIZONS  # noqa: E402


class HistoricalBacktestCutoffTests(unittest.TestCase):
    def test_future_decision_dates_and_times_are_excluded_before_replay(self):
        signals = [
            {"symbol": "AAA", "decision_date": "2026-01-07",
             "decision_time": "2026-01-07T16:00:00+05:45"},
            {"symbol": "AAA", "decision_date": "2026-01-08",
             "decision_time": "2026-01-07T17:00:00+05:45"},
            {"symbol": "AAA", "decision_date": "2026-01-07",
             "decision_time": "2026-01-08T00:00:00+05:45"},
        ]
        captured = []
        def replay(**kwargs):
            captured.extend(kwargs["signals"])
            return {"sample_size": len(kwargs["signals"])}
        with patch.object(runner.chc, "load_certified_ohlcv_bars",
                          return_value={"status": "LOADED", "bars": [],
                                        "bar_count": 0, "quarantined_rows": 0,
                                        "symbols": [], "date_range": None,
                                        "result_label": "HISTORICAL_RESEARCH",
                                        "verdict": {"bundle_id": "fixture"}}), \
             patch.object(runner.chc, "bars_by_symbol",
                          return_value={"AAA": [{"date": "2026-01-08"}]}), \
             patch.object(runner.sbt, "replay_strategy_horizon",
                          side_effect=replay):
            result = runner.run_certified_historical_backtest(
                bundle_json="unused", signals=signals,
                decision_cutoff="2026-01-07T23:59:00+05:45",
                horizons=[next(iter(HORIZONS))], partitions=["out_of_sample"])
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0]["decision_date"], "2026-01-07")
        self.assertEqual(result["signals_excluded_after_cutoff"], 2)

    def test_future_cutoff_is_rejected_before_loading(self):
        with patch.object(runner.chc, "load_certified_ohlcv_bars") as load:
            result = runner.run_certified_historical_backtest(
                bundle_json="unused",
                signals=[{"decision_date": "2026-01-07"}],
                decision_cutoff="2999-01-01T00:00:00+00:00")
        self.assertEqual(result["status"], "BLOCKED_EXTERNAL")
        self.assertEqual(result["reasons"], ["decision_cutoff_future"])
        load.assert_not_called()


if __name__ == "__main__":
    unittest.main()
