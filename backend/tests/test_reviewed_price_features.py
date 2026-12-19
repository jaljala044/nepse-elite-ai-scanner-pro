"""Regression tests for the signed-history research feature boundary."""
import unittest
from copy import deepcopy
from unittest.mock import patch

from app.reviewed_price_features import reviewed_price_features


class ReviewedPriceFeaturesTests(unittest.TestCase):
    def setUp(self):
        self.row = {
            "symbol": "NABIL", "security_id": "123",
            "session_date": "2026-12-13",
            "available_at": "2026-12-13T10:00:00Z",
            "completed": True,
            "open": 500, "high": 510, "low": 490, "close": 505, "volume": 1000,
        }
        self.record = {"available_at": "2026-12-14T09:00:00Z", "history": [self.row], "reviewed_sessions": ["2026-12-13"]}

    def evaluate(self, record=None, latest_verified_session="2026-12-13",
                 verified_sessions={"2026-12-13"}, unresolved_open_sessions=None):
        return reviewed_price_features(
            self.record if record is None else record,
            symbol="NABIL", security_id="123", cutoff="2026-12-14T10:00:00Z",
            latest_verified_session=latest_verified_session,
            verified_sessions=verified_sessions,
            unresolved_open_sessions=unresolved_open_sessions,
        )

    def test_rejects_invalid_rows_before_feature_computation(self):
        cases = [
            ("symbol", "NICA", "history_identity_mismatch"),
            ("security_id", 123, "history_identity_mismatch"),
            ("available_at", "2026-12-12T10:00:00Z", "history_available_before_session"),
            ("available_at", "2026-12-15T10:00:00Z", "future_history_row"),
            ("completed", False, "incomplete_candle"),
            ("close", float("inf"), "invalid_numeric_field"),
            ("volume", True, "invalid_numeric_field"),
            ("volume", -1, "invalid_numeric_field"),
            ("high", 480, "invalid_ohlc"),
            ("high", "99.99999999999999999", "invalid_ohlc"),
            ("volume", "100.00000000000000001", "invalid_numeric_field"),
        ]
        for key, value, error in cases:
            with self.subTest(key=key, value=value):
                record = deepcopy(self.record)
                record["history"][0][key] = value
                with self.assertRaisesRegex(ValueError, error):
                    self.evaluate(record)

    def test_decimal_ohlc_boundary_rejects_high_that_float_rounds_to_close(self):
        record = deepcopy(self.record)
        row = record["history"][0]
        row.update({
            "open": "99",
            "high": "100",
            "low": "98",
            "close": "100.00000000000000001",
        })
        self.assertEqual(float(row["high"]), float(row["close"]))
        with self.assertRaisesRegex(ValueError, "invalid_ohlc"):
            self.evaluate(record)


    def test_rejects_duplicate_sessions(self):
        record = {"available_at": self.record["available_at"], "history": [self.row, self.row],
                  "reviewed_sessions": ["2026-12-13", "2026-12-13"]}
        with self.assertRaisesRegex(ValueError, "history_session_mismatch"):
            self.evaluate(record)

    def test_rejects_mismatched_reviewed_calendar(self):
        self.record["reviewed_sessions"] = ["2026-12-12"]
        with self.assertRaisesRegex(ValueError, "history_session_mismatch"):
            self.evaluate()

    def test_even_positive_features_cannot_authorize_production(self):
        with patch("app.reviewed_price_features.quality_errors", return_value=[]), \
             patch("app.reviewed_price_features.minervini_trend_template",
                   return_value={"status": "observed", "checks": {"trend": True}}), \
             patch("app.reviewed_price_features.volume_vsa_features",
                   return_value={"status": "observed", "interpretation": "demand_response_observed"}), \
             patch("app.reviewed_price_features.detect_structure",
                   return_value={"status": "screened", "bias": "bullish"}):
            result = self.evaluate()
        self.assertEqual(result["research_checks"]["trend_structure"], "pass")
        self.assertEqual(result["research_checks"]["volume_confirmation"], "pass")
        self.assertIs(result["production_eligible"], False)


    def test_stale_or_missing_latest_verified_session_withholds_research_gates(self):
        with patch("app.reviewed_price_features.quality_errors", return_value=[]), \
             patch("app.reviewed_price_features.minervini_trend_template",
                   return_value={"status": "observed", "checks": {"trend": True}}), \
             patch("app.reviewed_price_features.volume_vsa_features",
                   return_value={"status": "observed", "interpretation": "demand_response_observed"}), \
             patch("app.reviewed_price_features.detect_structure",
                   return_value={"status": "screened", "bias": "bullish"}):
            complete = self.evaluate()
            self.assertEqual(complete["research_checks"]["trend_structure"], "pass")
            self.assertEqual(complete["research_checks"]["volume_confirmation"], "pass")

            stale = self.evaluate(latest_verified_session="2026-12-14")
            self.assertEqual(stale["last_session"], "2026-12-13")
            self.assertEqual(stale["session_coverage_status"], "stale_or_unverified")
            missing = self.evaluate(latest_verified_session=None)
            unverified_calendar = self.evaluate(verified_sessions=None)

        for result in (stale, missing, unverified_calendar):
            self.assertEqual(result["research_checks"]["data_quality"], "unavailable")
            self.assertEqual(result["research_checks"]["trend_structure"], "unavailable")
            self.assertEqual(result["research_checks"]["volume_confirmation"], "unavailable")
        self.assertEqual(unverified_calendar["session_coverage_status"],
                         "stale_or_unverified")

    def test_missing_middle_open_session_withholds_price_derived_gates(self):
        first = {**self.row, "session_date": "2026-12-11"}
        last = {**self.row, "session_date": "2026-12-13"}
        record = {
            "available_at": self.record["available_at"],
            "history": [first, last],
            "reviewed_sessions": ["2026-12-11", "2026-12-13"],
        }
        with patch("app.reviewed_price_features.quality_errors", return_value=[]), \
             patch("app.reviewed_price_features.minervini_trend_template",
                   return_value={"status": "observed", "checks": {"trend": True}}), \
             patch("app.reviewed_price_features.volume_vsa_features",
                   return_value={"status": "observed", "interpretation": "demand_response_observed"}), \
             patch("app.reviewed_price_features.detect_structure",
                   return_value={"status": "screened", "bias": "bullish"}):
            complete = self.evaluate(
                record, latest_verified_session="2026-12-13",
                verified_sessions={"2026-12-11", "2026-12-13"},
            )
            self.assertEqual(complete["research_checks"]["trend_structure"], "pass")
            self.assertEqual(complete["research_checks"]["volume_confirmation"], "pass")
            result = self.evaluate(
                record, latest_verified_session="2026-12-13",
                verified_sessions={"2026-12-11", "2026-12-12", "2026-12-13"},
            )
        self.assertEqual(result["session_coverage_status"], "stale_or_unverified")
        self.assertEqual(result["missing_history_sessions"], ["2026-12-12"])
        self.assertEqual(result["research_checks"]["data_quality"], "unavailable")
        self.assertEqual(result["research_checks"]["trend_structure"], "unavailable")
        self.assertEqual(result["research_checks"]["volume_confirmation"], "unavailable")

    def test_unresolved_open_session_at_cutoff_withholds_current_without_inventing_missing_candle(self):
        first = {**self.row, "session_date": "2026-12-11"}
        last = {**self.row, "session_date": "2026-12-13"}
        record = {
            "available_at": self.record["available_at"],
            "history": [first, last],
            "reviewed_sessions": ["2026-12-11", "2026-12-13"],
        }
        with patch("app.reviewed_price_features.quality_errors", return_value=[]), \
             patch("app.reviewed_price_features.minervini_trend_template",
                   return_value={"status": "observed", "checks": {"trend": True}}), \
             patch("app.reviewed_price_features.volume_vsa_features",
                   return_value={"status": "observed", "interpretation": "demand_response_observed"}), \
             patch("app.reviewed_price_features.detect_structure",
                   return_value={"status": "screened", "bias": "bullish"}):
            complete = self.evaluate(
                record, latest_verified_session="2026-12-13",
                verified_sessions={"2026-12-11", "2026-12-13"},
            )
            self.assertEqual(complete["research_checks"]["trend_structure"], "pass")
            self.assertEqual(complete["research_checks"]["volume_confirmation"], "pass")
            result = self.evaluate(
                record, latest_verified_session="2026-12-13",
                verified_sessions={"2026-12-11", "2026-12-13"},
                unresolved_open_sessions={"2026-12-12"},
            )
        self.assertEqual(result["session_coverage_status"], "stale_or_unverified")
        self.assertEqual(result["missing_history_sessions"], [])
        self.assertEqual(result["unresolved_open_sessions"], ["2026-12-12"])
        self.assertEqual(result["research_checks"]["data_quality"], "unavailable")
        self.assertEqual(result["research_checks"]["trend_structure"], "unavailable")
        self.assertEqual(result["research_checks"]["volume_confirmation"], "unavailable")

    def test_unresolved_open_session_after_last_candle_withholds_current_coverage(self):
        with patch("app.reviewed_price_features.quality_errors", return_value=[]), patch("app.reviewed_price_features.minervini_trend_template", return_value={"status": "observed", "checks": {"trend": True}}), patch("app.reviewed_price_features.volume_vsa_features", return_value={"status": "observed", "interpretation": "demand_response_observed"}), patch("app.reviewed_price_features.detect_structure", return_value={"status": "screened", "bias": "bullish"}):
            result = self.evaluate(
                latest_verified_session="2026-12-13",
                verified_sessions={"2026-12-13"},
                unresolved_open_sessions={"2026-12-14"},
            )
        self.assertEqual(result["last_session"], "2026-12-13")
        self.assertEqual(result["session_coverage_status"], "stale_or_unverified")
        self.assertEqual(result["unresolved_open_sessions"], ["2026-12-14"])
        self.assertEqual(result["missing_history_sessions"], [])
        self.assertEqual(result["research_checks"]["data_quality"], "unavailable")
        self.assertEqual(result["research_checks"]["trend_structure"], "unavailable")
        self.assertEqual(result["research_checks"]["volume_confirmation"], "unavailable")
        self.assertIs(result["production_eligible"], False)

    def test_row_availability_cannot_postdate_capture(self):
        self.row["available_at"] = "2026-12-14T09:30:00Z"
        with self.assertRaisesRegex(ValueError, "history_row_after_capture"):
            self.evaluate()

    def test_capture_cannot_postdate_decision(self):
        self.record["available_at"] = "2026-12-14T11:00:00Z"
        with self.assertRaisesRegex(ValueError, "future_history_capture"):
            self.evaluate()

    def test_equal_capture_and_row_availability_is_valid(self):
        self.record["available_at"] = self.row["available_at"]
        result = self.evaluate()
        self.assertEqual(result["history_sessions"], 1)
        self.assertFalse(result["production_eligible"])
