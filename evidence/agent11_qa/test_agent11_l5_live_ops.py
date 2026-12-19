"""Agent 11 — OPS-01/02/19/33 live-provider fault injection.

Targets Agent 9 live_market module @584ee5a3 (PR #566 successor).
Controlled local injection: dead port, hanging/malformed local HTTP
server, subprocess kill — never touches the real provider for failure
cases; recovery verified against the real provider once.
"""
import json
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

A9 = Path("/Users/mac/Desktop/Nepse Elite V3.01/scanner-a9-wt/backend")
sys.path.insert(0, str(A9))
from app import live_market as lm  # noqa: E402

REAL_BASE = lm.BASE
DEAD = "http://127.0.0.1:1"          # discard-ish: connection refused


class _Handler(BaseHTTPRequestHandler):
    mode = "malformed"

    def do_GET(self):
        if self.mode == "malformed":
            body = b"{this is not json"
        elif self.mode == "hang":
            time.sleep(40)
            body = b"{}"
        else:
            body = b'{"ok": true}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def log_message(self, *a):
        pass


class TestProviderUnavailable(unittest.TestCase):
    """OPS-02 / OPS-33 — provider unreachable."""

    def setUp(self):
        lm.BASE = DEAD
        lm._cache.clear()
        lm._errors.clear()

    def tearDown(self):
        lm.BASE = REAL_BASE
        lm._cache.clear()
        lm._errors.clear()

    def test_dead_provider_returns_unavailable_marker(self):
        p = lm._payload("status.json")
        self.assertEqual(p["status"], "unavailable")
        self.assertIn("reason", p)

    def test_refresh_reports_errors_no_exception(self):
        r = lm.refresh(force=True)
        self.assertTrue(r["refreshed"])
        self.assertTrue(all(v != "ok" for v in r["results"].values()))

    def test_stale_cache_served_on_provider_loss(self):
        # prime cache with real provider
        lm.BASE = REAL_BASE
        lm._cache.clear(); lm._errors.clear()
        data, err, _ = lm._get("market/status.json", 9999)
        self.assertIsNotNone(data)
        self.assertIsNone(err)
        # kill provider; TTL still fresh -> cache hit path
        lm.BASE = DEAD
        data2, err2, age = lm._get("market/status.json", 9999)
        self.assertIsNotNone(data2)
        # force refetch (ttl=0) -> error but stale payload returned
        data3, err3, age3 = lm._get("market/status.json", 0.0)
        self.assertIsNotNone(data3)          # stale served
        self.assertIsNotNone(err3)           # error surfaced
        self.assertGreaterEqual(age3, 0)


class TestMalformedProviderResponse(unittest.TestCase):
    """OPS-01-adjacent — malformed/truncated provider payload."""

    @classmethod
    def setUpClass(cls):
        cls.srv = HTTPServer(("127.0.0.1", 0), _Handler)
        cls.port = cls.srv.server_address[1]
        cls.th = threading.Thread(target=cls.srv.serve_forever,
                                  daemon=True)
        cls.th.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def setUp(self):
        _Handler.mode = "malformed"
        lm.BASE = f"http://127.0.0.1:{self.port}/data"
        lm._cache.clear(); lm._errors.clear()

    def tearDown(self):
        lm.BASE = REAL_BASE
        lm._cache.clear(); lm._errors.clear()

    def test_malformed_json_fails_closed(self):
        data, err, _ = lm._get("market/status.json", 0.0)
        self.assertIsNone(data)
        self.assertIsNotNone(err)
        p = lm._payload("status.json")
        self.assertEqual(p["status"], "unavailable")

    def test_malformed_does_not_poison_cache(self):
        lm._cache["market/status.json"] = (time.monotonic(), {"good": 1})
        data, err, _ = lm._get("market/status.json", 0.0)
        self.assertEqual(data, {"good": 1})   # stale served
        self.assertIsNotNone(err)

    def test_interrupted_fetch_no_partial_state(self):
        # subprocess killed mid-fetch -> RuntimeError captured,
        # _cache/_provenance untouched (capture_output is atomic)
        import subprocess
        orig = subprocess.run
        def boom(*a, **k):
            raise subprocess.TimeoutExpired(cmd="curl", timeout=35)
        subprocess.run = boom
        try:
            data, err, _ = lm._get("market/indices.json", 0.0)
        finally:
            subprocess.run = orig
        self.assertIsNone(data)
        self.assertIn("TimeoutExpired", err)
        self.assertNotIn("market/indices.json", lm._provenance)


class TestReconnection(unittest.TestCase):
    """OPS-19 — recovery after provider outage (data layer)."""

    def test_recovery_after_outage(self):
        lm.BASE = DEAD
        lm._cache.clear(); lm._errors.clear()
        d1, e1, _ = lm._get("market/status.json", 0.0)
        self.assertIsNone(d1); self.assertIsNotNone(e1)
        # provider returns
        lm.BASE = REAL_BASE
        d2, e2, _ = lm._get("market/status.json", 0.0)
        self.assertIsNotNone(d2)
        self.assertIsNone(e2)
        self.assertNotIn("market/status.json", lm._errors)


if __name__ == "__main__":
    unittest.main(verbosity=2)
