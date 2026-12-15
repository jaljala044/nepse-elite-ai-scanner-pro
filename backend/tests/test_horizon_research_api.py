"""HTTP regression tests for the fail-closed horizon research boundary."""
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.main import app


class HorizonResearchApiTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "NEPSE_PROXY_SECRET": "synthetic-test-secret-" + "a" * 32,
            "NEPSE_DEPLOYMENT_MODE": "development",
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.headers = {
            "x-nepse-proxy-secret": os.environ["NEPSE_PROXY_SECRET"],
            "x-nepse-subject": "synthetic-user",
        }
        self.payload = {
            "symbol": "NABIL", "horizon": "swing",
            "decision_cutoff": "2026-01-10T12:00:00Z",
            "evidence_record_ids": ["a" * 64],
        }

    def post(self, payload=None, headers=None):
        return self.client.post("/v1/research/horizon-screen",
                                json=self.payload if payload is None else payload,
                                headers=self.headers if headers is None else headers)

    def test_missing_authentication(self):
        response = self.post(headers={})
        self.assertEqual(response.status_code, 401)
        self.assertIn("no-store", response.headers["cache-control"])

    def test_forged_identity(self):
        response = self.post(headers={"x-nepse-subject": "admin"})
        self.assertEqual(response.status_code, 401)

    def test_authenticated_default_denies_buy(self):
        response = self.post()
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["decision"], "NO_TRADE")
        self.assertFalse(data["buy_authorized"])
        self.assertFalse(data["production_eligible"])
        self.assertEqual(data["reason"], "trusted_server_evidence_not_configured")
        self.assertIn("no-store", response.headers["cache-control"])

    def test_forged_qualification_fields_rejected(self):
        for key, value in {
            "stage1_quality": "HIGH", "structure_confirmed": True,
            "liquidity_ok": True, "market_tradeable": True,
            "require_authenticated": False, "trusted_eligible": True,
            "trust_tier": "authenticated_store", "policy_version": "v3.1.1",
            "evidence": {}, "candidate": {}, "database_path": "/tmp/test",
        }.items():
            with self.subTest(key=key):
                self.assertEqual(self.post({**self.payload, key: value}).status_code, 422)

    def test_malformed_cutoffs(self):
        for stamp in ("2026-01-10T12:00:00", "invalid", "2026-02-30T12:00:00Z"):
            with self.subTest(stamp=stamp):
                self.assertEqual(self.post({**self.payload, "decision_cutoff": stamp}).status_code, 422)

    def test_future_cutoff(self):
        response = self.post({**self.payload, "decision_cutoff": "2099-01-01T00:00:00Z"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reason"], "future_cutoff")
        self.assertFalse(response.json()["buy_authorized"])

    def test_invalid_record_ids(self):
        for ids in ([], ["unknown"], ["a"*64, "a"*64], [f"{i:064x}" for i in range(18)]):
            with self.subTest(ids=ids):
                self.assertEqual(self.post({**self.payload, "evidence_record_ids": ids}).status_code, 422)

    def test_unknown_horizon(self):
        self.assertEqual(self.post({**self.payload, "horizon": "unknown"}).status_code, 422)

    def test_invalid_symbol(self):
        self.assertEqual(self.post({**self.payload, "symbol": "../NABIL"}).status_code, 422)

    def test_investment_history_selector_capacity(self):
        ids = [f"{i:064x}" for i in range(17)]
        response = self.post({**self.payload, "horizon": "investment",
                              "evidence_record_ids": ids})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(response.json()["buy_authorized"])

    def test_utc_cutoff_overflow_is_validation_error(self):
        for stamp in ("0001-01-01T00:00:00+01:00", "9999-12-31T23:59:59-01:00"):
            with self.subTest(stamp=stamp):
                response = self.post({**self.payload, "decision_cutoff": stamp})
                self.assertEqual(response.status_code, 422, response.text)

    def test_utc_cutoff_lower_bound_remains_research_only(self):
        response = self.post({**self.payload, "decision_cutoff": "0001-01-01T00:00:00Z"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["decision"], "NO_TRADE")
        self.assertFalse(response.json()["buy_authorized"])
