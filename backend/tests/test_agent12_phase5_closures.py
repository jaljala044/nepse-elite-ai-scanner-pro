"""Agent 12 Phase 5 — application closures.

Deterministic regressions for the Phase 5 confirmed behaviours:
portfolio exports are owner-scoped and private/no-store, configuration changes
invalidate obsolete authorization, rejected operations leave no partial state,
and private data never appears in error or diagnostic responses.
"""
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.private_store_fixtures import private_temp_directory
from fastapi.testclient import TestClient

from app import main

SECRET = "p5-" + "s" * 44
NEW_SECRET = "p5-" + "n" * 44
A = {"x-nepse-proxy-secret": SECRET, "x-nepse-subject": "alice@example.com"}
B = {"x-nepse-proxy-secret": SECRET, "x-nepse-subject": "bob@example.com"}
PRIVATE_NAME = "PHASE5-CONFIDENTIAL-BOOK"
WATCH = "PH5SECRETSYM"


class Phase5ClosureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = private_temp_directory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        env = patch.dict(os.environ, {
            "NEPSE_DEPLOYMENT_MODE": "production",
            "NEPSE_ALLOW_UNAUTHENTICATED_DEVELOPMENT": "",
            "NEPSE_ENVIRONMENT": "", "NEPSE_ENV": "", "APP_ENV": "",
            "ENVIRONMENT": "", "NEPSE_PRODUCTION": "",
            "NEPSE_API_DATABASE": str(base / "market.duckdb"),
            "NEPSE_PRIVATE_DB": str(base / "private" / "accounts.sqlite3"),
            "NEPSE_PORTFOLIO_DB": str(base / "private" / "portfolios.sqlite3"),
            "NEPSE_PROXY_SECRET": SECRET,
            "NEPSE_ADMIN_SUBJECTS": "alice@example.com",
            "NEPSE_PRIVATE_DB_ALLOW_SHARED_PARENT": "1",
        })
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(main.app, raise_server_exceptions=False)
        created = self.client.post("/v1/portfolios",
                                   json={"name": PRIVATE_NAME}, headers=A)
        self.pid = created.json()["id"]
        self.assertEqual(self.client.post(
            f"/v1/portfolios/{self.pid}/transactions", headers=A, json={
                "symbol": "NABIL", "side": "BUY", "quantity": 10,
                "price": 100, "trade_date": "2025-01-02"}).status_code, 201)
        self.client.put("/v1/account/watchlist", json={"symbols": [WATCH]},
                        headers=A)

    def test_portfolio_exports_are_owner_scoped_and_no_store(self):
        for kind in ("transactions", "positions"):
            path = f"/v1/portfolios/{self.pid}/export/{kind}"
            owner = self.client.get(path, headers=A)
            self.assertEqual(owner.status_code, 200, path)
            self.assertIn("text/csv", owner.headers["content-type"])
            self.assertIn("no-store", owner.headers.get("cache-control", ""))
            self.assertIn("NABIL", owner.text)
            other = self.client.get(path, headers=B)
            self.assertEqual(other.status_code, 404, path)
            self.assertNotIn("NABIL", other.text)
            self.assertEqual(self.client.get(path).status_code, 401)

    def test_configuration_change_invalidates_old_authorization(self):
        with patch.dict(os.environ, {"NEPSE_PROXY_SECRET": NEW_SECRET}):
            self.assertEqual(self.client.get("/v1/portfolios",
                                             headers=A).status_code, 401)
            self.assertEqual(self.client.get("/v1/portfolios", headers={
                "x-nepse-proxy-secret": NEW_SECRET,
                "x-nepse-subject": "alice@example.com"}).status_code, 200)
        with patch.dict(os.environ, {"NEPSE_ADMIN_SUBJECTS": ""}):
            self.assertEqual(self.client.post("/v1/ingest/csv", headers=A, files={
                "file": ("x.csv", b"symbol\nNABIL\n", "text/csv")}).status_code, 403)

    def test_rejected_operations_leave_no_partial_state(self):
        before = self.client.get(f"/v1/portfolios/{self.pid}/transactions",
                                 headers=A).json()["transactions"]
        for payload in (
            {"symbol": "NABIL", "side": "HOLD", "quantity": 1, "price": 1,
             "trade_date": "2025-01-03"},
            {"symbol": "NABIL", "side": "BUY", "quantity": 0, "price": 1,
             "trade_date": "2025-01-03"},
            {"symbol": "NABIL", "side": "BUY", "quantity": 1, "price": 1,
             "trade_date": "not-a-date"},
        ):
            with self.subTest(payload=payload):
                self.assertIn(self.client.post(
                    f"/v1/portfolios/{self.pid}/transactions", headers=A,
                    json=payload).status_code, (400, 422))
        after = self.client.get(f"/v1/portfolios/{self.pid}/transactions",
                                headers=A).json()["transactions"]
        self.assertEqual(after, before)

    def test_errors_and_diagnostics_never_expose_private_data(self):
        responses = [
            self.client.get("/v1/portfolios"),
            self.client.get("/v1/portfolios/nope", headers=A),
            self.client.post("/v1/portfolios", json={"name": ""}, headers=A),
            self.client.get("/health"),
            self.client.get("/v1/imports", headers=A),
            self.client.get("/v1/portfolios/evidence-runtime", headers=A),
        ]
        markers = (SECRET, NEW_SECRET, PRIVATE_NAME, WATCH, "sqlite3",
                   "Traceback", "/tmp/", "/workspace", str(self.tmp.name))
        for response in responses:
            with self.subTest(path=response.request.url.path):
                for marker in markers:
                    self.assertNotIn(marker, response.text)


if __name__ == "__main__":
    unittest.main()
