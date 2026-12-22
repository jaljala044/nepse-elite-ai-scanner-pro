import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.main import app


class PortfolioRouteTests(unittest.TestCase):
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

    def test_portfolio_list_returns_opaque_authenticated_account_scope(self):
        response = self.client.get("/v1/portfolios", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        scope = response.json().get("account_scope")
        self.assertRegex(scope, r"^[0-9a-f]{64}$")
        other = self.client.get("/v1/portfolios", headers={
            **self.headers, "x-nepse-subject": "investor-2",
        })
        if other.status_code == 200:
            self.assertNotEqual(other.json()["account_scope"], scope)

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

    def test_body_reconciliation_is_owner_scoped_and_never_puts_key_in_url(self):
        created = self.client.post("/v1/portfolios", headers=self.headers, json={"name": "Recovery"})
        portfolio_id = created.json()["id"]
        key = "recover-commit-1"
        payload = {"symbol": "CFCL", "side": "BUY", "quantity": "5",
                   "price": "100", "fees": "1", "trade_date": "2026-12-15",
                   "idempotency_key": key}
        missing = self.client.post(
            "/v1/portfolios/transactions/reconcile",
            headers=self.headers, json={"idempotency_key": key},
        )
        self.assertEqual(missing.status_code, 404)
        committed = self.client.post(
            f"/v1/portfolios/{portfolio_id}/transactions", headers=self.headers, json=payload
        )
        self.assertEqual(committed.status_code, 201)
        recovered = self.client.post(
            "/v1/portfolios/transactions/reconcile",
            headers=self.headers, json={"idempotency_key": key},
        )
        self.assertEqual(recovered.status_code, 200)
        self.assertEqual(recovered.json()["id"], committed.json()["id"])
        self.assertEqual(recovered.json()["portfolio_id"], portfolio_id)
        self.assertNotIn("idempotency_key", recovered.json())

        other = {"x-nepse-proxy-secret": "x" * 40, "x-nepse-subject": "investor-2"}
        self.assertEqual(self.client.post(
            "/v1/portfolios/transactions/reconcile",
            headers=other, json={"idempotency_key": key},
        ).status_code, 404)
        self.assertEqual(self.client.post(
            "/v1/portfolios/transactions/reconcile",
            json={"idempotency_key": key},
        ).status_code, 401)

        slash_key = "recover/a?token=1"
        slash_payload = {**payload, "symbol": "NABIL", "idempotency_key": slash_key}
        slash_commit = self.client.post(
            f"/v1/portfolios/{portfolio_id}/transactions",
            headers=self.headers, json=slash_payload,
        )
        self.assertEqual(slash_commit.status_code, 201)
        slash_recovered = self.client.post(
            "/v1/portfolios/transactions/reconcile",
            headers=self.headers, json={"idempotency_key": slash_key},
        )
        self.assertEqual(slash_recovered.status_code, 200)
        self.assertEqual(slash_recovered.json()["id"], slash_commit.json()["id"])
        slash_ledger = self.client.post(
            "/v1/portfolios/transactions/reconcile-ledger",
            headers=self.headers, json={"idempotency_key": slash_key},
        )
        self.assertEqual(slash_ledger.status_code, 200)
        self.assertEqual(slash_ledger.json()["transaction"]["id"], slash_commit.json()["id"])

        # No GET recovery route accepts opaque keys in paths or query strings.
        for url in (
            f"/v1/portfolios/transactions/idempotency/{key}",
            f"/v1/portfolios/transactions/idempotency/{key}/ledger",
            "/v1/portfolios/transactions/idempotency?idempotency_key=" + key,
            "/v1/portfolios/transactions/idempotency-ledger?idempotency_key=" + key,
        ):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url, headers=self.headers).status_code, 404)

    def test_body_recovery_first_request_repairs_missing_legacy_sequence(self):
        portfolio = self.client.post("/v1/portfolios", headers=self.headers,
                                     json={"name": "Legacy repair"}).json()
        key = "legacy-sequence-recovery"
        committed = self.client.post(
            f"/v1/portfolios/{portfolio['id']}/transactions",
            headers=self.headers, json={"symbol": "NABIL", "side": "BUY",
                "quantity": "2", "price": "100", "fees": "0",
                "trade_date": "2026-12-15", "idempotency_key": key},
        )
        self.assertEqual(committed.status_code, 201)
        tx_id = committed.json()["id"]
        with sqlite3.connect(os.environ["NEPSE_PORTFOLIO_DB"]) as con:
            con.execute("UPDATE portfolio_transactions SET ledger_sequence=NULL WHERE id=?", (tx_id,))
        recovered = self.client.post(
            "/v1/portfolios/transactions/reconcile-ledger",
            json={"idempotency_key": key}, headers=self.headers,
        )
        self.assertEqual(recovered.status_code, 200)
        self.assertEqual(recovered.json()["transaction"], committed.json())
        self.assertEqual(recovered.json()["transactions"], [committed.json()])
        with sqlite3.connect(os.environ["NEPSE_PORTFOLIO_DB"]) as con:
            self.assertIsNotNone(con.execute(
                "SELECT ledger_sequence FROM portfolio_transactions WHERE id=?", (tx_id,)
            ).fetchone()[0])

    def test_archived_portfolio_ledger_remains_owner_scoped_for_uncertain_write_recovery(self):
        created = self.client.post(
            "/v1/portfolios", headers=self.headers, json={"name": "Archived recovery"}
        )
        portfolio_id = created.json()["id"]
        key = "archive-race-commit"
        payload = {
            "symbol": "NABIL", "side": "BUY", "quantity": "3",
            "price": "500", "fees": "1", "trade_date": "2026-12-15",
            "idempotency_key": key,
        }
        committed = self.client.post(
            f"/v1/portfolios/{portfolio_id}/transactions",
            headers=self.headers, json=payload,
        )
        self.assertEqual(committed.status_code, 201)
        active_ledger = self.client.post(
            "/v1/portfolios/transactions/reconcile-ledger",
            headers=self.headers, json={"idempotency_key": key},
        )
        self.assertEqual(active_ledger.status_code, 200)
        self.assertIs(active_ledger.json()["archived"], False)

        archived = self.client.delete(
            f"/v1/portfolios/{portfolio_id}", headers=self.headers
        )
        self.assertEqual(archived.status_code, 204)
        self.assertEqual(self.client.get("/v1/portfolios", headers=self.headers).json()["portfolios"], [])
        self.assertEqual(
            self.client.get(f"/v1/portfolios/{portfolio_id}", headers=self.headers).status_code,
            404,
        )

        recovered = self.client.post(
            "/v1/portfolios/transactions/reconcile",
            headers=self.headers, json={"idempotency_key": key},
        )
        self.assertEqual(recovered.status_code, 200)
        self.assertEqual(recovered.json()["id"], committed.json()["id"])
        self.assertNotIn("idempotency_key", recovered.json())

        ledger = self.client.post(
            "/v1/portfolios/transactions/reconcile-ledger",
            headers=self.headers, json={"idempotency_key": key},
        )
        self.assertEqual(ledger.status_code, 200)
        self.assertIs(ledger.json()["archived"], True)
        self.assertEqual(ledger.json()["portfolio_id"], portfolio_id)
        self.assertEqual(len(ledger.json()["transactions"]), 1)
        self.assertEqual(ledger.json()["transactions"][0]["id"], committed.json()["id"])
        self.assertEqual(ledger.json()["transactions"][0]["symbol"], "NABIL")

        opaque_key = "archive/race?token=1"
        body_portfolio = self.client.post(
            "/v1/portfolios", headers=self.headers, json={"name": "Body recovery"}
        )
        body_portfolio_id = body_portfolio.json()["id"]
        opaque_payload = {**payload, "idempotency_key": opaque_key}
        opaque_tx = self.client.post(
            f"/v1/portfolios/{body_portfolio_id}/transactions",
            headers=self.headers, json=opaque_payload,
        )
        self.assertEqual(opaque_tx.status_code, 201)
        self.assertEqual(
            self.client.delete(f"/v1/portfolios/{body_portfolio_id}", headers=self.headers).status_code,
            204,
        )
        body_ledger = self.client.post(
            "/v1/portfolios/transactions/reconcile-ledger",
            headers=self.headers, json={"idempotency_key": opaque_key},
        )
        self.assertEqual(body_ledger.status_code, 200)
        self.assertIs(body_ledger.json()["archived"], True)
        self.assertEqual(body_ledger.json()["transactions"][-1]["id"], opaque_tx.json()["id"])
        other = {"x-nepse-proxy-secret": "x" * 40, "x-nepse-subject": "investor-2"}
        self.assertEqual(
            self.client.post("/v1/portfolios/transactions/reconcile-ledger",
                             headers=other, json={"idempotency_key": opaque_key}).status_code,
            404,
        )
        self.assertEqual(
            self.client.post("/v1/portfolios/transactions/reconcile-ledger",
                             json={"idempotency_key": opaque_key}).status_code,
            401,
        )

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
            "/v1/portfolios/archived",
            f"/v1/portfolios/{portfolio_id}",
            f"/v1/portfolios/{portfolio_id}/positions",
            f"/v1/portfolios/{portfolio_id}/transactions",
            f"/v1/portfolios/{portfolio_id}/preferences",
            f"/v1/portfolios/{portfolio_id}/alerts",
        ]
        for path in paths:
            with self.subTest(path=path):
                response = self.client.get(path, headers=self.headers)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers.get("cache-control"), "private, no-store, max-age=0")
                self.assertEqual(response.headers.get("pragma"), "no-cache")

        unresolved = self.client.post(
            "/v1/portfolios/transactions/reconcile",
            headers=self.headers, json={"idempotency_key": "not-a-real-key"},
        )
        self.assertEqual(unresolved.status_code, 404)
        self.assertEqual(unresolved.headers.get("cache-control"), "private, no-store, max-age=0")
        self.assertEqual(unresolved.headers.get("pragma"), "no-cache")


    def test_alert_rule_api_is_authenticated_owner_scoped_and_never_claims_delivery(self):
        portfolio = self.client.post(
            "/v1/portfolios", headers=self.headers, json={"name": "Alerts"}
        ).json()
        portfolio_id = portfolio["id"]
        buy = self.client.post(
            f"/v1/portfolios/{portfolio_id}/transactions", headers=self.headers,
            json={"symbol": "CFCL", "side": "BUY", "quantity": "10",
                  "price": "100", "fees": "0", "trade_date": "2026-01-01"},
        )
        self.assertEqual(buy.status_code, 201)
        alert_payload = {"symbol": "CFCL", "rule_type": "price_above",
                          "config": {"threshold": "125.50"},
                          "idempotency_key": "a" * 64}
        created = self.client.post(
            f"/v1/portfolios/{portfolio_id}/alerts", headers=self.headers,
            json=alert_payload,
        )
        self.assertEqual(created.status_code, 201)
        replay = self.client.post(
            f"/v1/portfolios/{portfolio_id}/alerts", headers=self.headers,
            json=alert_payload,
        )
        self.assertEqual(replay.status_code, 201)
        self.assertEqual(replay.json()["id"], created.json()["id"])
        collision = self.client.post(
            f"/v1/portfolios/{portfolio_id}/alerts", headers=self.headers,
            json={**alert_payload, "config": {"threshold": "126"}},
        )
        self.assertEqual(collision.status_code, 422)
        self.assertIs(created.json()["enabled"], False)
        self.assertEqual(created.json()["evaluation_status"], "disabled_until_verified_market_feed")
        self.assertIs(created.json()["notification_delivery_enabled"], False)
        rule_id = created.json()["id"]

        archived = self.client.get("/v1/portfolios/archived", headers=self.headers)
        self.assertEqual(archived.status_code, 200)
        self.assertEqual(archived.json()["portfolios"], [])
        other_archived = self.client.get(
            "/v1/portfolios/archived",
            headers={"x-nepse-proxy-secret": "x" * 40, "x-nepse-subject": "other-user"},
        )
        self.assertEqual(other_archived.json()["portfolios"], [])
        listed = self.client.get(
            f"/v1/portfolios/{portfolio_id}/alerts", headers=self.headers,
        )
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(len(listed.json()["rules"]), 1)
        self.assertIs(listed.json()["notification_delivery_enabled"], False)

        enabled = self.client.patch(
            f"/v1/portfolios/{portfolio_id}/alerts/{rule_id}",
            headers=self.headers, json={"enabled": True},
        )
        self.assertEqual(enabled.status_code, 200)
        self.assertIs(enabled.json()["enabled"], True)
        self.assertIs(enabled.json()["notification_delivery_enabled"], False)

        other = {"x-nepse-proxy-secret": "x" * 40, "x-nepse-subject": "investor-2"}
        self.assertEqual(self.client.get(
            f"/v1/portfolios/{portfolio_id}/alerts", headers=other,
        ).status_code, 404)
        self.assertEqual(self.client.patch(
            f"/v1/portfolios/{portfolio_id}/alerts/{rule_id}",
            headers=other, json={"enabled": False},
        ).status_code, 404)
        self.assertEqual(self.client.get(
            f"/v1/portfolios/{portfolio_id}/alerts",
        ).status_code, 401)
        self.assertEqual(self.client.delete(
            f"/v1/portfolios/{portfolio_id}/alerts/{rule_id}", headers=self.headers,
        ).status_code, 204)
        self.assertEqual(self.client.get(
            f"/v1/portfolios/{portfolio_id}/alerts", headers=self.headers,
        ).json()["rules"], [])

    def test_archived_portfolio_alert_cleanup_is_owner_scoped(self):
        portfolio = self.client.post(
            "/v1/portfolios", headers=self.headers, json={"name": "Archived alert cleanup"},
        ).json()
        portfolio_id = portfolio["id"]
        self.client.post(
            f"/v1/portfolios/{portfolio_id}/transactions", headers=self.headers,
            json={"symbol": "CFCL", "side": "BUY", "quantity": "2",
                  "price": "100", "fees": "0", "trade_date": "2026-01-01"},
        )
        created = self.client.post(
            f"/v1/portfolios/{portfolio_id}/alerts", headers=self.headers,
            json={"symbol": "CFCL", "rule_type": "price_above",
                  "config": {"threshold": "125"}},
        )
        rule_id = created.json()["id"]
        self.assertEqual(self.client.delete(
            f"/v1/portfolios/{portfolio_id}", headers=self.headers,
        ).status_code, 204)
        archived = self.client.get("/v1/portfolios/archived", headers=self.headers)
        self.assertEqual(archived.status_code, 200)
        self.assertEqual([item["id"] for item in archived.json()["portfolios"]], [portfolio_id])
        listed = self.client.get(
            f"/v1/portfolios/{portfolio_id}/alerts", headers=self.headers,
        )
        self.assertEqual(listed.status_code, 200)
        self.assertEqual([r["id"] for r in listed.json()["rules"]], [rule_id])
        self.assertEqual(self.client.get(
            f"/v1/portfolios/{portfolio_id}/alerts", headers={
                "x-nepse-proxy-secret": "x" * 40, "x-nepse-subject": "other-user",
            },
        ).status_code, 404)
        self.assertEqual(self.client.delete(
            f"/v1/portfolios/{portfolio_id}/alerts/{rule_id}", headers=self.headers,
        ).status_code, 204)
        self.assertEqual(self.client.get(
            f"/v1/portfolios/{portfolio_id}/alerts", headers=self.headers,
        ).json()["rules"], [])

    def test_alert_api_rejects_closed_holding_without_changing_preferences(self):
        portfolio_id = self.client.post(
            "/v1/portfolios", headers=self.headers, json={"name": "Closed holding"},
        ).json()["id"]
        base = f"/v1/portfolios/{portfolio_id}"
        for side, day in (("BUY", "2026-01-01"), ("SELL", "2026-01-02")):
            self.assertEqual(self.client.post(
                f"{base}/transactions", headers=self.headers,
                json={"symbol": "CFCL", "side": side, "quantity": "2",
                      "price": "100", "fees": "0", "trade_date": day},
            ).status_code, 201)
        self.assertEqual(self.client.put(
            f"{base}/preferences/CFCL", headers=self.headers,
            json={"horizon": "short_term", "risk_preference": "balanced"},
        ).status_code, 200)
        self.assertEqual(self.client.post(
            f"{base}/alerts", headers=self.headers,
            json={"symbol": "CFCL", "rule_type": "price_above",
                  "config": {"threshold": "120"}},
        ).status_code, 404)
        self.assertEqual(self.client.get(
            f"{base}/alerts", headers=self.headers,
        ).json()["rules"], [])

    def test_alert_api_rejects_unknown_fields_and_invalid_rule_config(self):
        portfolio = self.client.post(
            "/v1/portfolios", headers=self.headers, json={"name": "Alerts validation"}
        ).json()
        portfolio_id = portfolio["id"]
        self.client.post(
            f"/v1/portfolios/{portfolio_id}/transactions", headers=self.headers,
            json={"symbol": "CFCL", "side": "BUY", "quantity": "1",
                  "price": "100", "fees": "0", "trade_date": "2026-01-01"},
        )
        for payload in (
            {"symbol": "CFCL", "rule_type": "price_above", "config": {"threshold": "0"}},
            {"symbol": "CFCL", "rule_type": "price_above", "config": {"threshold": "100", "extra": 1}},
            {"symbol": "CFCL", "rule_type": "price_above", "config": {"threshold": "100"}, "enabled": 1},
            {"symbol": "OTHER", "rule_type": "price_above", "config": {"threshold": "100"}},
        ):
            with self.subTest(payload=payload):
                self.assertEqual(self.client.post(
                    f"/v1/portfolios/{portfolio_id}/alerts",
                    headers=self.headers, json=payload,
                ).status_code, 422 if payload.get("symbol") == "CFCL" else 404)

if __name__ == "__main__":
    unittest.main()
