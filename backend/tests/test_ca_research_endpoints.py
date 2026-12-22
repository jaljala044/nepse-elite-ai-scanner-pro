"""QA-A9-03 endpoint acceptance: real signed operator + proxy authentication.

Fixtures are synthetic and live in disposable external temp storage. No
actual source is admitted and no prices are adjusted or written.
"""
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.main import app
from app.research_trust import issue_operator_token

SECRET = "p" * 40
KEY = bytes.fromhex("ab" * 32)
KID = "k_" + hashlib.sha256(KEY).hexdigest()[:16]
CUT = "2026-03-05T00:00:00Z"
HISTORY = "/v1/research/corporate-actions/history"
ELIGIBILITY = "/v1/research/corporate-actions/eligibility"
IMPACT = "/v1/research/correction-impact"


def event(**kw):
    base = {
        "symbol": "AAA", "kind": "bonus", "status": "confirmed",
        "approval_status": "APPROVED",
        "source_tier": "primary_nepse_notice",
        "evidence_id": "ev-1",
        "document_sha256": "a" * 64,
        "ex_date": "2026-02-02",
        "effective_date": "2026-02-05",
        "announced_at": "2026-01-15T00:00:00Z",
        "available_at": "2026-02-01T00:00:00Z",
        "factor": "1.1",
        "evidence_class": "verified_store",
        "approval_attested": True,
    }
    base.update(kw)
    return base


