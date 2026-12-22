"""Agent 12 Phase 4 — independent adversarial regression suite.

Covers the application surfaces that were qualified by the Phase 4 probe:
authentication edge paths and methods, private-response cache headers,
cross-account isolation, and the successor-generation invariants that any
future storage implementation must keep (tamper blocking, ABA restoration,
stale-authorization refusal).

The storage *verify-then-load* window (a committed write landing between the
guard and the row load) is an open defect routed to Agent 9; it is reproduced
by ``agent12_phase4_probe.py`` and deliberately not asserted here until that
owner fixes it.
"""
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.private_store_fixtures import private_temp_directory
from fastapi.testclient import TestClient

from app import main, storage
from app.database import connect

SECRET = "s" * 48
A = {"x-nepse-proxy-secret": SECRET, "x-nepse-subject": "alice@example.com"}
B = {"x-nepse-proxy-secret": SECRET, "x-nepse-subject": "bob@example.com"}


class _AppCase(unittest.TestCase):
    def setUp(self):
        self.tmp = private_temp_directory()
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        env = patch.dict(os.environ, {
            "NEPSE_DEPLOYMENT_MODE": "production",
            "NEPSE_ALLOW_UNAUTHENTICATED_DEVELOPMENT": "",
            "NEPSE_ENVIRONMENT": "",
            "NEPSE_ENV": "",
            "APP_ENV": "",
            "ENVIRONMENT": "",
            "NEPSE_PRODUCTION": "",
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


class AuthEdgePathTests(_AppCase):
    def test_alternate_paths_do_not_bypass_the_gate(self):
        for path in (
            "/v1/symbols", "/v1/symbols/", "//v1/symbols", "/v1//symbols",
            "/v1/symbols/.", "/v1/symbols/..", "/v1/./symbols",
            "/v1/symbols%2F", "/v1/symbols;foo", "/v1/symbols?x=1",
            "/v1/imports/../symbols", "/v1/%73ymbols", "/V1/SYMBOLS",
            "/v1/portfolios", "/v1/portfolios/", "/v1/account/watchlist",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 401)

    def test_non_health_methods_require_authentication(self):
        for method in ("OPTIONS", "HEAD", "PUT", "PATCH", "DELETE", "TRACE"):
            for path in ("/v1/symbols", "/v1/portfolios"):
                with self.subTest(method=method, path=path):
                    self.assertEqual(
                        self.client.request(method, path).status_code, 401)


class PrivateResponseCacheTests(_AppCase):
    def test_every_private_response_is_no_store(self):
        created = self.client.post("/v1/portfolios", json={"name": "CacheBook"},
                                   headers=A)
        pid = created.json().get("id", "missing")
        responses = {
            "unauthenticated": self.client.get("/v1/portfolios"),
            "create": created,
            "list": self.client.get("/v1/portfolios", headers=A),
            "get": self.client.get(f"/v1/portfolios/{pid}", headers=A),
            "missing": self.client.get("/v1/portfolios/nope", headers=A),
            "positions": self.client.get(
                f"/v1/portfolios/{pid}/positions", headers=A),
            "transactions": self.client.get(
                f"/v1/portfolios/{pid}/transactions", headers=A),
            "preferences": self.client.get(
                f"/v1/portfolios/{pid}/preferences", headers=A),
            "watchlist": self.client.get("/v1/account/watchlist", headers=A),
            "method": self.client.patch("/v1/account/watchlist", json={}, headers=A),
            "validation": self.client.post(
                "/v1/portfolios", json={"name": ""}, headers=A),
        }
        for label, response in responses.items():
            with self.subTest(endpoint=label):
                self.assertIn("no-store",
                              response.headers.get("cache-control", ""))


class CrossAccountIsolationTests(_AppCase):
    def test_other_account_cannot_read_or_mutate_a_portfolio(self):
        pid = self.client.post("/v1/portfolios", json={"name": "AliceBook"},
                               headers=A).json()["id"]
        self.assertEqual(self.client.get(f"/v1/portfolios/{pid}", headers=B).status_code, 404)
        self.assertEqual(self.client.get(
            f"/v1/portfolios/{pid}/positions", headers=B).status_code, 404)
        self.assertEqual(self.client.get(
            f"/v1/portfolios/{pid}/transactions", headers=B).status_code, 404)
        self.assertEqual(self.client.patch(
            f"/v1/portfolios/{pid}", json={"name": "hijack"}, headers=B).status_code, 404)
        self.assertEqual(self.client.delete(
            f"/v1/portfolios/{pid}", headers=B).status_code, 404)
        self.assertNotIn(pid, [p["id"] for p in self.client.get(
            "/v1/portfolios", headers=B).json()["portfolios"]])

    def test_watchlists_are_owner_scoped(self):
        self.client.put("/v1/account/watchlist", json={"symbols": ["NABIL"]},
                        headers=A)
        self.client.put("/v1/account/watchlist", json={"symbols": ["HDL"]},
                        headers=B)
        self.assertEqual(self.client.get("/v1/account/watchlist",
                                         headers=A).json()["symbols"], ["NABIL"])
        self.assertEqual(self.client.get("/v1/account/watchlist",
                                         headers=B).json()["symbols"], ["HDL"])


class GenerationAdversarialTests(unittest.TestCase):
    """Invariants every successor-generation storage implementation must keep."""

    def setUp(self):
        self.tmp = private_temp_directory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {
            "NEPSE_API_DATABASE": str(Path(self.tmp.name) / "adversarial.duckdb")})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(storage._evict_generation_caches, "gen-adv")
        storage._evict_generation_caches("gen-adv")
        self.payload = {
            "status": "LOADED",
            "bars": [{
                "symbol": "AAA", "security_id": "123", "date": "2026-12-04",
                "open": "100.00", "high": "105.00", "low": "99.00",
                "close": "103.00", "volume": "1000", "evidence_id": "synthetic",
                "available_at": "2026-12-04T11:00:00Z",
            }],
            "symbols": ["AAA"], "bundle_id": "bundle-adv",
            "dataset_sha256": "a" * 64,
            "verdict": {"release_id": "rel-adv", "generation_id": "gen-adv",
                        "bundle_id": "bundle-adv"},
        }
        self.assertEqual(storage.persist_generation(self.payload)["status"], "imported")
        self.assertEqual(storage.activate_generation(
            "rel-adv", "gen-adv", decision_cutoff="2026-12-05T00:00:00Z")["status"],
            "activated")

    def test_tamper_is_blocked_and_never_cached(self):
        with connect() as con:
            con.execute("UPDATE gen_historical_ohlcv SET close=999 "
                        "WHERE generation_id='gen-adv'")
        blocked = storage.get_generation_data("gen-adv", "AAA")
        self.assertEqual(blocked["status"], "blocked")
        self.assertEqual(blocked["reason"], "typed_verification_receipt_mismatch")
        self.assertNotIn("gen-adv", storage.GENERATION_DATA)
        self.assertFalse(any(
            str(row.get("close")) in {"999", "999.0"}
            for rows in storage.GENERATION_SYMBOL_DATA.values()
            for row in rows))

    def test_aba_restoration_never_serves_tampered_values(self):
        with connect() as con:
            con.execute("UPDATE gen_historical_ohlcv SET close=999 "
                        "WHERE generation_id='gen-adv'")
        self.assertEqual(storage.get_generation_data("gen-adv", "AAA")["status"],
                         "blocked")
        with connect() as con:
            con.execute("UPDATE gen_historical_ohlcv SET close=103.00 "
                        "WHERE generation_id='gen-adv'")
        restored = storage.get_generation_data("gen-adv", "AAA")
        self.assertEqual(restored["status"], "ok")
        self.assertTrue(all(str(row["close"]) not in {"999", "999.0"}
                            for row in restored["rows"]))

    def test_stale_authorization_is_refused(self):
        self.assertEqual(storage.get_generation_data("gen-adv", "AAA")["status"], "ok")
        with connect() as con:
            con.execute("UPDATE generation_state SET record_count=2 "
                        "WHERE generation_id='gen-adv'")
        stale = storage.get_generation_data("gen-adv", "AAA")
        self.assertEqual(stale["status"], "blocked")
        self.assertEqual(stale["reason"], "generation_identity_or_count_mismatch")
        with connect() as con:
            con.execute("UPDATE generation_state SET record_count=1 "
                        "WHERE generation_id='gen-adv'")
        self.assertEqual(storage.get_generation_data("gen-adv", "AAA")["status"], "ok")


if __name__ == "__main__":
    unittest.main()
