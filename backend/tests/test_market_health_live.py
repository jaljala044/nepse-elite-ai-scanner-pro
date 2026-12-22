"""Live research market-health read model tests.

Verifies fail-closed behavior without a staging DB and payload contract
keys when data is present. Never asserts fabricated values.
"""
import os
import sys
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import market_health_live as mhl  # noqa: E402


class MarketHealthLiveTest(unittest.TestCase):
    def test_turnover_decimal_values_are_normalized_before_arithmetic(self):
        from decimal import Decimal
        class FakeConnection:
            def execute(self, *args, **kwargs):
                return self
            def fetchall(self):
                return [("2026-12-21", Decimal("1000.0")),
                        ("2026-12-20", Decimal("500.0"))]
        with mock.patch.object(mhl, "_table_exists", return_value=True):
            result = mhl._component_turnover(FakeConnection())
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["value"]["turnover_npr_latest"], 1000.0)
        self.assertEqual(result["value"]["turnover_vs_prior_sessions_avg"], 2.0)

    def test_breadth_with_missing_count_is_unavailable(self):
        class FakeConnection:
            def execute(self, *args, **kwargs):
                return self
            def fetchone(self):
                return ("2026-12-21", None, 10, 0, 1000, 10)
        with mock.patch.object(mhl, "_table_exists", return_value=True):
            result = mhl._component_breadth(FakeConnection())
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertEqual(result["reason"], "breadth_counts_missing")
        self.assertIsNone(result["value"])

    def test_breadth_preserves_zero_advancers_as_measured_zero(self):
        class FakeConnection:
            def execute(self, *args, **kwargs):
                return self
            def fetchone(self):
                return ("2026-12-21", 0, 10, 2, 1000, 12)
        with mock.patch.object(mhl, "_table_exists", return_value=True):
            result = mhl._component_breadth(FakeConnection())
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["value"]["advance_decline_ratio"], 0.0)
        self.assertEqual(result["value"]["advance_pct"], 0.0)

    def test_sector_participation_unavailable_without_comparable_closes(self):
        class FakeConnection:
            def execute(self, sql, params=None):
                self.sql = sql
                return self
            def fetchone(self):
                if "WITH latest" in self.sql:
                    return (4, 0, None, None)
                return ("2026-12-21",)
        with mock.patch.object(mhl, "_table_exists", return_value=True):
            result = mhl._component_sector_participation(FakeConnection())
        self.assertEqual(result["status"], "UNAVAILABLE")
        self.assertEqual(result["reason"], "no_comparable_sector_closes")

    def test_sector_participation_uses_comparable_sector_denominator(self):
        class FakeConnection:
            def execute(self, sql, params=None):
                self.sql = sql
                return self
            def fetchone(self):
                if "WITH latest" in self.sql:
                    return (4, 2, 1, 1)
                return ("2026-12-21",)
        with mock.patch.object(mhl, "_table_exists", return_value=True):
            result = mhl._component_sector_participation(FakeConnection())
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["value"]["sectors_tracked"], 4)
        self.assertEqual(result["value"]["sectors_compared"], 2)
        self.assertEqual(result["value"]["participation_pct_up"], 50.0)
        self.assertEqual(result["coverage"], 0.5)

    def test_latest_session_uses_maximum_across_available_sources(self):
        with mock.patch.object(mhl, "_table_exists", return_value=True), \
             mock.patch.object(mhl, "_scalar", side_effect=[
                 ("2026-12-19",), ("2026-12-21",), ("2026-12-20",)
             ]):
            result = mhl._latest_session(object())
        self.assertEqual(result, "2026-12-21")

    def test_fail_closed_without_db_env(self):
        saved = {k: os.environ.pop(k, None)
                 for k in ("NEPSE_STAGING_DB", "NEPSE_API_DATABASE")}
        try:
            d = mhl.build_market_health()
        finally:
            for k, v in saved.items():
                if v is not None:
                    os.environ[k] = v
        self.assertEqual(d["status"], "insufficient_evidence")
        self.assertEqual(d["schema"], "nepse-market-health-live/1")
        self.assertTrue(d["research_only"])
        self.assertFalse(d["production_recommendations_enabled"])
        self.assertIsNone(d["production_health_score"])
        self.assertIsNone(d["market_health_score"])
        self.assertEqual(d["action"], "PRESERVE_CAPITAL")
        self.assertIn("decision_session", d)
        self.assertIn("data_timestamp", d)
        for c in d["components"].values():
            self.assertEqual(c["status"], "UNAVAILABLE")
            self.assertTrue(c["reason"])

    def test_missing_db_file_reports_reason(self):
        os.environ["NEPSE_STAGING_DB"] = "/nonexistent/path/x.duckdb"
        try:
            d = mhl.build_market_health()
        finally:
            os.environ.pop("NEPSE_STAGING_DB", None)
        self.assertEqual(d["status"], "insufficient_evidence")
        self.assertIn("missing", d["readiness"]["staging_db"])
        self.assertFalse(
            d["readiness"]["production_source_store_connected"])
        self.assertEqual(
            d["readiness"]["verified_sector_membership"],
            "not_authoritatively_verified")


if __name__ == "__main__":
    unittest.main()
