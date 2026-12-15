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


    def test_candidate_invalidates_only_after_strict_subsequent_close(self):
        for side in ("high", "low"):
            with self.subTest(side=side):
                rows = [{"session_date": (date(2026,1,1)+timedelta(days=i)).isoformat(),
                         "open":100, "high":101, "low":99, "close":100} for i in range(14)]
                level = 110 if side == "high" else 90
                rows[4][side] = level
                rows[9][side] = 111 if side == "high" else 89
                rows[10].update(close=level, high=level if side == "high" else 101,
                                low=99 if side == "high" else level)
                rows[11].update(close=111 if side == "high" else 89,
                                high=112 if side == "high" else 101,
                                low=99 if side == "high" else 88)
                label = "buy_side_liquidity_sweep" if side == "high" else "sell_side_liquidity_sweep"
                def original(result, key):
                    return [e for e in result[key] if e["event"] == label
                            and e["session_date"] == rows[9]["session_date"]]
                prefix = smc_features(rows[:10])
                self.assertEqual(len(original(prefix, "liquidity_sweeps")), 1)
                self.assertEqual(original(prefix, "liquidity_sweeps")[0]["status"], "candidate")
                self.assertIsNone(original(prefix, "liquidity_sweeps")[0]["invalidated_session"])
                equal = smc_features(rows[:11])
                self.assertEqual(len(original(equal, "active_liquidity_sweeps")), 1)
                result = smc_features(rows)
                event = original(result, "liquidity_sweeps")[0]
                self.assertEqual(event["status"], "invalidated")
                self.assertEqual(event["invalidated_session"], rows[11]["session_date"])
                self.assertEqual(event["invalidation_reason"], event["invalidation"])
                self.assertEqual(original(result, "active_liquidity_sweeps"), [])
                self.assertEqual(event["level"], level)
                self.assertEqual(original(prefix, "liquidity_sweeps")[0]["status"], "candidate")

    def test_insufficient_history_has_no_active_sweeps(self):
        result = smc_features([])
        self.assertEqual(result["active_liquidity_sweeps"], [])
        self.assertEqual(result["liquidity_sweeps"], [])


    def test_structure_break_emitted_once_per_pivot_in_both_directions(self):
        for side in ("high", "low"):
            with self.subTest(side=side):
                rows = [{"session_date": (date(2026,1,1)+timedelta(days=i)).isoformat(),
                         "open":100, "high":101, "low":99, "close":100} for i in range(14)]
                rows[4][side] = 110 if side == "high" else 90
                for i in (7, 9):
                    rows[i].update(close=111 if side == "high" else 89,
                                   high=112 if side == "high" else 101,
                                   low=99 if side == "high" else 88)
                direction = "bullish" if side == "high" else "bearish"
                events = smc_features(rows)["timeframes"]["daily"]["events"]
                matching = [e for e in events if e["direction"] == direction
                            and e["pivot_session"] == rows[4]["session_date"]]
                self.assertEqual(len(matching), 1)
                self.assertEqual(matching[0]["session_date"], rows[7]["session_date"])
                self.assertEqual(matching[0]["event"], "bos")


    def test_dealing_range_is_withheld_after_either_boundary_breaks(self):
        for side in ("high", "low"):
            with self.subTest(side=side):
                rows = [{"session_date": (date(2026,1,1)+timedelta(days=i)).isoformat(),
                         "open":100, "high":101, "low":99, "close":100} for i in range(13)]
                rows[3]["high"] = 110
                rows[5]["low"] = 90
                before = smc_features(rows[:10])["premium_discount"]
                self.assertIsNotNone(before)
                self.assertEqual((before["low"], before["high"]), (90, 110))
                rows[10].update(close=111 if side == "high" else 89,
                                high=112 if side == "high" else 101,
                                low=99 if side == "high" else 88)
                self.assertIsNone(smc_features(rows[:11])["premium_discount"])
                self.assertIsNone(smc_features(rows[:12])["premium_discount"])
