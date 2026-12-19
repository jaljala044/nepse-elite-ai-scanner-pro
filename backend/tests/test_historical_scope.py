import unittest
from datetime import date

from app.historical_scope import audit_scope, audit_historical_windows, rolling_start


def row(status, verified="2026-11-01T00:00:00Z"):
    return {"status": status, "verified_at_utc": verified}


class HistoricalScopeTests(unittest.TestCase):
    def test_anniversary_and_leap_day(self):
        self.assertEqual(rolling_start(date(2024, 2, 29), 3), date(2021, 2, 28))
        self.assertEqual(rolling_start(date(2024, 2, 29), 5), date(2019, 2, 28))

    def test_cutoff_exchange_local(self):
        report = audit_scope({}, available_as_of="2026-11-29T20:00:00Z", years=3)
        self.assertEqual(report["scope_end"], "2026-11-30")
        self.assertEqual(report["scope_start"], "2023-11-30")

    def test_archival_rows_do_not_enter_recent_windows(self):
        cutoff = "2026-11-30T12:00:00Z"
        a = audit_historical_windows({}, available_as_of=cutoff)
        b = audit_historical_windows({date(2014, 1, 1): row("project_accepted_open")},
                                     available_as_of=cutoff)
        self.assertEqual(a, b)

    def test_early_rolling_window_reports_only_retained_dates(self):
        report = audit_scope({
            date(2014, 12, 31): row("verified_open", "2014-12-31T00:00:00Z"),
            date(2015, 1, 1): row("verified_open", "2015-01-01T00:00:00Z"),
        }, available_as_of="2015-01-01T06:00:00Z", years=3)
        self.assertEqual(report["requested_scope_start"], "2012-01-01")
        self.assertEqual(report["scope_start"], "2015-01-01")
        self.assertEqual(report["groups"]["verified_open"], ["2015-01-01"])
        with self.assertRaisesRegex(ValueError, "invalid warmup boundary"):
            audit_scope({}, available_as_of="2018-01-02T06:00:00Z", years=3,
                        warmup_start=date(2014, 12, 31))

    def test_boundaries_and_future(self):
        report = audit_scope({
            date(2023, 11, 29): row("project_accepted_open"),
            date(2023, 11, 30): row("project_accepted_open"),
            date(2026, 11, 30): row("verified_open"),
            date(2026, 12, 1): row("verified_open"),
        }, available_as_of="2026-11-30T12:00:00Z", years=3)
        self.assertIn("2023-11-30", report["groups"]["unresolved"])
        self.assertNotIn("2023-11-29", report["groups"]["unresolved"])
        self.assertEqual(report["groups"]["verified_open"], ["2026-11-30"])
        self.assertFalse(report["training_allowed"])

    def test_future_verification_for_open_and_closed(self):
        report = audit_scope({
            date(2026, 11, 27): row("verified_open", "2026-12-01T00:00:00Z"),
            date(2026, 11, 30): row("verified_closed", "2026-12-01T00:00:00Z"),
        }, available_as_of="2026-11-30T12:00:00Z", years=3)
        for day in ("2026-11-27", "2026-11-30"):
            self.assertEqual(report["unresolved_reasons"][day], "verification_missing_or_after_cutoff")

    def test_warmup_does_not_hide_earlier_gap(self):
        report = audit_scope({date(2023, 11, 29): row("project_accepted_open")},
                             available_as_of="2026-11-30T12:00:00Z", years=3,
                             warmup_start=date(2023, 11, 29))
        self.assertIn("2023-11-29", report["groups"]["unresolved"])
        self.assertFalse(report["warmup_sufficiency_claimed"])

    def test_missing_dates_not_inferred_as_verified(self):
        report = audit_scope({}, available_as_of="2026-11-30T12:00:00Z", years=3)
        self.assertIn("2026-11-30", report["groups"]["unresolved"])
        self.assertIn("2026-11-29", report["groups"]["schedule_only_non_session"])
        self.assertFalse(report["groups"]["verified_closed"])
        self.assertFalse(report["calendar_certification_claimed"])

    def test_invalid_inputs(self):
        with self.assertRaises(ValueError):
            audit_scope({}, available_as_of="2026-11-30", years=3)
        with self.assertRaises(ValueError):
            audit_scope({}, available_as_of="2026-11-30T12:00:00Z", years=2)
        with self.assertRaises(ValueError):
            audit_scope({}, available_as_of="2026-11-30T12:00:00Z", years=3,
                        warmup_start=date(2026, 1, 1))


    def test_file_audit_binds_hash_and_rejects_invalid_calendar(self):
        import hashlib
        import tempfile
        from pathlib import Path
        from app.historical_scope import audit_calendar_file
        from app.session_calendar import CALENDAR_FIELDS

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "calendar.csv"
            path.write_text(",".join(CALENDAR_FIELDS) + "\n"
                            "2026-11-27,project_accepted_open,archive,https://example.org,,,,,baseline,\n",
                            encoding="utf-8")
            result = audit_calendar_file(path, available_as_of="2026-11-30T12:00:00Z")
            self.assertEqual(result["calendar_sha256"], hashlib.sha256(path.read_bytes()).hexdigest())
            self.assertIn("2026-11-27", result["windows"]["operational"]["groups"]["unresolved"])
            self.assertFalse(result["training_allowed"])
            path.write_text("invalid\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                audit_calendar_file(path, available_as_of="2026-11-30T12:00:00Z")
