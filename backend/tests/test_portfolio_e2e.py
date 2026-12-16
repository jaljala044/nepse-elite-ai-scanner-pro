"""End-to-end owner flow: auth -> portfolio -> transaction -> analytics ->
alerts -> export, using only synthetic data."""
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.private_store_fixtures import private_temp_directory
from fastapi.testclient import TestClient
from app.main import app


class PortfolioEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.tmp = private_temp_directory()
        self.env = patch.dict(os.environ, {
            "NEPSE_PRIVATE_DB": str(Path(self.tmp.name) / "accounts.sqlite3"),
            "NEPSE_PORTFOLIO_DB": str(Path(self.tmp.name) / "portfolio.sqlite3"),
            "NEPSE_PROXY_SECRET": "y" * 40,
        })
        self.env.start()
        self.client = TestClient(app)
        self.headers = {"x-nepse-proxy-secret": "y" * 40,
                        "x-nepse-subject": "e2e-investor"}

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_full_owner_journey(self):
        # unauthenticated rejected everywhere
        self.assertEqual(self.client.get("/v1/portfolios").status_code, 401)
        # create portfolio
        created = self.client.post("/v1/portfolios", headers=self.headers,
                                   json={"name": "E2E"})
        self.assertEqual(created.status_code, 201)
        pid = created.json()["id"]
        # record buy + partial sell (synthetic prices, ledger-derived only)
        for payload in (
            {"symbol": "NABIL", "side": "BUY", "quantity": "100",
             "price": "100", "fees": "10", "trade_date": "2026-01-05"},
            {"symbol": "NABIL", "side": "SELL", "quantity": "40",
             "price": "150", "fees": "0", "trade_date": "2026-02-01"},
        ):
            response = self.client.post(
                f"/v1/portfolios/{pid}/transactions", headers=self.headers, json=payload)
            self.assertEqual(response.status_code, 201)
        # positions show weighted-average cost and realized P&L
        positions = self.client.get(f"/v1/portfolios/{pid}/positions",
                                    headers=self.headers).json()["positions"]
        self.assertEqual(len(positions), 1)
        self.assertEqual(positions[0]["quantity"], "60")
        self.assertEqual(positions[0]["valuation_status"], "price_not_supplied")
        # dashboard aggregates
        dash = self.client.get(f"/v1/portfolios/{pid}/dashboard",
                               headers=self.headers).json()
        self.assertEqual(dash["totals"]["position_count"], 1)
        self.assertEqual(dash["totals"]["transaction_count"], 2)
        self.assertIsNotNone(dash["concentration"]["hhi"])
        # holding analysis + plan
        self.assertEqual(self.client.get(
            f"/v1/portfolios/{pid}/holdings/NABIL", headers=self.headers
        ).json()["status"], "recorded_position")
        plan = {"horizon": "three_to_six_months",
                           "risk_preference": "balanced",
                           "scenarios": [{"action": "hold", "condition": "evidence review"}]}
        self.assertEqual(self.client.put(
            f"/v1/portfolios/{pid}/holdings/NABIL/plan",
            headers=self.headers, json={"plan": plan}).status_code, 200)
        # alert lifecycle
        alert = self.client.post(f"/v1/portfolios/{pid}/alerts", headers=self.headers,
                                 json={"alert_type": "data_staleness",
                                       "params": {"max_age_days": 30}}).json()
        evaluated = self.client.post(f"/v1/portfolios/{pid}/alerts/evaluate",
                                     headers=self.headers, json={}).json()
        # last trade 2026-02-01 is stale vs today -> triggered
        self.assertEqual(evaluated["results"][0]["status"], "triggered")
        event_id = evaluated["results"][0]["event_id"]
        self.assertIsNotNone(event_id)
        self.assertEqual(self.client.post(
            f"/v1/portfolios/alerts/events/{event_id}/acknowledge",
            headers=self.headers).status_code, 200)
        # exports
        self.assertIn("NABIL", self.client.get(
            f"/v1/portfolios/{pid}/export/transactions",
            headers=self.headers).text)
        self.assertIn("valuation_status", self.client.get(
            f"/v1/portfolios/{pid}/export/positions",
            headers=self.headers).text)
        # report is review-only
        report = self.client.get(f"/v1/portfolios/{pid}/report",
                                 headers=self.headers).json()
        self.assertFalse(report["production_eligible"])
        self.assertIsNone(report["recommendation"])

    def test_cross_owner_cannot_read_or_mutate(self):
        created = self.client.post("/v1/portfolios", headers=self.headers,
                                   json={"name": "Private"})
        pid = created.json()["id"]
        intruder = {"x-nepse-proxy-secret": "y" * 40,
                    "x-nepse-subject": "other-investor"}
        for method, path in (
            ("get", f"/v1/portfolios/{pid}/dashboard"),
            ("get", f"/v1/portfolios/{pid}/report"),
            ("get", f"/v1/portfolios/{pid}/alerts"),
            ("get", f"/v1/portfolios/{pid}/export/positions"),
        ):
            with self.subTest(path=path):
                self.assertEqual(getattr(self.client, method)(path, headers=intruder).status_code, 404)
        self.assertEqual(self.client.post(
            f"/v1/portfolios/{pid}/alerts", headers=intruder,
            json={"alert_type": "data_quality"}).status_code, 404)


if __name__ == "__main__":
    unittest.main()
