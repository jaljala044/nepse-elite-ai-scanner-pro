import unittest
from datetime import date, timedelta
from app.smc_features import smc_features

class BrokenLiquidityTests(unittest.TestCase):
    def test_retired_levels_do_not_generate_sweeps(self):
        for side in ("high", "low"):
            with self.subTest(side=side):
                rows = [{"session_date": (date(2026,1,1)+timedelta(days=i)).isoformat(),
                         "open":100, "high":101, "low":99, "close":100} for i in range(12)]
                rows[4][side] = 110 if side == "high" else 90
                rows[7].update(open=100, high=112, low=99, close=111) if side == "high" else rows[7].update(open=100, high=101, low=88, close=89)
                rows[8].update(open=100, high=111, low=99, close=100) if side == "high" else rows[8].update(open=100, high=101, low=89, close=100)
                label = "buy_side_liquidity_sweep" if side == "high" else "sell_side_liquidity_sweep"
                self.assertFalse(any(e["event"] == label and e["session_date"] == rows[8]["session_date"] for e in smc_features(rows)["liquidity_sweeps"]))
