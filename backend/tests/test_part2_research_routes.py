import unittest
import os
from unittest.mock import patch
from fastapi.testclient import TestClient

from app.main import app


class Part2ResearchRouteTests(unittest.TestCase):
    def test_market_and_broker_research_routes_are_registered(self):
        paths = set(app.openapi()["paths"])
        expected = {
            "/v1/research/index-intelligence",
            "/v1/research/idpat/gate-readiness",
            "/v1/research/sector-rotation",
            "/v1/research/sector-confluence",
            "/v1/research/broker-dashboard",
            "/v1/research/broker-patterns",
            "/v1/research/early-signals",
            "/v1/research/horizon-screen",
        }
        self.assertTrue(expected.issubset(paths))


    def test_idpat_readiness_route_requires_auth_and_disables_caching(self):
        url = "/v1/research/idpat/gate-readiness"
        body = {"decision_date": "2026-11-27", "decision_time": "2026-11-27T16:00:00+05:45"}
        with patch.dict(os.environ, {"NEPSE_DEPLOYMENT_MODE": "development",
                                    "NEPSE_PROXY_SECRET": "x" * 32}, clear=False), TestClient(app) as client:
            response = client.post(url, json=body)
            self.assertEqual(response.status_code, 401)
            self.assertIn("no-store", response.headers["Cache-Control"])
            headers = {"x-nepse-proxy-secret": "x" * 32, "x-nepse-subject": "synthetic"}
            response = client.post(url, json=dict(body, gate_evidence={}), headers=headers)
            self.assertEqual(response.status_code, 422)
            self.assertIn("no-store", response.headers["Cache-Control"])

    def test_broker_dashboard_uses_server_evidence_and_rejects_caller_artifacts(self):
        url = "/v1/research/broker-dashboard"
        body = {
            "as_of_date": "2026-12-22",
            "as_of_timestamp": "2026-12-22T16:00:00+05:45",
        }
        with patch.dict(os.environ, {
            "NEPSE_BROKER_RESEARCH_TOKEN": "broker-secret",
            "NEPSE_BROKER_LEDGER_PATH": "",
        }, clear=False), patch("app.broker_research_security.LIMIT", 10000), \
             patch("app.broker_research_security.GLOBAL_LIMIT", 10000), TestClient(app) as client:
            headers = {"Authorization": "Bearer broker-secret"}
            response = client.post(url, json=body, headers=headers)
            self.assertEqual(response.status_code, 200)
            payload = response.json()
            self.assertEqual(payload["status"], "insufficient_evidence")
            self.assertFalse(payload["signals_enabled"])
            self.assertEqual(payload["action"], "NO_TRADE")
            self.assertEqual(payload["price_volume_context"]["status"], "unavailable")
            self.assertEqual(payload["sector_context"]["status"], "unavailable")
            self.assertEqual(set(payload["sector_rotation"]), {"daily", "weekly", "monthly", "yearly"})
            self.assertIn("no-store", response.headers["Cache-Control"])

            forged = dict(body, rolling_profiles={"profiles": []},
                          source_manifest={"status": "verified", "coverage": 1.0})
            rejected = client.post(url, json=forged, headers=headers)
            self.assertEqual(rejected.status_code, 422)

    def test_broker_dashboard_requires_broker_research_authentication(self):
        with patch.dict(os.environ, {"NEPSE_BROKER_RESEARCH_TOKEN": "broker-secret"}, clear=False), TestClient(app) as client:
            response = client.post("/v1/research/broker-dashboard", json={
                "as_of_date": "2026-12-22",
                "as_of_timestamp": "2026-12-22T16:00:00+05:45",
            })
            self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
