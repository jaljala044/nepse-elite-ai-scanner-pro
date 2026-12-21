import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import owner_staging_proxy as proxy  # noqa: E402


class OwnerStagingProxyPolicyTests(unittest.TestCase):
    def setUp(self):
        self.handler = object.__new__(proxy.Handler)

    def test_only_explicit_read_compute_post_routes_are_forwarded(self):
        self.assertTrue(self.handler._mutation_allowed("POST", "/v1/scan"))
        self.assertTrue(self.handler._mutation_allowed(
            "POST", "/v1/research/backtest-dashboard"))
        self.assertFalse(self.handler._mutation_allowed(
            "POST", "/v1/research/signal-freeze"))
        self.assertFalse(self.handler._mutation_allowed(
            "POST", "/v1/research/signal-outcome"))
        self.assertFalse(self.handler._mutation_allowed(
            "POST", "/v1/research/consumer/import"))
        self.assertFalse(self.handler._mutation_allowed(
            "POST", "/v1/research/anything"))
        self.assertFalse(self.handler._mutation_allowed(
            "DELETE", "/v1/research/backtest-dashboard"))

    def test_client_cannot_override_trusted_subject_or_proxy_secret(self):
        headers = proxy.trusted_upstream_headers({
            "Host": "attacker.test",
            "Authorization": "Basic forged",
            "x-nepse-subject": "other-owner",
            "X-Nepse-Subject": "second-owner",
            "x-nepse-proxy-secret": "attacker-secret",
            "Content-Type": "application/json",
            "Connection": "close",
        }, subject="owner-review", proxy_secret="server-secret")
        lower = {k.lower(): v for k, v in headers.items()}
        self.assertEqual(lower["x-nepse-subject"], "owner-review")
        self.assertEqual(lower["x-nepse-proxy-secret"], "server-secret")
        self.assertNotIn("authorization", lower)
        self.assertNotIn("host", lower)
        self.assertEqual(lower["content-type"], "application/json")


if __name__ == "__main__":
    unittest.main()
