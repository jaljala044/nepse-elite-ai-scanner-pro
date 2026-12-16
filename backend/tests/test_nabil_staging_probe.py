"""Standard-library regression tests for the read-only NABIL staging probe."""
import importlib.util
import io
import json
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("nabil_probe", Path(__file__).resolve().parents[1] / "tools" / "qualify_nabil_staging_auth.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


class Response(io.BytesIO):
    status = 200

    def __init__(self, payload, cache="private, no-store", content_type="application/json"):
        super().__init__(json.dumps(payload).encode())
        self.headers = Message()
        self.headers["Cache-Control"] = cache
        self.headers["Content-Type"] = content_type


class ProbeTests(unittest.TestCase):
    def payload(self):
        return {"symbol": "NABIL", "status": "RESEARCH_ONLY", "research_only": True,
                "certified": False, "production_eligible": False,
                "production_promotion_allowed": False, "admitted_records": 0}

    def read(self, payload, cache="private, no-store", content_type="application/json"):
        with patch.object(probe.urllib.request, "build_opener") as opener:
            opener.return_value.open.return_value = Response(payload, cache, content_type)
            return probe.request("https://example.invalid", "Basic fixture")

    def test_valid_candidate(self):
        result = self.read(self.payload())
        self.assertTrue(probe._route_contract("candidate_history", result))
        self.assertTrue(result["private_no_store"])

    def test_malformed_statuses(self):
        for status in ([], {}, None, False, 12, "OK", "unexpected"):
            with self.subTest(status=status):
                self.assertFalse(probe._route_contract("candidate_history", self.read({**self.payload(), "status": status})))

    def test_research_policy(self):
        for key, value in (("research_only", False), ("production_eligible", True),
                           ("certified", True), ("production_promotion_allowed", True), ("admitted_records", 1),
                           ("admitted_records", False)):
            with self.subTest(key=key, value=value):
                self.assertFalse(probe._route_contract("candidate_history", self.read({**self.payload(), key: value})))

    def test_no_arbitrary_keys_or_headers(self):
        result = self.read({**self.payload(), "sensitive-key": "sensitive-value"},
                           "private, x-no-store, sensitive-header", "application/json; sensitive-param")
        self.assertNotIn("sensitive", json.dumps(result))
        self.assertFalse(result["private_no_store"])

    def test_protocol_errors_return_fixed_metadata(self):
        with patch.object(probe.urllib.request, "build_opener") as opener:
            opener.return_value.open.side_effect = probe.http.client.HTTPException("synthetic-failure-detail")
            result = probe.request("https://example.invalid", "Basic fixture")
        self.assertEqual(result, {"status": "TRANSPORT_ERROR", "error_type": "HTTP_PROTOCOL_ERROR"})

    def test_named_probe_refuses_redirects(self):
        self.assertIsNone(probe.RejectRedirects().redirect_request(
            None, None, 302, None, None, "https://example.invalid/other"))

    def test_cache_exact(self):
        for cache in ("no-store", "private, x-no-store", "private, no-store=value", "public, private, no-store"):
            self.assertFalse(self.read(self.payload(), cache)["private_no_store"])
        self.assertTrue(self.read(self.payload(), "PRIVATE, NO-STORE")["private_no_store"])

    def test_wrong_media_type(self):
        self.assertFalse(probe._route_contract("candidate_history", self.read(self.payload(), content_type="text/html")))

    def test_structured_daily_404_only(self):
        result = self.read({**self.payload(), "status": "UNAVAILABLE"})
        result["status"] = 404
        self.assertTrue(probe._route_contract("daily_chart", result))
        self.assertFalse(probe._route_contract("candidate_history", result))
        self.assertFalse(probe._route_contract("daily_chart", {**result, "payload": {}}))


if __name__ == "__main__":
    unittest.main()
