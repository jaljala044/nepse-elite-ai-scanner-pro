import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from app.main import app
from app import agent7_candle_runtime as c


class Agent7RuntimeTest(unittest.TestCase):
    def setUp(self):
        # Keep cache state isolated between tests, and preserve the
        # environment isolation that the original setup already provided.
        from app import runtime_cache as rc
        rc._store.clear()
        rc._store_order.clear()
        rc._inflight.clear()
        self.env = patch.dict(
            os.environ,
            {k: v for k, v in os.environ.items()
             if k != "NEPSE_T17_EVIDENCE_ROOT"},
            clear=True,
        )
        self.env.start()
        self.addCleanup(self.env.stop)

    def test_actual_session_and_intervals(self):
        for sym, sid in (("NABIL", "131"), ("ADBL", "397")):
            for interval in ("5m", "15m", "30m", "60m", "SESSION"):
                r = c.report(sym, sid, interval=interval)
                self.assertTrue(r.get("session_totals_reconciled"), r)
                self.assertEqual(r["observed_buckets"], len(r["rows"]) + r["withheld_ambiguous_buckets"])
                self.assertFalse(r["certified"])
                self.assertEqual(r["admitted_records"], 0)
                self.assertTrue(all(v["ambiguous_ties"] == 0 for v in r["rows"]))
                self.assertTrue(all(v["interval"] == interval for v in r["rows"]))
                self.assertEqual(r["candle_sha256"], "c8a146781c3fd5dedb0ac8d437945a7e49a0df54c418283956ef2f0e6ab376cb")
            self.assertTrue(c.report(sym, sid)["rows"])

    def test_fail_closed(self):
        self.assertEqual(c.report("NABIL", "131", interval="1m")["reasons"], ["unsupported_interval"])
        self.assertEqual(c.report("NABIL", "397")["rows"], [])
        self.assertEqual(c.report("NABIL", "131", source="../hf")["rows"], [])
        with tempfile.TemporaryDirectory() as td, patch.dict(os.environ, {"NEPSE_T17_EVIDENCE_ROOT": td}):
            self.assertEqual(c.report("NABIL", "131")["reasons"], ["pinned_payload_not_mounted"])
        with patch.object(c, "MANIFEST_SHA256", "0" * 64):
            self.assertEqual(c.report("NABIL", "131")["rows"], [])

    def test_http_principal(self):
        with patch.dict(os.environ, {"NEPSE_PROXY_SECRET": "x" * 40, "NEPSE_DEPLOYMENT_MODE": "private"}), TestClient(app) as client:
            endpoint = "/v1/research/intraday/NABIL"
            self.assertEqual(client.get(endpoint).status_code, 401)
            r = client.get(endpoint, headers={"x-nepse-proxy-secret": "x" * 40, "x-nepse-subject": "fixture"})
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.json()["rows"], r.json())
            self.assertFalse(r.json()["production_promotion_allowed"])
            # unknown symbol -> 404; unsupported interval -> honest UNAVAILABLE
            self.assertEqual(client.get("/v1/research/intraday/ZZZZUNKNOWN", headers={"x-nepse-proxy-secret": "x" * 40, "x-nepse-subject": "fixture"}).status_code, 404)
            r = client.get(endpoint + "?interval=1m", headers={"x-nepse-proxy-secret": "x" * 40, "x-nepse-subject": "fixture"})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["reasons"], ["unsupported_interval"])
