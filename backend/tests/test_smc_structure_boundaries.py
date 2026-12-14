import unittest
from datetime import date, timedelta

from app.smc_features import smc_features


def flat_bars(count=12):
    start = date(2026, 1, 1)
    return [
        {"session_date": (start + timedelta(days=i)).isoformat(),
         "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0}
        for i in range(count)
    ]


def confirmed_high_bars(count=12):
    rows = flat_bars(count)
    rows[4].update(open=100, high=110, low=99, close=100)
    return rows


def bullish_gap_bars(count=12):
    rows = flat_bars(count)
    rows[0].update(open=100, high=100, low=99, close=100)
    rows[2].update(open=103, high=104, low=102, close=103)
    for i in range(3, count):
        rows[i].update(open=104, high=105, low=103, close=104)
    return rows


class SMCStructureBoundaryTests(unittest.TestCase):
    def test_boolean_ohlc_is_rejected(self):
        rows = flat_bars()
        rows[-1]["close"] = True
        with self.assertRaisesRegex(ValueError, "boolean OHLC values are invalid"):
            smc_features(rows)

    def test_pivot_is_confirmed_exactly_after_two_right_hand_bars(self):
        rows = confirmed_high_bars()
        result = smc_features(rows)
        pivot = result["timeframes"]["daily"]["latest_confirmed_swing_high"]
        self.assertEqual(pivot["pivot_session"], rows[4]["session_date"])
        self.assertEqual(pivot["confirmed_session"], rows[6]["session_date"])

    def test_pivot_without_two_right_hand_bars_is_not_exposed(self):
        rows = flat_bars(10)
        rows[8].update(open=100, high=120, low=99, close=100)
        result = smc_features(rows)
        self.assertIsNone(result["timeframes"]["daily"]["latest_confirmed_swing_high"])

    def test_wick_through_without_close_does_not_create_bos(self):
        rows = confirmed_high_bars()
        rows[7].update(open=109.5, high=111, low=108.5, close=109)
        result = smc_features(rows)
        self.assertFalse(any(event["event"] in {"bos", "choch"}
                             for event in result["timeframes"]["daily"]["events"]))

    def test_close_through_confirmed_swing_creates_bos_on_confirmation_bar(self):
        rows = confirmed_high_bars()
        rows[7].update(open=109.5, high=112, low=109, close=111)
        result = smc_features(rows)
        events = result["timeframes"]["daily"]["events"]
        bos = next(event for event in events if event["event"] == "bos")
        self.assertEqual(bos["session_date"], rows[7]["session_date"])
        self.assertEqual(bos["level"], 110)

    def test_fvg_requires_strict_inequality_at_gap_boundary(self):
        rows = flat_bars()
        rows[0].update(open=100, high=100, low=99, close=100)
        rows[2].update(open=100, high=101, low=100, close=100)
        result = smc_features(rows)
        self.assertFalse(any(gap["formed_session"] == rows[2]["session_date"]
                             for gap in result["fvg"]))

    def test_fvg_formation_bar_does_not_self_mitigate(self):
        rows = bullish_gap_bars()
        result = smc_features(rows)
        gap = next(g for g in result["fvg"] if g["formed_session"] == rows[2]["session_date"])
        self.assertEqual((gap["lower"], gap["upper"]), (100, 102))
        self.assertEqual(gap["status"], "open")

    def test_later_range_overlap_mitigates_existing_fvg(self):
        rows = bullish_gap_bars()
        rows[5].update(open=103, high=104, low=101, close=103)
        result = smc_features(rows)
        gap = next(g for g in result["fvg"] if g["formed_session"] == rows[2]["session_date"])
        self.assertEqual(gap["status"], "mitigated")

    def test_buy_side_sweep_requires_wick_above_and_close_rejection(self):
        rows = confirmed_high_bars()
        rows[7].update(open=109.5, high=111, low=108.5, close=109)
        result = smc_features(rows)
        sweeps = [x for x in result["liquidity_sweeps"]
                  if x["event"] == "buy_side_liquidity_sweep"
                  and x["session_date"] == rows[7]["session_date"]]
        self.assertEqual(len(sweeps), 1)
        self.assertEqual(sweeps[0]["level"], 110)

    def test_dealing_range_labels_premium_discount_and_equilibrium(self):
        def with_close(close):
            rows = confirmed_high_bars()
            rows[8].update(open=95, high=105, low=90, close=100)
            rows[9].update(open=100, high=105, low=96, close=100)
            rows[10].update(open=100, high=104, low=96, close=100)
            rows[11].update(open=close, high=close + 1, low=close - 1, close=close)
            return smc_features(rows)["premium_discount"]["close_location"]
        self.assertEqual(with_close(105), "premium")
        self.assertEqual(with_close(95), "discount")
        self.assertEqual(with_close(100), "equilibrium")


if __name__ == "__main__":
    unittest.main()