class CorporateActionEndpointAcceptance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        keyring = self.root / "operator.json"
        keyring.write_text(json.dumps({"keys": [{
            "key_id": KID, "key_hex": KEY.hex(), "usage": "operator",
            "scopes": ["consumer:status", "consumer:import"],
        }]}))
        overrides = {
            "NEPSE_PROXY_SECRET": SECRET,
            "NEPSE_OPERATOR_KEYRING": str(keyring),
        }
        env = patch.dict(os.environ, overrides)
        env.start()
        self.addCleanup(env.stop)
        for name in ("NEPSE_CA_CORRECTION_LEDGER",
                     "NEPSE_CA_CORRECTION_LEDGER_SHA256"):
            original = os.environ.pop(name, None)
            self.addCleanup(lambda n=name, o=original:
                            os.environ.__setitem__(n, o)
                            if o is not None else os.environ.pop(n, None))
        self.client = TestClient(app)

    def headers(self, scope="consumer:status", proxy=True):
        token = issue_operator_token(KEY, KID, scope, ttl_seconds=600)
        headers = {"Authorization": "Bearer " + token}
        if proxy:
            headers.update({"x-nepse-proxy-secret": SECRET,
                            "x-nepse-subject": "qa-a9-03"})
        return headers

    def post_history(self, **kw):
        body = {"symbol": "AAA", "decision_time": CUT,
                "events": [event()]}
        body.update(kw)
        return self.client.post(HISTORY, json=body, headers=self.headers())

    def test_all_three_routes_registered(self):
        routes = {route.path for route in app.routes}
        self.assertTrue({HISTORY, ELIGIBILITY, IMPACT} <= routes)

    def test_dual_auth_scope_and_proxy_required_on_all_routes(self):
        routes = [
            ("post", HISTORY, {"symbol": "AAA", "decision_time": CUT,
                               "events": []}),
            ("post", ELIGIBILITY, {"decision_time": CUT, "event": event()}),
            ("get", IMPACT, None),
        ]
        for method, path, body in routes:
            with self.subTest(path=path):
                kwargs = {"json": body} if method == "post" else {
                    "params": {"decision_time": CUT, "symbol": "AAA"}}
                method_call = getattr(self.client, method)
                for headers in ({}, self.headers(proxy=False),
                                {"x-nepse-proxy-secret": SECRET,
                                 "x-nepse-subject": "qa-a9-03"},
                                self.headers(scope="consumer:import"),
                                {"Authorization": "Bearer nonsense",
                                 "x-nepse-proxy-secret": SECRET,
                                 "x-nepse-subject": "qa-a9-03"}):
                    response = method_call(path, headers=headers, **kwargs)
                    self.assertEqual(response.status_code, 401,
                                     (path, headers.keys(), response.text))
                ok = method_call(path, headers=self.headers(), **kwargs)
                self.assertEqual(ok.status_code, 200, (path, ok.text))
                self.assertEqual(ok.json()["admitted_records"], 0)

    def test_history_requires_explicit_availability_for_every_event(self):
        result = self.post_history(events=[
            event(evidence_id="known"),
            event(evidence_id="future", available_at="2026-07-01T00:00:00Z"),
            event(evidence_id="missing", available_at=None),
            event(evidence_id="naive", available_at="2026-03-01"),
            event(evidence_id="malformed", available_at="nope"),
        ])
        self.assertEqual(result.status_code, 200, result.text)
        body = result.json()
        self.assertEqual(body["status"], "RESEARCH_ONLY_UNVERIFIED")
        self.assertFalse(body["pit_qualified"])
        self.assertTrue(body["caller_availability_filter_applied"])
        self.assertEqual(body["event_count"], 1)
        self.assertEqual(body["future_dated_excluded"], 1)
        self.assertEqual(body["unknown_availability_excluded"], 3)
        self.assertEqual(body["events"][0]["evidence_id"], "known")
        self.assertEqual(body["events"][0]["evidence_class"], "caller_attested")
        self.assertFalse(body["events"][0]["approval_attested"])
        self.assertFalse(body["has_confirmed_effective_event"])
        self.assertTrue(body["ca_restricted"])
        self.assertFalse(body["adjustment_applied"])

    def test_quarantined_future_event_cannot_bypass_availability(self):
        # Both symbol and security_id may trigger an identity conflict,
        # but no quarantined post-cutoff observation may appear in history.
        response = self.post_history(events=[
            event(symbol="AAA", security_id="999",
                  available_at="2026-07-01T00:00:00Z")])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["event_count"], 0)
        self.assertEqual(response.json()["future_dated_excluded"], 1)

    def test_history_rejects_forged_authority_and_excessive_events(self):
        for injected in [
            {"verified_store": ["ev-1"]},
            {"independently_reviewed": True},
            {"clearance": {"evidence_class": "verified_store"}},
        ]:
            response = self.post_history(**injected)
            self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(self.post_history(events=[event()] * 1001).status_code,
                         422)

    def test_eligibility_never_accepts_caller_approval_or_price_adjustment(self):
        response = self.client.post(
            ELIGIBILITY, json={"event": event(), "decision_time": CUT},
            headers=self.headers())
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertFalse(data["eligible_for_adjustment_review"])
        self.assertFalse(data["adjustment_applied"])
        self.assertFalse(data["raw_price_series_mutated"])
        self.assertEqual(data["evidence_class"], "caller_attested")
        self.assertFalse(data["approval_attested"])
        self.assertEqual(data["price_basis"], "RAW_UNADJUSTED")
        self.assertEqual(data["admitted_records"], 0)
        for forged in ({"verified_store": ["ev-1"]},
                       {"independently_reviewed": True},
                       {"policy_version": "other"}):
            body = {"event": event(), "decision_time": CUT, **forged}
            self.assertEqual(
                self.client.post(ELIGIBILITY, json=body,
                                 headers=self.headers()).status_code, 422)

    def test_naive_malformed_and_future_decision_times_rejected(self):
        for bad in ("2026-03-05", "not-a-date", "2999-01-01T00:00:00Z"):
            with self.subTest(value=bad):
                self.assertEqual(self.post_history(decision_time=bad).status_code, 422)
                self.assertEqual(self.client.post(
                    ELIGIBILITY, json={"event": event(), "decision_time": bad},
                    headers=self.headers()).status_code, 422)
                self.assertEqual(self.client.get(
                    IMPACT, params={"symbol": "AAA", "decision_time": bad},
                    headers=self.headers()).status_code, 422)

    def test_correction_impact_missing_or_corrupt_pin_is_blocked(self):
        params = {"symbol": "AAA", "decision_time": CUT}
        missing = self.client.get(IMPACT, params=params,
                                  headers=self.headers())
        self.assertEqual(missing.status_code, 200)
        self.assertEqual(missing.json()["status"], "NOT_COMPUTABLE")
        self.assertEqual(
            missing.json()["reason"], "authenticated_correction_ledger_not_configured")
        ledger = self.root / "proposals.json"
        ledger.write_text(json.dumps({"requests": []}))
        os.environ["NEPSE_CA_CORRECTION_LEDGER"] = str(ledger)
        os.environ["NEPSE_CA_CORRECTION_LEDGER_SHA256"] = "0" * 64
        rejected = self.client.get(IMPACT, params=params,
                                   headers=self.headers())
        self.assertEqual(rejected.json()["reason"],
                         "correction_ledger_digest_mismatch")
        self.assertNotIn(str(self.root), rejected.text)
        self.assertEqual(rejected.json()["admitted_records"], 0)

    def test_pinned_ledger_reports_inventory_without_impact_deltas(self):
        ledger = self.root / "proposals.json"
        ledger.write_text(json.dumps({"requests": [{
            "symbol": "AAA", "trade_date": "2026-03-01",
            "affected_field": "close", "original_value": "100",
            "proposed_value": "120", "admission_status": "STAGED",
            "original_source_hash": "a" * 64,
            "replacement_source_hash": "b" * 64,
            "chronology_status": "session_verified",
            "lifecycle_eligibility": "in_scope_2015plus",
            "calendar_status": "VERIFIED_OPEN",
            "corporate_action_restrictions": "none",
            "price_basis": "raw",
            "value_binding": "PRIMARY_VALUE_MATCH",
            "replacement_verified": "VERIFIED_BYTES",
        }]}))
        os.environ["NEPSE_CA_CORRECTION_LEDGER"] = str(ledger)
        os.environ["NEPSE_CA_CORRECTION_LEDGER_SHA256"] = hashlib.sha256(
            ledger.read_bytes()).hexdigest()
        res = self.client.get(IMPACT, params={
            "symbol": "AAA", "decision_time": CUT,
            "session_date": "2026-03-01",
        }, headers=self.headers())
        self.assertEqual(res.status_code, 200, res.text)
        body = res.json()
        self.assertEqual(body["status"], "NOT_COMPUTABLE")
        self.assertEqual(body["reason"],
                         "corporate_action_clearance_not_independently_verified")
        self.assertEqual(body["ledger_integrity"], "SHA256_MATCH")
        self.assertEqual(body["corrections_accepted"], 1)
        self.assertFalse(body["adjustment_applied"])
        for forbidden in ("deltas", "abs_delta", "pct_delta",
                          "adjusted_close", "corrected_rows"):
            self.assertNotIn(forbidden, body)
        self.assertEqual(body["admitted_records"], 0)

    def test_invalid_correction_query_or_path_not_accepted(self):
        for params in [
            {"decision_time": CUT},
            {"decision_time": CUT, "symbol": "../../etc/passwd"},
            {"decision_time": CUT, "symbol": "AAA",
             "session_date": "2026-2-1"},
            {"decision_time": CUT, "symbol": "AAA",
             "generation": "../unsafe"},
        ]:
            response = self.client.get(IMPACT, params=params,
                                       headers=self.headers())
            self.assertEqual(response.status_code, 422, response.text)


if __name__ == "__main__":
    unittest.main()
