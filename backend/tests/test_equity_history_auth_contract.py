"""BE16/BE17 authentication contract regressions for equity history APIs.

These tests prove the application-side contract only. Staging proxy header
forwarding and deployed entitlement configuration require separate runtime
evidence; no authentication bypass is introduced.
"""
import csv
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import main


class EquityHistoryAuthenticationTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {"NEPSE_PROXY_SECRET": "x" * 48})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.client = TestClient(main.app)

    def test_candidate_history_requires_proxy_identity(self):
        response = self.client.get("/v1/research/candidate-history/NABIL")
        self.assertEqual(response.status_code, 401)

    def test_candidate_history_rejects_duplicate_identity_headers(self):
        response = self.client.get(
            "/v1/research/candidate-history/NABIL",
            headers=[
                ("x-nepse-proxy-secret", "x" * 48),
                ("x-nepse-subject", "research-user"),
                ("x-nepse-subject", "attacker"),
            ],
        )
        self.assertEqual(response.status_code, 401)

    def test_candidate_history_valid_identity_is_private_and_no_store(self):
        with tempfile.TemporaryDirectory() as td:
            universe = Path(td) / "universe.csv"
            with universe.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(
                    handle, fieldnames=["symbol", "security_id"]
                )
                writer.writeheader()
                writer.writerow({"symbol": "NABIL", "security_id": "131"})
            payload = {
                "status": "UNAVAILABLE",
                "symbol": "NABIL",
                "research_only": True,
                "production_eligible": False,
                "rows": [],
            }
            with patch.object(main, "_UNIVERSE_PATH", universe), patch.object(
                main._canonical_runtime, "research_history", return_value=payload
            ) as read_history:
                response = self.client.get(
                    "/v1/research/candidate-history/NABIL",
                    headers={
                        "x-nepse-proxy-secret": "x" * 48,
                        "x-nepse-subject": "research-user",
                    },
                )
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), payload)
            self.assertIn("no-store", response.headers.get("cache-control", ""))
            read_history.assert_called_once_with("NABIL", "131")

    def test_history_and_intraday_chart_routes_fail_closed_without_identity(self):
        for path in (
            "/v1/research/historical/NABIL?decision_cutoff=2026-12-01T00:00:00Z",
            "/v1/research/intraday/NABIL",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 401)


if __name__ == "__main__":
    unittest.main()
