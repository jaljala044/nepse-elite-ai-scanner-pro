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


    def test_fvg_gap_through_retires_active_gap_without_overlap(self):
        for direction in ("bullish", "bearish"):
            with self.subTest(direction=direction):
                rows = [{"session_date": (date(2026,1,1)+timedelta(days=i)).isoformat(),
                         "open":100, "high":101, "low":99, "close":100} for i in range(15)]
                for i in range(9, 15):
                    rows[i].update(open=110, high=111, low=109, close=110)
                # Stay strictly outside the formed gap until the gap-through bar.
                rows[11].update(open=111, high=112, low=110, close=111)
                rows[12].update(open=95, high=96, low=94, close=95)
                rows[13].update(open=94, high=95, low=93, close=94)
                rows[14].update(open=93, high=94, low=92, close=93)
                if direction == "bearish":
                    for row in rows:
                        row.update(open=200-row["open"], high=200-row["low"],
                                   low=200-row["high"], close=200-row["close"])
                identity = rows[10]["session_date"]
                def gap(result):
                    return next(g for g in result["fvg"] if g["formed_session"] == identity
                                and g["direction"] == direction)
                before = smc_features(rows[:12])
                self.assertTrue(gap(before)["is_active_unmitigated"])
                self.assertIsNone(gap(before)["invalidated_session"])
                after = smc_features(rows)
                self.assertEqual(gap(after)["status"], "open")
                self.assertEqual(gap(after)["invalidated_session"], rows[12]["session_date"])
                self.assertFalse(gap(after)["is_active_unmitigated"])
                self.assertNotIn(gap(after), after["active_fvg"])
                self.assertIsNone(gap(before)["invalidated_session"])

    def test_fvg_boundary_touch_is_not_close_through_invalidation(self):
        for direction in ("bullish", "bearish"):
            with self.subTest(direction=direction):
                rows = [{"session_date": (date(2026,1,1)+timedelta(days=i)).isoformat(),
                         "open":100, "high":101, "low":99, "close":100} for i in range(13)]
                for i in range(9, 13):
                    rows[i].update(open=110, high=111, low=109, close=110)
                rows[12].update(open=105, high=106, low=101, close=101)
                if direction == "bearish":
                    for row in rows:
                        row.update(open=200-row["open"], high=200-row["low"],
                                   low=200-row["high"], close=200-row["close"])
                result = smc_features(rows)
                gap = next(g for g in result["fvg"] if g["formed_session"] == rows[10]["session_date"]
                           and g["direction"] == direction)
                self.assertEqual(gap["status"], "mitigated")
                self.assertIsNone(gap["invalidated_session"])
                self.assertFalse(gap["is_active_unmitigated"])


    def test_false_breakout_wick_rejection_distinct_from_close_break(self):
        for side in ("high", "low"):
            for outcome in ("wick_rejection", "equal_close", "close_break"):
                with self.subTest(side=side, outcome=outcome):
                    rows = [{"session_date": (date(2026,1,1)+timedelta(days=i)).isoformat(),
                             "open":100, "high":101, "low":99, "close":100} for i in range(12)]
                    rows[4][side] = 110 if side == "high" else 90
                    close = {"wick_rejection":109, "equal_close":110, "close_break":111}[outcome]
                    if side == "high":
                        rows[9].update(high=112, close=close)
                    else:
                        rows[9].update(low=88, close=200-close)
                    result = smc_features(rows[:10])
                    day = rows[9]["session_date"]
                    sweeps = [e for e in result["liquidity_sweeps"] if e["session_date"] == day]
                    breaks = [e for e in result["timeframes"]["daily"]["events"]
                              if e["session_date"] == day]
                    self.assertEqual(len(sweeps), int(outcome == "wick_rejection"))
                    self.assertEqual(len(breaks), int(outcome == "close_break"))
                    if sweeps:
                        self.assertEqual(sweeps[0]["status"], "candidate")
                    if breaks:
                        self.assertEqual(breaks[0]["event"], "bos")
