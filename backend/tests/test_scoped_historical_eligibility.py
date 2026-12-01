import unittest
from datetime import date
from unittest.mock import patch

from app.scoped_historical_eligibility import review_scoped_history


def record(day):
    return {"session_date": day, "observation_status": "traded",
            "evidence_id": "fixture", "source_sha256": "a" * 64,
            "available_at": "2026-11-30T10:00:00Z", "rights_status": "approved",
            "adjustment_basis": "raw_unadjusted",
            "ohlcv": {"open": 100, "high": 101, "low": 99, "close": 100, "volume": 10}}


class ScopedEligibilityTests(unittest.TestCase):
    def review(self, records, **kwargs):
        calendar = kwargs.pop("calendar", {})
        return review_scoped_history(records, calendar=calendar, symbol="TEST",
            lifecycle=kwargs.pop("lifecycle", {"listing_date": "2023-01-01"}),
            available_as_of="2026-11-30T12:00:00Z",
            required_warmup_sessions=kwargs.pop("required_warmup_sessions", 0),
            minimum_sessions=1, **kwargs)

    def test_empty_calendar_blocks(self):
        result = self.review([])
        self.assertIn("no_verified_open_sessions", result["blockers"])
        self.assertIn("unresolved_calendar_dates", result["blockers"])
        self.assertFalse(result["training_allowed"])

    def test_old_records_excluded_future_records_block(self):
        result = self.review([record("2014-01-01"), record("2026-12-01")])
        self.assertEqual(result["archived_observation_dates"], ["2014-01-01"])
        self.assertIn("future_observations", result["blockers"])

    @patch("app.scoped_historical_eligibility.audit_scope")
    def test_warmup_is_before_window_not_after(self, audit):
        audit.return_value = {"audit_start": "2023-11-29", "scope_start": "2023-11-30",
            "scope_end": "2026-11-30", "groups": {"verified_open": ["2023-11-29", "2026-11-30"],
            "verified_closed": [], "unresolved": []}}
        result = self.review([record("2026-11-30")], required_warmup_sessions=1)
        self.assertIn("insufficient_pre_window_traded_warmup", result["blockers"])
        self.assertFalse(result["approved_backtest"])

    @patch("app.scoped_historical_eligibility.audit_scope")
    def test_recent_listing_does_not_invent_warmup(self, audit):
        audit.return_value = {"audit_start": "2023-11-29", "scope_start": "2023-11-30",
            "scope_end": "2026-11-30", "groups": {"verified_open": ["2023-11-29", "2026-11-30"],
            "verified_closed": [], "unresolved": []}}
        result = self.review([record("2026-11-30")], required_warmup_sessions=1,
                             lifecycle={"listing_date": "2026-11-30"})
        self.assertEqual(result["pre_window_traded_warmup_count"], 0)
        self.assertFalse(result["review_candidate"])

    @patch("app.scoped_historical_eligibility.audit_scope")
    def test_coverage_excludes_prelisting_and_warmup(self, audit):
        audit.return_value = {"audit_start": "2023-11-29", "scope_start": "2023-11-30",
            "scope_end": "2026-11-30", "groups": {"verified_open": [
                "2023-11-29", "2023-11-30", "2026-11-29", "2026-11-30"],
            "verified_closed": [], "unresolved": []}}
        result = self.review([record("2026-11-30")],
                             lifecycle={"listing_date": "2026-11-29"})
        self.assertEqual(result["in_window_expected_active_sessions"], 2)
        self.assertEqual(result["in_window_classified_active_sessions"], 1)
        self.assertEqual(result["in_window_classified_coverage"], 0.5)
        self.assertFalse(result["review_candidate"])
        self.assertFalse(result["training_allowed"])

    def test_empty_denominator_is_unknown(self):
        result = self.review([])
        self.assertIsNone(result["in_window_classified_coverage"])

    def test_bad_record_fails_closed(self):
        for value in (None, {}, "bad"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.review([value])

    def test_extended_window_not_operational_review(self):
        with self.assertRaises(ValueError):
            self.review([], years=None)
