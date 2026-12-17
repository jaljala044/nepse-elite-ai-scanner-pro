"""Synthetic-only tests for the independent daily EMA9/55 reference."""
import unittest
from datetime import date, timedelta

from app.ema9_55_research import (
    ema_series, observe_daily, qualify_next_session_entry, evaluate_exit_condition,
)


def fixture(closes):
    start = date(2020, 1, 1)
    return [
        {"date": (start + timedelta(days=i)).isoformat(), "close": close}
        for i, close in enumerate(closes)
    ]


def sessions(rows, extra=1):
    start = date.fromisoformat(rows[0]["date"])
    return [
        (start + timedelta(days=i)).isoformat()
        for i in range(len(rows) + extra)
    ]


def observe(rows, **kwargs):
    options = dict(
        as_of=rows[-1]["date"],
        verified_sessions=sessions(rows),
        range_bound=True,
        not_near_resistance=True,
        support_reference_price=108.0,
        latest_candle_complete=True,
    )
    options.update(kwargs)
    return observe_daily(rows, **options)


class EMAResearchTests(unittest.TestCase):
    def test_seed_and_recursive_step(self):
        self.assertEqual(ema_series([1, 2, 3, 4], 3), [None, None, 2, 3])

    def test_bullish_cross_confirmation_and_next_session(self):
        rows = fixture([100] * 55 + [110, 111])
        result = observe(rows)
        self.assertEqual(result["crossover_date"], rows[-2]["date"])
        self.assertEqual(result["confirmation_date"], rows[-1]["date"])
        self.assertEqual(result["next_entry_session"], sessions(rows)[-1])
        self.assertTrue(result["above"])
        self.assertTrue(result["support_aligned"])
        self.assertTrue(result["known_conditions_met"])
        self.assertEqual(result["action"], "NO TRADE")
        self.assertIsNone(result["probability"])
        self.assertIsNone(result["entry_price"])
        self.assertEqual(result["exit_rules_status"], "FIRST_RESISTANCE_OR_TRAILING_STOP_OR_COMPLETED_CLOSE_BELOW_EMA9")
        self.assertEqual(result["stop_target_status"], "NOT_REQUIRED_BY_BASELINE")
        self.assertEqual(result["reason"], "research_conditions_met")

    def test_support_distance_exactly_three_percent_is_included(self):
        rows = fixture([100] * 55 + [103, 103])
        result = observe(rows, support_reference_price=100)
        self.assertAlmostEqual(result["support_distance_pct"], 3.0)
        self.assertTrue(result["support_aligned"])
        self.assertTrue(result["known_conditions_met"])

    def test_support_distance_above_three_percent_is_rejected(self):
        rows = fixture([100] * 55 + [103, 103.01])
        result = observe(rows, support_reference_price=100)
        self.assertGreater(result["support_distance_pct"], 3.0)
        self.assertFalse(result["support_aligned"])
        self.assertFalse(result["known_conditions_met"])
        self.assertEqual(result["reason"], "support_broken_or_distance_exceeds_3_percent")

    def test_price_below_confirmed_support_is_rejected(self):
        rows = fixture([100] * 55 + [110, 111])
        result = observe(rows, support_reference_price=112)
        self.assertLess(result["support_distance_pct"], 0)
        self.assertFalse(result["support_aligned"])

    def test_support_must_be_a_positive_numeric_reference(self):
        rows = fixture([100] * 55 + [110, 111])
        for value in (None, 0, -1, True, "108", float("nan"), float("inf"), 10**400):
            with self.subTest(value=value):
                result = observe(rows, support_reference_price=value)
                self.assertFalse(result["support_aligned"])
                self.assertEqual(result["reason"], "owner_confirmed_support_reference_missing")
                self.assertIsNone(result["support_reference_price"])
                self.assertIsNone(result["support_distance_pct"])
                self.assertFalse(result["known_conditions_met"])
                self.assertFalse(result["production_eligible"])

    def test_finite_inputs_cannot_emit_nonfinite_support_distance(self):
        rows = fixture([100] * 55 + [110, 111])
        result = observe(rows, support_reference_price=5e-324)
        self.assertEqual(result["reason"], "nonfinite_support_distance")
        self.assertIsNone(result["support_distance_pct"])
        self.assertFalse(result["known_conditions_met"])
        self.assertEqual(result["action"], "NO TRADE")

    def test_range_bound_context_must_be_explicit_true(self):
        rows = fixture([100] * 55 + [110, 111])
        for value in (False, None, "true", 1):
            with self.subTest(value=value):
                result = observe(rows, range_bound=value)
                self.assertFalse(result["known_conditions_met"])

    def test_resistance_context_must_be_explicit_true(self):
        rows = fixture([100] * 55 + [110, 111])
        result = observe(rows, not_near_resistance=False)
        self.assertFalse(result["known_conditions_met"])
        self.assertEqual(result["reason"], "resistance_context_not_confirmed")

    def test_latest_candle_must_be_complete(self):
        rows = fixture([100] * 55 + [110, 111])
        result = observe(rows, latest_candle_complete=False)
        self.assertIsNone(result["confirmation_date"])
        self.assertFalse(result["known_conditions_met"])

    def test_close_must_be_above_ema9_on_confirmation_candle(self):
        rows = fixture([100] * 55 + [110, 101])
        result = observe(rows)
        self.assertTrue(result["above"])
        self.assertIsNone(result["confirmation_date"])
        self.assertFalse(result["known_conditions_met"])

    def test_latest_close_must_be_after_crossover(self):
        rows = fixture([100] * 55 + [110])
        result = observe(rows)
        self.assertEqual(result["crossover_date"], rows[-1]["date"])
        self.assertIsNone(result["confirmation_date"])

    def test_no_cross_on_flat_history(self):
        result = observe(fixture([100] * 60))
        self.assertIsNone(result["crossover_date"])
        self.assertFalse(result["known_conditions_met"])

    def test_preexisting_above_without_observed_cross(self):
        result = observe(fixture(list(range(1, 62))))
        self.assertTrue(result["above"])
        self.assertIsNone(result["crossover_date"])

    def test_cross_invalidated_by_later_ema9_below_ema55(self):
        result = observe(fixture([100] * 55 + [110, 50]))
        self.assertIsNone(result["crossover_date"])
        self.assertFalse(result["known_conditions_met"])

    def test_future_rows_do_not_change_cutoff_result(self):
        rows = fixture([100] * 55 + [110, 111])
        cutoff = rows[-1]["date"]
        baseline = observe(rows)
        future_day = (date.fromisoformat(cutoff) + timedelta(days=1)).isoformat()
        extended = rows + [{"date": future_day, "close": 999}]
        calendar = sessions(rows, extra=2)
        changed = observe_daily(
            extended,
            as_of=cutoff,
            verified_sessions=calendar,
            range_bound=True,
            not_near_resistance=True,
            support_reference_price=108.0,
            latest_candle_complete=True,
        )
        self.assertEqual(baseline, changed)

    def test_insufficient_warmup(self):
        rows = fixture([100] * 55)
        self.assertEqual(observe(rows)["reason"], "insufficient_ema_warmup")

    def test_duplicate_rows_rejected(self):
        rows = fixture([100] * 56)
        self.assertEqual(observe(rows + [rows[-1]])["reason"], "invalid_input")

    def test_missing_calendar_rejected(self):
        rows = fixture([100] * 56)
        self.assertEqual(
            observe(rows, verified_sessions=None)["reason"],
            "missing_verified_calendar",
        )

    def test_missing_session_rejected(self):
        rows = fixture([100] * 57)
        incomplete = rows[:20] + rows[21:]
        result = observe(
            incomplete,
            verified_sessions=[row["date"] for row in rows] + [sessions(rows)[-1]],
        )
        self.assertEqual(result["reason"], "incomplete_or_mismatched_calendar")

    def test_duplicate_calendar_rejected(self):
        rows = fixture([100] * 56)
        calendar = sessions(rows)
        calendar.append(calendar[-1])
        self.assertEqual(
            observe(rows, verified_sessions=calendar)["reason"], "invalid_input"
        )

    def test_next_verified_session_required(self):
        rows = fixture([100] * 55 + [110, 111])
        result = observe(rows, verified_sessions=[row["date"] for row in rows])
        self.assertIsNone(result["next_entry_session"])
        self.assertFalse(result["known_conditions_met"])
        self.assertEqual(result["reason"], "next_verified_session_unavailable")

    def test_invalid_close_rejected(self):
        for value in (0, -1, float("nan"), float("inf"), True, "100"):
            with self.subTest(value=value):
                rows = fixture([100] * 55 + [value])
                self.assertEqual(observe(rows)["reason"], "invalid_input")

    def test_invalid_period_rejected(self):
        for period in (0, -1, True, 1.5):
            with self.subTest(period=period):
                with self.assertRaises(ValueError):
                    ema_series([1, 2, 3], period)


