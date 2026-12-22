"""Live research market-health read model tests.

Verifies fail-closed behavior without a staging DB and payload contract
keys when data is present. Never asserts fabricated values.
"""
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import market_health_live as mhl  # noqa: E402


class MarketHealthLiveTest(unittest.TestCase):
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
