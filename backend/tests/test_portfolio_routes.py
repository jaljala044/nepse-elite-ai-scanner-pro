import os
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.private_store_fixtures import private_temp_directory
from fastapi.testclient import TestClient
from app.main import app


class PortfolioRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = private_temp_directory()
        self.env = patch.dict(os.environ, {
            "NEPSE_PRIVATE_DB": str(Path(self.tmp.name) / "accounts.sqlite3"),
            "NEPSE_PORTFOLIO_DB": str(Path(self.tmp.name) / "portfolio.sqlite3"),
            "NEPSE_PROXY_SECRET": "x" * 40,
        })
        self.env.start()
        self.client = TestClient(app)
        self.headers = {"x-nepse-proxy-secret": "x" * 40, "x-nepse-subject": "investor-1"}

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_nested_portfolio_read_endpoints_require_authentication(self):
        self.assertEqual(
            self.client.get("/v1/portfolios/example").status_code, 401
        )
        self.assertEqual(
            self.client.get("/v1/portfolios/example/positions").status_code, 401
        )

    def test_private_storage_failure_read_and_delete_routes_return_503(self):
        from app.private_paths import PrivatePathError
        cases = [
            ("GET", "/v1/portfolios", "app.portfolio_service.list_portfolios"),
            ("GET", "/v1/portfolios/example", "app.portfolio_service.get_portfolio"),
            ("DELETE", "/v1/portfolios/example", "app.portfolio_service.delete_portfolio"),
            ("GET", "/v1/portfolios/example/positions", "app.portfolio_service.portfolio_positions"),
            ("GET", "/v1/portfolios/example/transactions", "app.portfolio_service.portfolio_transactions"),
            ("GET", "/v1/portfolios/example/preferences", "app.portfolio_service.list_holding_preferences"),
            ("GET", "/v1/account/watchlist", "app.main.watchlist"),
        ]
        for method, url, target in cases:
            with self.subTest(url=url, method=method), patch(target, side_effect=PrivatePathError("private path")):
                response = self.client.request(method, url, headers=self.headers)
                self.assertEqual(response.status_code, 503, response.text)
                self.assertNotIn("private path", response.text)
                self.assertEqual(self.client.request(method, url).status_code, 401)

    def test_authentication_required(self):
        response = self.client.get("/v1/portfolios")
        self.assertEqual(response.status_code, 401)

    def test_invalid_proxy_secret_and_untrusted_subject_are_rejected(self):
        wrong_secret = {"x-nepse-proxy-secret": "wrong" * 8, "x-nepse-subject": "investor-1"}
        self.assertEqual(self.client.get("/v1/portfolios", headers=wrong_secret).status_code, 401)
        malformed_subject = {
            "x-nepse-proxy-secret": "x" * 40,
            "x-nepse-subject": "../other-user",
        }
        self.assertEqual(self.client.get("/v1/portfolios", headers=malformed_subject).status_code, 401)

    def test_non_finite_and_negative_monetary_values_are_rejected_at_api_boundary(self):
        created = self.client.post("/v1/portfolios", headers=self.headers, json={"name": "Validation"})
        portfolio_id = created.json()["id"]
        base = {"symbol": "CFCL", "side": "BUY", "quantity": "1",
                "price": "100", "fees": "0", "trade_date": "2026-01-01"}
        for field, value in (("quantity", "NaN"), ("quantity", "Infinity"),
                             ("price", "-1"), ("fees", "-1")):
            payload = {**base, field: value}
            with self.subTest(field=field, value=value):
                response = self.client.post(
                    f"/v1/portfolios/{portfolio_id}/transactions",
                    headers=self.headers, json=payload,
                )
                self.assertEqual(response.status_code, 422)

    def test_portfolio_crud_and_transaction_routes(self):
        created = self.client.post("/v1/portfolios", headers=self.headers,
                                   json={"name": "Long term"})
        self.assertEqual(created.status_code, 201)
        portfolio_id = created.json()["id"]
        self.assertEqual(self.client.get("/v1/portfolios", headers=self.headers).json()["portfolios"][0]["id"], portfolio_id)

        tx = self.client.post(f"/v1/portfolios/{portfolio_id}/transactions",
                              headers=self.headers,
                              json={"symbol": "CFCL", "side": "BUY", "quantity": "2500",
                                    "price": "593", "fees": "0", "trade_date": "2026-01-01",
                                    "idempotency_key": "buy-1"})
        self.assertEqual(tx.status_code, 201)
        positions = self.client.get(f"/v1/portfolios/{portfolio_id}/positions",
                                     headers=self.headers).json()
        self.assertEqual(positions["positions"][0]["cost_basis"], "1482500")
        self.assertIn("UNKNOWN", positions["valuation_note"].upper())

        renamed = self.client.patch(f"/v1/portfolios/{portfolio_id}",
                                    headers=self.headers, json={"name": "Retirement"})
        self.assertEqual(renamed.status_code, 200)
        self.assertEqual(renamed.json()["name"], "Retirement")

        deleted = self.client.delete(f"/v1/portfolios/{portfolio_id}", headers=self.headers)
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(
            self.client.get(f"/v1/portfolios/{portfolio_id}", headers=self.headers).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(f"/v1/portfolios/{portfolio_id}/transactions", headers=self.headers).status_code,
            404,
        )


    def test_other_user_cannot_access_nested_portfolio_routes(self):
        created = self.client.post(
            "/v1/portfolios", headers=self.headers, json={"name": "Private"}
        )
        portfolio_id = created.json()["id"]
        bought = self.client.post(
            f"/v1/portfolios/{portfolio_id}/transactions",
            headers=self.headers,
            json={"symbol": "CFCL", "side": "BUY", "quantity": "5",
                  "price": "100", "fees": "0", "trade_date": "2026-01-01"},
        )
        self.assertEqual(bought.status_code, 201)
        other = {"x-nepse-proxy-secret": "x" * 40, "x-nepse-subject": "investor-2"}
        self.assertEqual(
            self.client.get(f"/v1/portfolios/{portfolio_id}/positions", headers=other).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(f"/v1/portfolios/{portfolio_id}/transactions", headers=other).status_code,
            404,
        )
        self.assertEqual(
            self.client.patch(f"/v1/portfolios/{portfolio_id}", headers=other,
                              json={"name": "Stolen"}).status_code,
            404,
        )
        self.assertEqual(
            self.client.delete(f"/v1/portfolios/{portfolio_id}", headers=other).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                f"/v1/portfolios/{portfolio_id}/transactions", headers=other,
                json={"symbol": "CFCL", "side": "BUY", "quantity": "1",
                      "price": "100", "fees": "0", "trade_date": "2026-01-02"},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(f"/v1/portfolios/{portfolio_id}/transactions", headers=self.headers).status_code,
            200,
        )

    def test_holding_preferences_api_is_authenticated_and_owner_scoped(self):
        created = self.client.post("/v1/portfolios", headers=self.headers,
                                   json={"name": "Preferences"})
        portfolio_id = created.json()["id"]
        bought = self.client.post(
            f"/v1/portfolios/{portfolio_id}/transactions", headers=self.headers,
            json={"symbol": "CFCL", "side": "BUY", "quantity": "5",
                  "price": "100", "fees": "0", "trade_date": "2026-01-01"},
        )
        self.assertEqual(bought.status_code, 201)
        response = self.client.put(
            f"/v1/portfolios/{portfolio_id}/preferences/CFCL",
            headers=self.headers,
            json={"horizon": "one_to_three_months", "risk_preference": "capital_protection"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["symbol"], "CFCL")
        self.assertEqual(response.json()["horizon"], "one_to_three_months")
        listed = self.client.get(f"/v1/portfolios/{portfolio_id}/preferences", headers=self.headers)
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()["preferences"]), 1)
        other = {"x-nepse-proxy-secret": "x" * 40, "x-nepse-subject": "investor-2"}
        self.assertEqual(
            self.client.get(f"/v1/portfolios/{portfolio_id}/preferences", headers=other).status_code,
            404,
        )
        self.assertEqual(
            self.client.put(f"/v1/portfolios/{portfolio_id}/preferences/CFCL",
                            headers=other,
                            json={"horizon": "long_term", "risk_preference": "balanced"}).status_code,
            404,
        )

    def test_preference_for_unheld_symbol_returns_not_found(self):
        created = self.client.post("/v1/portfolios", headers=self.headers,
                                   json={"name": "No holding"})
        portfolio_id = created.json()["id"]
        response = self.client.put(
            f"/v1/portfolios/{portfolio_id}/preferences/CFCL",
            headers=self.headers,
            json={"horizon": "long_term", "risk_preference": "balanced"},
        )
        self.assertEqual(response.status_code, 404)

    def test_invalid_holding_preference_is_rejected_by_api(self):
        created = self.client.post("/v1/portfolios", headers=self.headers,
                                   json={"name": "Invalid preferences"})
        portfolio_id = created.json()["id"]
        response = self.client.put(
            f"/v1/portfolios/{portfolio_id}/preferences/CFCL",
            headers=self.headers,
            json={"horizon": "tomorrow", "risk_preference": "YOLO"},
        )
        self.assertEqual(response.status_code, 422)

    def test_fractional_share_quantity_is_rejected_at_api_boundary(self):
        created = self.client.post("/v1/portfolios", headers=self.headers,
                                   json={"name": "Whole shares"})
        portfolio_id = created.json()["id"]
        response = self.client.post(
            f"/v1/portfolios/{portfolio_id}/transactions",
            headers=self.headers,
            json={"symbol": "CFCL", "side": "BUY", "quantity": "1.5",
                  "price": "100", "fees": "0", "trade_date": "2026-01-01"},
        )
        self.assertEqual(response.status_code, 422)
        self.assertIn("whole share count", response.json()["detail"])

    def test_compact_transaction_date_is_rejected_at_api_boundary(self):
        created = self.client.post("/v1/portfolios", headers=self.headers,
                                   json={"name": "Date validation"})
        portfolio_id = created.json()["id"]
        response = self.client.post(
            f"/v1/portfolios/{portfolio_id}/transactions",
            headers=self.headers,
            json={"symbol": "CFCL", "side": "BUY", "quantity": "1",
                  "price": "100", "fees": "0", "trade_date": "20260102"},
        )
        self.assertEqual(response.status_code, 422)

    def test_invalid_calendar_date_is_rejected_by_service(self):
        created = self.client.post("/v1/portfolios", headers=self.headers,
                                   json={"name": "Date validation"})
        portfolio_id = created.json()["id"]
        response = self.client.post(
            f"/v1/portfolios/{portfolio_id}/transactions",
            headers=self.headers,
            json={"symbol": "CFCL", "side": "BUY", "quantity": "1",
                  "price": "100", "fees": "0", "trade_date": "2026-02-30"},
        )
        self.assertEqual(response.status_code, 422)

    def test_cross_user_access_is_not_found(self):
        created = self.client.post("/v1/portfolios", headers=self.headers, json={"name": "Private"})
        portfolio_id = created.json()["id"]
        other = {"x-nepse-proxy-secret": "x" * 40, "x-nepse-subject": "investor-2"}
        self.assertEqual(self.client.get(f"/v1/portfolios/{portfolio_id}", headers=other).status_code, 404)



    def test_private_portfolio_responses_are_never_cacheable(self):
        with patch.dict(os.environ, {"NEPSE_DEPLOYMENT_MODE": "private"}):
            unauthorized = self.client.get("/v1/portfolios")
        self.assertEqual(unauthorized.status_code, 401)
        self.assertEqual(unauthorized.headers.get("cache-control"), "private, no-store, max-age=0")
        self.assertEqual(unauthorized.headers.get("pragma"), "no-cache")

        created = self.client.post("/v1/portfolios", headers=self.headers,
                                   json={"name": "No cache"})
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.headers.get("cache-control"), "private, no-store, max-age=0")
        portfolio_id = created.json()["id"]
        bought = self.client.post(
            f"/v1/portfolios/{portfolio_id}/transactions", headers=self.headers,
            json={"symbol": "CFCL", "side": "BUY", "quantity": "5",
                  "price": "100", "fees": "0", "trade_date": "2026-01-01"},
        )
        self.assertEqual(bought.status_code, 201)
        self.assertEqual(bought.headers.get("cache-control"), "private, no-store, max-age=0")

        paths = [
            "/v1/portfolios",
            f"/v1/portfolios/{portfolio_id}",
            f"/v1/portfolios/{portfolio_id}/positions",
            f"/v1/portfolios/{portfolio_id}/transactions",
            f"/v1/portfolios/{portfolio_id}/preferences",
        ]
        for path in paths:
            with self.subTest(path=path):
                response = self.client.get(path, headers=self.headers)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers.get("cache-control"), "private, no-store, max-age=0")
                self.assertEqual(response.headers.get("pragma"), "no-cache")

if __name__ == "__main__":
    unittest.main()