class NextSessionEntryTests(unittest.TestCase):
    def setUp(self):
        self.rows = fixture([100] * 55 + [110, 111])
        self.observation = observe(self.rows)
        self.next_session = sessions(self.rows)[-1]

    def test_entry_records_next_session_open_without_extra_filters(self):
        result = qualify_next_session_entry(
            observation=self.observation,
            next_session_date=self.next_session,
            next_session_open=112.0,
        )
        self.assertEqual(result["reason"], "next_session_open_recorded_research_only")
        self.assertEqual(result["entry_session"], self.next_session)
        self.assertEqual(result["entry_price"], 112.0)
        self.assertEqual(result["entry_price_status"], "OBSERVED_NEXT_SESSION_OPEN")
        self.assertEqual(result["action"], "NO TRADE")
        self.assertFalse(result["production_eligible"])
        self.assertFalse(result["signals_enabled"])

    def test_missing_open_does_not_invent_an_entry_price(self):
        result = qualify_next_session_entry(
            observation=self.observation, next_session_date=self.next_session,
        )
        self.assertIsNone(result["entry_price"])
        self.assertEqual(result["reason"], "next_session_open_unavailable")
        self.assertEqual(result["action"], "NO TRADE")

    def test_next_session_date_must_match_verified_calendar(self):
        result = qualify_next_session_entry(
            observation=self.observation,
            next_session_date="2099-01-01",
            next_session_open=112.0,
        )
        self.assertEqual(result["reason"], "next_session_date_mismatch")
        self.assertIsNone(result["entry_price"])

    def test_core_setup_must_be_met_before_recording_next_open(self):
        incomplete = {**self.observation, "known_conditions_met": False}
        result = qualify_next_session_entry(
            observation=incomplete,
            next_session_date=self.next_session,
            next_session_open=112.0,
        )
        self.assertEqual(result["reason"], "daily_setup_conditions_not_met")
        self.assertIsNone(result["entry_price"])


