import unittest
from datetime import date, timedelta

from app.historical_scope import audit_scope
from app.rolling_window_completeness import (
    audit_equity_window_completeness,
    audit_universe_window_completeness,
)

AS_OF = "2026-11-30T12:00:00+00:00"
END = date(2026, 11, 30)


def make_calendar(start, end):
    """Every calendar day verified_open with pre-cutoff verification."""
    cal = {}
    day = start
    while day <= end:
        cal[day] = {"status": "verified_open",
                    "verified_at_utc": "2026-11-29T00:00:00+00:00"}
        day += timedelta(days=1)
    return cal


class RollingWindowCompletenessTests(unittest.TestCase):
    def setUp(self):
        # Full daily coverage back past the 5y boundary so audit_scope
        # never sees unexplained expected sessions.
        self.cal = make_calendar(date(2019, 1, 1), END)
        self.lifecycle = {"listing_date": "2020-01-01"}

    def scope(self, years):
        return audit_scope(self.cal, available_as_of=AS_OF, years=years)

    def covered_between(self, start, end):
        days = set()
        day = start
        while day <= end:
            days.add(day.isoformat())
            day += timedelta(days=1)
        return days

    def test_scope_windows_distinct_boundaries(self):
        w3 = self.scope(3)
        w5 = self.scope(5)
        self.assertEqual(w3["scope_start"], "2023-11-30")
        self.assertEqual(w5["scope_start"], "2021-11-30")
        self.assertGreater(len(w5["groups"]["verified_open"]),
                           len(w3["groups"]["verified_open"]))
        self.assertFalse(w3["groups"]["unresolved"])
        self.assertFalse(w5["groups"]["unresolved"])

    def test_full_coverage_has_no_missing(self):
        w3 = self.scope(3)
        covered = self.covered_between(date(2023, 11, 30), END)
        result = audit_equity_window_completeness(
            symbol="TEST", lifecycle=self.lifecycle,
            windows={"operational": w3}, coverage={"TEST": covered})
        win = result["windows"]["operational"]
        self.assertEqual(win["missing_session_count"], 0)
        self.assertEqual(win["expected_active_sessions"], win["covered_sessions"])
        self.assertTrue(result["complete_in_all_windows"])
        self.assertFalse(result["training_allowed"])
        self.assertFalse(result["canonical_promotion_allowed"])
        self.assertFalse(result["admission_allowed"])

    def test_missing_session_listed_per_session(self):
        w3 = self.scope(3)
        covered = self.covered_between(date(2023, 11, 30), END)
        victim = sorted(covered)[10]
        covered.discard(victim)
        result = audit_equity_window_completeness(
            symbol="TEST", lifecycle=self.lifecycle,
            windows={"operational": w3}, coverage={"TEST": covered})
        win = result["windows"]["operational"]
        self.assertEqual(win["missing_sessions"], [victim])
        self.assertIn("operational:missing_session_coverage",
                      result["blockers"])
        self.assertFalse(result["complete_in_all_windows"])

    def test_suspended_sessions_are_explained_absences(self):
        susp_start, susp_end = date(2025, 1, 1), date(2025, 2, 1)
        lifecycle = dict(self.lifecycle, suspensions=[
            {"start": susp_start.isoformat(), "end": susp_end.isoformat()}])
        w3 = self.scope(3)
        covered = self.covered_between(date(2023, 11, 30), END)
        result = audit_equity_window_completeness(
            symbol="TEST", lifecycle=lifecycle,
            windows={"operational": w3}, coverage={"TEST": covered})
        win = result["windows"]["operational"]
        self.assertGreater(win["lifecycle_excluded_sessions"]["suspended"], 0)
        for d in self.covered_between(susp_start, susp_end):
            self.assertNotIn(d, win["missing_sessions"])
        self.assertEqual(win["missing_session_count"], 0)

    def test_pre_listing_sessions_not_expected(self):
        lifecycle = {"listing_date": "2026-06-01"}
        w5 = self.scope(5)
        result = audit_equity_window_completeness(
            symbol="TEST", lifecycle=lifecycle,
            windows={"research": w5}, coverage={"TEST": set()})
        win = result["windows"]["research"]
        self.assertGreater(win["lifecycle_excluded_sessions"]["not_listed"], 0)
        for d in win["missing_sessions"]:
            self.assertGreaterEqual(d, "2026-06-01")

    def test_both_windows_evaluated_independently(self):
        windows = {"operational": self.scope(3),
                   "research": self.scope(5)}
        covered = self.covered_between(date(2023, 11, 30), END)
        result = audit_equity_window_completeness(
            symbol="TEST", lifecycle=self.lifecycle, windows=windows,
            coverage={"TEST": covered})
        self.assertIn("operational", result["windows"])
        self.assertIn("research", result["windows"])
        # Research window reaches further back -> more missing sessions.
        self.assertGreater(
            result["windows"]["research"]["missing_session_count"],
            result["windows"]["operational"]["missing_session_count"])
        self.assertIn("research:missing_session_coverage",
                      result["blockers"])

    def test_unresolved_calendar_blocks_window(self):
        cal = dict(self.cal)
        cal[date(2026, 6, 1)] = {"status": "verified_open"}  # no verified_at
        w3 = audit_scope(cal, available_as_of=AS_OF, years=3)
        covered = self.covered_between(date(2023, 11, 30), END)
        result = audit_equity_window_completeness(
            symbol="TEST", lifecycle=self.lifecycle,
            windows={"operational": w3}, coverage={"TEST": covered})
        self.assertIn("operational:unresolved_calendar_dates_in_window",
                      result["blockers"])

    def test_universe_audit_preserves_per_equity_results(self):
        windows = {"operational": self.scope(3)}
        covered = self.covered_between(date(2023, 11, 30), END)
        equities = [("AAA", self.lifecycle), ("BBB", self.lifecycle)]
        result = audit_universe_window_completeness(
            equities=equities, windows=windows,
            coverage={"AAA": covered, "BBB": set()})
        self.assertEqual(result["equities"], 2)
        self.assertEqual(result["equities_with_blockers"], 1)
        blocked = [r for r in result["results"] if r["blockers"]]
        self.assertEqual(blocked[0]["symbol"], "BBB")
        self.assertFalse(result["training_allowed"])

    def test_invalid_inputs_fail_closed(self):
        w3 = self.scope(3)
        with self.assertRaises(ValueError):
            audit_equity_window_completeness(
                symbol="  ", lifecycle=self.lifecycle,
                windows={"operational": w3}, coverage={})
        with self.assertRaises(ValueError):
            audit_equity_window_completeness(
                symbol="TEST", lifecycle=self.lifecycle,
                windows={}, coverage={})
        with self.assertRaises(ValueError):
            audit_equity_window_completeness(
                symbol="TEST", lifecycle=self.lifecycle,
                windows={"operational": w3}, coverage={},
                minimum_coverage_ratio="1.5")


if __name__ == "__main__":
    unittest.main()
