"""Synthetic regression fixtures; no historical performance claims."""
import unittest
from datetime import date, timedelta

from app.ema9_55_research import ema_series, observe_daily


def fixture(closes):
    start = date(2020, 1, 1)
    return [{"date": (start + timedelta(days=i)).isoformat(), "close": close}
            for i, close in enumerate(closes)]


def observe(rows, **kwargs):
    options = dict(as_of=rows[-1]["date"],
                   verified_sessions=[row["date"] for row in rows],
                   range_bound=True, near_support=True)
    options.update(kwargs)
    return observe_daily(rows, **options)


class EMAResearchTests(unittest.TestCase):
    def test_seed_and_recursive_step(self):
        self.assertEqual(ema_series([1, 2, 3, 4], 3), [None, None, 2, 3])

    def test_bullish_cross(self):
        rows = fixture([100] * 55 + [110])
        result = observe(rows)
        self.assertEqual(result["crossover_date"], rows[-1]["date"])
        self.assertEqual(result["ema9"], 102)
        self.assertAlmostEqual(result["ema55"], 100 + 10 / 28)
        self.assertTrue(result["known_conditions_met"])
        self.assertEqual(result["action"], "NO TRADE")
        self.assertIsNone(result["probability"])
        self.assertFalse(result["production_eligible"])
        self.assertFalse(result["signals_enabled"])

    def test_no_cross_on_flat_history(self):
        self.assertFalse(observe(fixture([100] * 60))["known_conditions_met"])

    def test_preexisting_above_not_observed_cross(self):
        result = observe(fixture(list(range(1, 61))))
        self.assertTrue(result["above"])
        self.assertIsNone(result["crossover_date"])

    def test_cross_invalidated(self):
        rows = fixture([100] * 55 + [110, 50])
        self.assertIsNone(observe(rows)["crossover_date"])

    def test_context_unknown(self):
        result = observe(fixture([100] * 55 + [110]), near_support=None)
        self.assertFalse(result["context_complete"])
        self.assertFalse(result["known_conditions_met"])

    def test_context_false_and_truthy_string(self):
        rows = fixture([100] * 55 + [110])
        for value in (False, "true", 1):
            with self.subTest(value=value):
                self.assertFalse(observe(rows, range_bound=value)["known_conditions_met"])

    def test_future_rows_do_not_change_result(self):
        rows = fixture([100] * 55 + [110, 50])
        prefix = rows[:-1]
        self.assertEqual(observe(prefix), observe(rows, as_of=prefix[-1]["date"]))

    def test_insufficient_warmup(self):
        self.assertEqual(observe(fixture([100] * 55))["reason"],
                         "insufficient_ema_warmup")

    def test_duplicate_rows(self):
        rows = fixture([100] * 56)
        self.assertEqual(observe(rows + [rows[-1]])["reason"], "invalid_input")

    def test_missing_calendar(self):
        self.assertEqual(observe(fixture([100] * 56), verified_sessions=None)["reason"],
                         "missing_verified_calendar")

    def test_missing_session(self):
        rows = fixture([100] * 57)
        self.assertEqual(observe(rows[:20] + rows[21:],
                                 verified_sessions=[r["date"] for r in rows])["reason"],
                         "incomplete_or_mismatched_calendar")

    def test_invalid_close(self):
        for value in (0, -1, float("nan"), float("inf"), True, "100"):
            with self.subTest(value=value):
                self.assertEqual(observe(fixture([100] * 55 + [value]))["reason"],
                                 "invalid_input")

    def test_duplicate_calendar(self):
        rows = fixture([100] * 56)
        self.assertEqual(observe(rows, verified_sessions=[r["date"] for r in rows]
                                 + [rows[-1]["date"]])["reason"], "invalid_input")


if __name__ == "__main__":
    unittest.main()
