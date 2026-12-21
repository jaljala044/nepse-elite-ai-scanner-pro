"""Synthetic robustness stress geometry and execution tests."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import backtest_robustness as br  # noqa: E402


def _bars(n=12):
    return [{"date": f"2026-01-{i+1:02d}", "open": 100.0+i,
             "high": 102.0+i, "low": 99.0+i, "close": 101.0+i,
             "volume": 1000.0} for i in range(n)]


class BacktestRobustnessStressTests(unittest.TestCase):
    def test_close_stress_keeps_each_close_inside_ohlc_bounds(self):
        for scenario in ("market_correction", "sideways_market",
                         "distribution_regime", "consecutive_losses",
                         "sustained_uptrend", "sharp_correction",
                         "false_breakout", "price_gap"):
            with self.subTest(scenario=scenario):
                rows = br.stress_bars(_bars(), scenario)
                for row in rows:
                    self.assertLessEqual(row["low"],
                                         min(row["open"], row["close"]))
                    self.assertGreaterEqual(row["high"],
                                            max(row["open"], row["close"]))

    def test_extended_suspension_removes_non_executable_returns(self):
        baseline = br.simulate_returns(_bars())
        stressed = br.stress_bars(_bars(), "extended_suspension")
        halted = br.simulate_returns(stressed)
        self.assertLess(len(halted), len(baseline))
        self.assertTrue(any(row.get("suspended") for row in stressed))
        self.assertTrue(any(row.get("volume") == 0 for row in stressed))


if __name__ == "__main__":
    unittest.main()
