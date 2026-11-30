import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.main import app


class PortfolioAnalyticsRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {
            "NEPSE_PRIVATE_DB": str(Path(self.tmp.name) / "accounts.sqlite3"),
            "NEPSE_PORTFOLIO_DB": str(Path(self.tmp.name) / "portfolio.sqlite3"),
            "NEPSE_PROXY_SECRET": "x" * 40,
        })
        self.env.start()
        self.client = TestClient(app)
        self.headers = {"x-nepse-proxy-secret": "x" * 40, "x-nepse-subject": "investor-1"}
        self.other = {"x-nepse-proxy-secret": "x" * 40, "x-nepse-subject": "investor-2"}
        created = self.client.post("/v1/portfolios", headers=self.headers,
                                   json={"name": "Core"})
        self.pid = created.json()["id"]
        self.client.post(f"/v1/portfolios/{self.pid}/transactions", headers=self.headers,
                         json={"symbol": "NABIL", "side": "BUY", "quantity": "10",
                               "price": "100", "fees": "0", "trade_date": "2026-01-10"})

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_analytics_endpoints_require_authentication(self):
        for path in (f"/v1/portfolios/{self.pid}/dashboard",
                     f"/v1/portfolios/{self.pid}/report",
                     f"/v1/portfolios/{self.pid}/alerts",
                     f"/v1/portfolios/{self.pid}/export/transactions"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 401)

    def test_dashboard_report_and_holding_endpoints(self):
        dash = self.client.get(f"/v1/portfolios/{self.pid}/dashboard", headers=self.headers)
        self.assertEqual(dash.status_code, 200)
        body = dash.json()
        self.assertEqual(body["totals"]["position_count"], 1)
        self.assertIsNone(body["recommendation"])
        holding = self.client.get(f"/v1/portfolios/{self.pid}/holdings/NABIL",
                                  headers=self.headers)
        self.assertEqual(holding.status_code, 200)
        self.assertEqual(holding.json()["status"], "recorded_position")
        report = self.client.get(f"/v1/portfolios/{self.pid}/report", headers=self.headers)
        self.assertEqual(report.status_code, 200)
        self.assertFalse(report.json()["production_eligible"])

    def test_owner_isolation_on_analytics(self):
        self.assertEqual(
            self.client.get(f"/v1/portfolios/{self.pid}/dashboard",
                            headers=self.other).status_code, 404)
        self.assertEqual(
            self.client.get(f"/v1/portfolios/{self.pid}/report",
                            headers=self.other).status_code, 404)
        self.assertEqual(
            self.client.get(f"/v1/portfolios/{self.pid}/alerts",
                            headers=self.other).status_code, 404)

    def test_alert_crud_evaluate_and_acknowledge(self):
        created = self.client.post(f"/v1/portfolios/{self.pid}/alerts",
                                   headers=self.headers,
                                   json={"alert_type": "concentration", "symbol": "NABIL",
                                         "params": {"threshold": "0.5"}})
        self.assertEqual(created.status_code, 201)
        alert = created.json()
        listed = self.client.get(f"/v1/portfolios/{self.pid}/alerts",
                                 headers=self.headers).json()["alerts"]
        self.assertEqual(len(listed), 1)
        evaluated = self.client.post(f"/v1/portfolios/{self.pid}/alerts/evaluate",
                                     headers=self.headers, json={})
        self.assertEqual(evaluated.status_code, 200)
        result = evaluated.json()["results"][0]
        self.assertEqual(result["status"], "triggered")
        self.assertIsNotNone(result["event_id"])
        history = self.client.get(f"/v1/portfolios/{self.pid}/alerts/history",
                                  headers=self.headers).json()["events"]
        self.assertTrue(any(e["evaluation"] == "triggered" for e in history))
        ack = self.client.post(f"/v1/portfolios/alerts/events/{result['event_id']}/acknowledge",
                               headers=self.headers)
        self.assertEqual(ack.status_code, 200)
        self.assertIsNotNone(ack.json()["acknowledged_at"])
        paused = self.client.patch(f"/v1/portfolios/alerts/{alert['id']}",
                                   headers=self.headers, json={"state": "paused"})
        self.assertEqual(paused.status_code, 200)
        self.assertEqual(paused.json()["state"], "paused")
        # other owner cannot touch the alert
        self.assertEqual(
            self.client.patch(f"/v1/portfolios/alerts/{alert['id']}",
                              headers=self.other, json={"state": "active"}).status_code, 404)

    def test_price_alert_unavailable_without_marks(self):
        self.client.post(f"/v1/portfolios/{self.pid}/alerts", headers=self.headers,
                         json={"alert_type": "target", "symbol": "NABIL",
                               "params": {"level": "150"}})
        evaluated = self.client.post(f"/v1/portfolios/{self.pid}/alerts/evaluate",
                                     headers=self.headers, json={})
        self.assertEqual(evaluated.json()["results"][0]["status"], "unavailable")
        evaluated = self.client.post(f"/v1/portfolios/{self.pid}/alerts/evaluate",
                                     headers=self.headers,
                                     json={"marks": {"NABIL": {"price": "200",
                                                              "as_of": "2026-11-30",
                                                              "evidence_id": "ev-1",
                                                              "verified": True}}})
        self.assertEqual(evaluated.json()["results"][0]["status"], "triggered")

    def test_holding_plan_and_sizing_routes(self):
        plan = {"horizon": "long_term", "risk_preference": "balanced",
                "scenarios": [{"action": "hold", "condition": "x"}]}
        put = self.client.put(f"/v1/portfolios/{self.pid}/holdings/NABIL/plan",
                              headers=self.headers, json={"plan": plan})
        self.assertEqual(put.status_code, 200)
        get = self.client.get(f"/v1/portfolios/{self.pid}/holdings/NABIL/plan",
                              headers=self.headers)
        self.assertEqual(get.status_code, 200)
        sizing = self.client.post(f"/v1/portfolios/{self.pid}/positions/NABIL/sizing",
                                  headers=self.headers,
                                  json={"target_weight": "0.5"})
        self.assertEqual(sizing.status_code, 200)
        self.assertEqual(sizing.json()["status"], "unavailable_no_verified_price")
        bad = self.client.post(f"/v1/portfolios/{self.pid}/positions/NABIL/sizing",
                               headers=self.headers,
                               json={"target_weight": "2"})
        self.assertEqual(bad.status_code, 422)

    def test_export_endpoints(self):
        tx = self.client.get(f"/v1/portfolios/{self.pid}/export/transactions",
                             headers=self.headers)
        self.assertEqual(tx.status_code, 200)
        self.assertIn("NABIL", tx.text)
        pos = self.client.get(f"/v1/portfolios/{self.pid}/export/positions",
                              headers=self.headers)
        self.assertEqual(pos.status_code, 200)
        self.assertIn("valuation_status", pos.text)


if __name__ == "__main__":
    unittest.main()
