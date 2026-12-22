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


if __name__ == "__main__":
    unittest.main()
