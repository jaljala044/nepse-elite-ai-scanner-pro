from __future__ import annotations

import unittest

from scripts.owner_staging_proxy import (
    Handler, READ_COMPUTE_POST_PATHS, _forwarded_headers, _upstream_target,
)


class OwnerStagingProxySecurityTests(unittest.TestCase):
    def setUp(self):
        self.handler = Handler.__new__(Handler)

    def test_post_allowlist_rejects_persistent_research_operations(self):
        for path in (
            "/v1/research/signal-freeze",
            "/v1/research/signal-outcome",
            "/v1/research/consumer/import",
            "/v1/research/consumer/activate",
            "/v1/research/consumer/rollback",
            "/v1/ingest/csv",
            "/v1/imports",
        ):
            with self.subTest(path=path):
                self.assertFalse(self.handler._mutation_allowed("POST", path))
        for path in READ_COMPUTE_POST_PATHS:
            with self.subTest(path=path):
                self.assertTrue(self.handler._mutation_allowed("POST", path))

    def test_non_post_mutations_are_rejected(self):
        for method in ("PUT", "PATCH", "DELETE"):
            with self.subTest(method=method):
                self.assertFalse(self.handler._mutation_allowed(method, "/v1/research/broker-context"))
        self.assertTrue(self.handler._mutation_allowed("GET", "/v1/account/watchlist"))
        self.assertTrue(self.handler._mutation_allowed("HEAD", "/health"))
        self.assertTrue(self.handler._mutation_allowed("OPTIONS", "/v1/research/readiness"))

    def test_client_identity_and_authorization_headers_are_never_forwarded(self):
        forwarded = _forwarded_headers({
            "Accept": "application/json",
            "Authorization": "Basic attacker",
            "x-nepse-subject": "victim",
            "X-Nepse-Subject": "victim-2",
            "X-Nepse-Proxy-Secret": "attacker-secret",
            "Connection": "keep-alive",
        })
        self.assertEqual(forwarded, {"Accept": "application/json"})

    def test_upstream_must_be_loopback(self):
        self.assertEqual(_upstream_target("127.0.0.1:8000"), ("127.0.0.1", 8000))
        self.assertEqual(_upstream_target("127.0.0.1"), ("127.0.0.1", 80))
        self.assertEqual(_upstream_target("[::1]"), ("::1", 80))
        self.assertEqual(_upstream_target("localhost:8000"), ("localhost", 8000))
        self.assertEqual(_upstream_target("[::1]:8000"), ("::1", 8000))
        for value in ("example.com:8000", "192.168.1.5:8000", "127.0.0.1:0", "[::1]:0", "localhost:0", "127.0.0.1:99999"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    _upstream_target(value)


if __name__ == "__main__":
    unittest.main()
