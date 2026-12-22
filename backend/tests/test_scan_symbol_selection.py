"""Independent application tests: scan symbol selection contract.

Regression coverage for an explicit empty ``symbols`` list being silently
expanded into a full-universe scan. ``null``/omitted symbols keeps the
documented whole-universe behavior.
"""
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import main


class ScanSymbolSelectionTests(unittest.TestCase):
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
        self.client = TestClient(main.app, raise_server_exceptions=False)
        self.data = patch.object(main, "DATA", {})
        self.data.start()
        self.addCleanup(self.data.stop)

    def test_explicit_empty_selection_returns_no_results(self):
        response = self.client.post("/v1/scan", json={"symbols": []})
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["mode"], "research_only")
        self.assertEqual(payload["results"], [])
        self.assertEqual(payload["unknown_results"], [])
        self.assertEqual(payload["ranked_results"], [])
        self.assertEqual(payload["buy_candidates"], [])
        self.assertEqual(payload["out_of_scope_results"], [])
        self.assertEqual(payload["research_only_results"], [])

    def test_null_or_omitted_selection_still_scans_the_whole_universe(self):
        universe = main.EQUITY_UNIVERSE["symbols"]
        for body in ({}, {"symbols": None}):
            with self.subTest(body=body):
                response = self.client.post("/v1/scan", json=body)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(len(response.json()["results"]), len(universe))

    def test_empty_selection_stays_empty_when_the_universe_is_unavailable(self):
        with patch.object(main, "EQUITY_UNIVERSE", None), \
                patch.object(main, "DATA", {"AAA": [], "BBB": []}):
            empty = self.client.post("/v1/scan", json={"symbols": []}).json()
            self.assertEqual(empty["results"], [])
            self.assertEqual(empty["universe_unavailable_results"], [])
            self.assertEqual(empty["buy_candidates"], [])
            full = self.client.post("/v1/scan", json={}).json()
            self.assertEqual(
                sorted(item["symbol"] for item in full["universe_unavailable_results"]),
                ["AAA", "BBB"],
            )

    def test_no_selection_path_ever_produces_a_buy_candidate(self):
        payload = self.client.post("/v1/scan", json={}).json()
        self.assertEqual(payload["buy_candidates"], [])
        self.assertEqual(payload["ranked_results"], [])


if __name__ == "__main__":
    unittest.main()