class OriginalExitRuleTests(unittest.TestCase):
    def test_first_resistance_is_an_exit_trigger_without_daily_close(self):
        incomplete = {"latest_candle_complete": False}
        result = evaluate_exit_condition(incomplete, first_resistance_reached=True)
        self.assertTrue(result["exit_triggered"])
        self.assertEqual(result["exit_triggers"], ["first_resistance_reached"])
        self.assertEqual(result["action"], "NO TRADE")

    def test_trailing_stop_hit_is_an_exit_trigger(self):
        incomplete = {"latest_candle_complete": False}
        result = evaluate_exit_condition(incomplete, trailing_stop_hit=True)
        self.assertTrue(result["exit_triggered"])
        self.assertEqual(result["exit_triggers"], ["trailing_stop_hit"])

    def test_completed_close_below_ema9_is_an_exit_trigger(self):
        observation = {
            "latest_candle_complete": True,
            "last_close": 105.0,
            "ema9": 106.0,
            "ema55": 100.0,
        }
        result = evaluate_exit_condition(observation)
        self.assertTrue(result["exit_triggered"])
        self.assertTrue(result["close_below_ema9"])
        self.assertEqual(result["exit_triggers"], ["completed_close_below_ema9"])

    def test_no_exit_when_close_above_ema9_and_no_manual_exit_trigger(self):
        observation = {
            "latest_candle_complete": True,
            "last_close": 107.0,
            "ema9": 106.0,
            "ema55": 100.0,
        }
        result = evaluate_exit_condition(observation)
        self.assertFalse(result["exit_triggered"])
        self.assertEqual(result["reason"], "exit_condition_not_met")

    def test_incomplete_daily_close_does_not_trigger_ema9_exit(self):
        observation = {
            "latest_candle_complete": False,
            "last_close": 100.0,
            "ema9": 106.0,
            "ema55": 95.0,
        }
        result = evaluate_exit_condition(observation)
        self.assertFalse(result["exit_triggered"])
        self.assertEqual(result["reason"], "daily_close_not_complete")

    def test_all_original_exit_triggers_are_reported_together(self):
        observation = {
            "latest_candle_complete": True,
            "last_close": 105.0,
            "ema9": 106.0,
            "ema55": 100.0,
        }
        result = evaluate_exit_condition(
            observation, first_resistance_reached=True, trailing_stop_hit=True,
        )
        self.assertEqual(
            result["exit_triggers"],
            ["first_resistance_reached", "trailing_stop_hit", "completed_close_below_ema9"],
        )
        self.assertTrue(result["exit_triggered"])


if __name__ == "__main__":
    unittest.main()
