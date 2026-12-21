import unittest
from datetime import datetime, timezone

from scripts.staging_freshness import completed_session_freshness


class CompletedSessionFreshnessTests(unittest.TestCase):
    def test_future_only_calendar_keeps_stale_unknown(self):
        now = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
        result = completed_session_freshness(
            ["2099-01-01"], now=now, data_as_of="2099-01-01")
        self.assertIsNone(result["expected_session"])
        self.assertIsNone(result["stale"])
        self.assertFalse(result["session_in_progress"])

    def test_today_in_progress_is_not_a_completed_comparison(self):
        # 09:00 UTC = 14:45 Nepal time, before the 15:30 buffer.
        now = datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc)
        result = completed_session_freshness(
            ["2026-12-20", "2026-12-21"],
            now=now, data_as_of="2026-12-21")
        self.assertEqual(result["expected_session"], "2026-12-20")
        self.assertTrue(result["session_in_progress"])
        self.assertFalse(result["stale"])

    def test_completed_prior_session_is_used(self):
        now = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
        result = completed_session_freshness(
            ["2026-12-18", "2026-12-21"],
            now=now, data_as_of="2026-12-18")
        self.assertEqual(result["expected_session"], "2026-12-18")
        self.assertFalse(result["stale"])

    def test_no_data_as_of_keeps_stale_unknown(self):
        now = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
        result = completed_session_freshness(
            ["2026-12-18"], now=now, data_as_of=None)
        self.assertEqual(result["expected_session"], "2026-12-18")
        self.assertIsNone(result["stale"])

    def test_malformed_calendar_date_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "calendar_session_invalid"):
            completed_session_freshness(
                ["not-a-date"],
                now=datetime(2026, 12, 21, tzinfo=timezone.utc),
                data_as_of="2026-12-21")


if __name__ == "__main__":
    unittest.main()
