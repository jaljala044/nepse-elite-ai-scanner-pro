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
            "NEPSE_BROKER_RESEARCH_TOKEN": "synthetic-broker-test-" + "b" * 32,
            "NEPSE_DEPLOYMENT_MODE": "development",
        })
        self.env.start()
        self.security_limit = patch("app.broker_research_security.LIMIT", 1000)
        self.security_limit.start()
        self.addCleanup(self.security_limit.stop)
        self.security_global_limit = patch(
            "app.broker_research_security.GLOBAL_LIMIT", 1000
        )
        self.security_global_limit.start()
        self.addCleanup(self.security_global_limit.stop)
        self.addCleanup(self.env.stop)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.headers = {
            "x-nepse-proxy-secret": os.environ["NEPSE_PROXY_SECRET"],
            "x-nepse-subject": "synthetic-user",
            "Authorization": "Bearer " + os.environ["NEPSE_BROKER_RESEARCH_TOKEN"],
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
        response = self.post(headers={"Authorization": "Bearer " + os.environ["NEPSE_BROKER_RESEARCH_TOKEN"]})
        self.assertEqual(response.status_code, 401)
        self.assertIn("no-store", response.headers["cache-control"])

    def test_forged_identity(self):
        response = self.post(headers={"x-nepse-subject": "admin", "Authorization": "Bearer " + os.environ["NEPSE_BROKER_RESEARCH_TOKEN"]})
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

    def test_validation_errors_are_private_and_do_not_echo_nonfinite_input(self):
        extra = self.post({**self.payload, "trusted_eligible": True})
        self.assertEqual(extra.status_code, 422)
        self.assertIn("no-store", extra.headers["cache-control"])
        self.assertTrue(any(error["loc"][-1] == "trusted_eligible" for error in extra.json()["detail"]))
        self.assertTrue(all("input" not in error and "ctx" not in error for error in extra.json()["detail"]))
        nonfinite = self.client.post(
            "/v1/research/horizon-screen",
            content=b'{"symbol":"NABIL","horizon":"swing","decision_cutoff":NaN,"evidence_record_ids":["' + b"a" * 64 + b'"]}',
            headers={**self.headers, "content-type": "application/json"},
        )
        self.assertEqual(nonfinite.status_code, 422, nonfinite.text)
        self.assertIn("no-store", nonfinite.headers["cache-control"])
        self.assertNotIn("NaN", nonfinite.text)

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
        self.assertEqual(response.json()["evidence_count"], 0)
        self.assertEqual(response.json()["evidence"], [])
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

    def provider_response(self, **changes):
        from app.buy_qualification import _REQUIRED_GATES
        return dict({"reason": "production_gate_mapping_not_qualified",
                     "named_gate_research": {name: "unavailable" for name in _REQUIRED_GATES},
                     "evidence_count": 1,
                     "price_history_last_session": None,
                     "latest_verified_session": None,
                     "price_history_coverage_status": None}, **changes)

    def post_with_provider(self, result=None, error=None, payload=None, headers=None):
        from app.reviewed_risk_provider import ReviewedRiskProvider
        provider = object.__new__(ReviewedRiskProvider)
        with patch.object(app.state, "reviewed_risk_provider", provider, create=True):
            with patch.object(ReviewedRiskProvider, "evaluate", return_value=result,
                              side_effect=error) as evaluate:
                response = self.post(payload=payload, headers=headers)
                return response, evaluate.call_count

    def assert_provider_denied(self, result=None, error=None):
        response, count = self.post_with_provider(result=result, error=error)
        self.assertEqual(count, 1)
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["reason"], "trusted_server_evidence_unavailable")
        self.assertEqual(data["evidence_count"], 0)
        self.assertEqual(data["decision"], "NO_TRADE")
        self.assertFalse(data["buy_authorized"])
        self.assertFalse(data["production_eligible"])
        self.assertIn("no-store", response.headers["cache-control"])

    def test_provider_valid_response_projection(self):
        response, count = self.post_with_provider(self.provider_response(
            reviewer_keys="synthetic-secret", decision="BUY", buy_authorized=True,
            production_eligible=True, symbol="OTHER", probability=1))
        self.assertEqual(count, 1)
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["reason"], "production_gate_mapping_not_qualified")
        self.assertEqual(set(data["named_gate_research"].values()), {"unavailable"})
        self.assertEqual(data["symbol"], "NABIL")
        self.assertIsNone(data["price_history_last_session"])
        self.assertIsNone(data["latest_verified_session"])
        self.assertEqual(data["decision"], "NO_TRADE")
        self.assertFalse(data["buy_authorized"])
        self.assertFalse(data["production_eligible"])
        self.assertNotIn("reviewer_keys", data)
        self.assertNotIn("probability", data)
        self.assertNotIn("synthetic-secret", response.text)

    def test_provider_projects_validated_price_history_session_metadata(self):
        result = self.provider_response(
            price_history_last_session="2026-01-09",
            latest_verified_session="2026-01-10",
            price_history_coverage_status="stale_or_unverified",
        )
        response, count = self.post_with_provider(result=result)
        self.assertEqual(count, 1)
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data["price_history_last_session"], "2026-01-09")
        self.assertEqual(data["latest_verified_session"], "2026-01-10")
        self.assertEqual(data["price_history_coverage_status"], "stale_or_unverified")

    def test_provider_rejects_malformed_price_history_session_metadata(self):
        for result in (
            self.provider_response(price_history_last_session="2026-02-30"),
            self.provider_response(latest_verified_session=123),
            self.provider_response(price_history_coverage_status="pass"),
        ):
            with self.subTest(result=result):
                response, count = self.post_with_provider(result=result)
                self.assertEqual(count, 1)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["reason"],
                                 "trusted_server_evidence_unavailable")
                self.assertFalse(response.json()["buy_authorized"])

    def test_provider_signed_session_denials_preserve_specific_reason(self):
        for reason in ("signed_session_date_after_cutoff", "invalid_signed_session_date"):
            with self.subTest(reason=reason):
                response, count = self.post_with_provider(
                    result=self.provider_response(reason=reason)
                )
                self.assertEqual(count, 1)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["reason"], reason)
                self.assertEqual(response.json()["decision"], "NO_TRADE")
                self.assertFalse(response.json()["buy_authorized"])

    def test_provider_unknown_reason_denied(self):
        self.assert_provider_denied(self.provider_response(reason="/private/synthetic-key"))

    def test_provider_missing_gate_denied(self):
        result = self.provider_response()
        result["named_gate_research"].pop(next(iter(result["named_gate_research"])))
        self.assert_provider_denied(result)

    def test_provider_extra_gate_denied(self):
        result = self.provider_response()
        result["named_gate_research"]["unrecognized"] = "pass"
        self.assert_provider_denied(result)

    def test_provider_invalid_gate_status_denied(self):
        for value in ("BUY", True, None, {}, []):
            result = self.provider_response()
            result["named_gate_research"][next(iter(result["named_gate_research"]))] = value
            self.assert_provider_denied(result)

    def test_provider_invalid_count_denied(self):
        for value in (-1, 2, True, "1", None, 1.0):
            self.assert_provider_denied(self.provider_response(evidence_count=value))

    def test_provider_zero_evidence_pass_denied(self):
        result = self.provider_response(evidence_count=0)
        result["named_gate_research"][next(iter(result["named_gate_research"]))] = "pass"
        self.assert_provider_denied(result)

    def test_provider_malformed_result_denied(self):
        for value in (None, [], "invalid", {}):
            self.assert_provider_denied(value)

    def test_provider_exception_details_not_exposed(self):
        for error in (OverflowError("synthetic-secret"), RecursionError("synthetic-secret")):
            self.assert_provider_denied(error=error)

    def test_provider_not_called_without_auth_or_for_future_cutoff(self):
        response, count = self.post_with_provider(self.provider_response(), headers={})
        self.assertEqual(response.status_code, 401)
        self.assertEqual(count, 0)
        response, count = self.post_with_provider(self.provider_response(),
            payload={**self.payload, "decision_cutoff": "2099-01-01T00:00:00Z"})
        self.assertEqual(count, 0)
        self.assertEqual(response.json()["reason"], "future_cutoff")

