"""Independent application tests: AI and BUY signals must stay disabled.

Production remains HOLD. These guards fail if a scan, readiness or research
contract ever starts emitting a BUY/SELL action, a ranking, an AI
recommendation or a production-eligible score.
"""
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import main


class NoBuySignalActivationTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {
            "NEPSE_DEPLOYMENT_MODE": "development",
            "NEPSE_ENVIRONMENT": "test",
            "NEPSE_ENV": "test",
            "APP_ENV": "test",
            "ENVIRONMENT": "test",
            "NEPSE_PRODUCTION": "0",
            "NEPSE_ALLOW_UNAUTHENTICATED_DEVELOPMENT": "1",
        })
        env.start()
        self.addCleanup(env.stop)
        patcher = patch.object(main, "DATA", {})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client = TestClient(main.app, raise_server_exceptions=False)

    def test_full_universe_scan_never_emits_buy_or_selection(self):
        response = self.client.post("/v1/scan", json={})
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["mode"], "research_only")
        self.assertEqual(payload["buy_candidates"], [])
        self.assertEqual(payload["ranked_results"], [])
        self.assertEqual(payload["research_only_results"], [])
        self.assertTrue(payload["results"], "the candidate universe should still be enumerated")
        forbidden = {"BUY", "SELL", "STRONG_BUY", "ACCUMULATE"}
        for item in payload["results"]:
            self.assertFalse(item["buy_list_eligible"], item["symbol"])
            self.assertFalse(item["ranking_eligible"], item["symbol"])
            self.assertEqual(item["overall_rating"], "NOT_RATED", item["symbol"])
            self.assertNotEqual(item["status"], "screened", item["symbol"])
            self.assertEqual(item["signals"], [], item["symbol"])
            self.assertEqual(item["metrics"], {}, item["symbol"])
            for action in item.get("horizon_actions", {}).values():
                self.assertNotIn(str(action).upper(), forbidden, item["symbol"])

    def test_readiness_contract_declares_ai_and_ranking_disabled(self):
        readiness = self.client.get("/v1/research/readiness").json()
        self.assertFalse(readiness["ai_recommendations_enabled"])
        self.assertFalse(readiness["production_recommendations_enabled"])
        self.assertFalse(readiness["ranking_enabled"])
        self.assertFalse(readiness["independent_strategy_validation"])
        self.assertEqual(readiness["canonical_reviewed_rows"], 0)
        self.assertEqual(readiness["missing_evidence_policy"], "UNKNOWN")

    def test_market_health_and_strategy_contracts_stay_on_hold(self):
        health = self.client.get("/v1/market-health").json()
        self.assertEqual(health["action"], "PRESERVE_CAPITAL")
        self.assertEqual(health["trading_posture"], "preserve_capital")
        self.assertIsNone(health["market_health_score"])
        self.assertIsNone(health["probability"])
        modes = self.client.get("/v1/research/strategy-modes").json()
        self.assertFalse(modes["production_recommendations_enabled"])
        self.assertFalse(modes["short_selling_enabled"])


if __name__ == "__main__":
    unittest.main()
