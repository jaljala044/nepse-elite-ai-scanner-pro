"""Agent 12 Phase 7 — deployment-level authentication and network isolation.

Application tests cannot prove the deployment terminates identity correctly.
These tests pin the checked-in deployment configuration:

* the Caddy staging proxy strips client-supplied identity/secret headers
  before it injects the trusted values;
* both compose files publish the API on loopback only, so the backend is not
  directly reachable from another host;
* the container command starts under umask 077;
* the backend still refuses private routes with no proxy contract.

They complement, and do not replace, a live staging verification.
"""
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import main

ROOT = Path(__file__).resolve().parents[2]


def read(relative):
    return (ROOT / relative).read_text(encoding="utf-8")


class ReverseProxyConfigurationTests(unittest.TestCase):
    def test_caddy_strips_client_identity_headers_before_injection(self):
        config = read("deploy/staging/Caddyfile.example")
        for header in ("X-Nepse-Proxy-Secret", "X-Nepse-Subject"):
            strip = re.search(
                rf"request_header\s+-{re.escape(header)}\b", config)
            self.assertIsNotNone(strip, f"{header} is not stripped")
            inject = re.search(
                rf"header_up\s+{re.escape(header)}\s+\{{", config)
            self.assertIsNotNone(inject, f"{header} is not injected")
            # Stripping must happen in the handled block, before the proxy.
            handled = config.index("handle {")
            proxy = config.index("reverse_proxy", handled)
            self.assertLess(config.index(strip.group(0)), proxy)

    def test_health_route_does_not_receive_identity(self):
        config = read("deploy/staging/Caddyfile.example")
        health = config[config.index("@health path /health"):config.index("handle {")]
        self.assertNotIn("header_up", health)
        self.assertNotIn("X-Nepse-Subject", health)

    def test_compose_publishes_api_on_loopback_only(self):
        for relative in ("compose.yaml", "deploy/staging/compose.staging.yaml"):
            config = read(relative)
            self.assertIn("127.0.0.1:8000:8000", config, relative)
            for broad in ('"0.0.0.0:8000:8000"', '"8000:8000"',
                          "- 8000:8000", "- \"8000:8000\""):
                self.assertNotIn(broad, config, relative)

    def test_container_command_sets_private_umask(self):
        dockerfile = read("backend/Dockerfile")
        self.assertIn("umask 077", dockerfile)
        self.assertIn("exec uvicorn", dockerfile)


class DirectBackendRefusalTests(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmpdir.cleanup)
        self.tmp = os.path.join(self.tmpdir.name, "private")
        env = patch.dict(os.environ, {
            "NEPSE_DEPLOYMENT_MODE": "production",
            "NEPSE_ALLOW_UNAUTHENTICATED_DEVELOPMENT": "",
            "NEPSE_API_DATABASE": os.path.join(self.tmp, "market.duckdb"),
            "NEPSE_PRIVATE_DB": os.path.join(self.tmp, "accounts.sqlite3"),
            "NEPSE_PORTFOLIO_DB": os.path.join(self.tmp, "portfolios.sqlite3"),
            "NEPSE_PROXY_SECRET": "p7-" + "s" * 44,
            "NEPSE_PRIVATE_DB_ALLOW_SHARED_PARENT": "1",
        })
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(main.app, raise_server_exceptions=False)

    def test_private_routes_refuse_requests_without_proxy_headers(self):
        for route in ("/v1/portfolios", "/v1/account/watchlist", "/v1/imports"):
            with self.subTest(route=route):
                reply = self.client.get(route)
                self.assertIn(reply.status_code, (401, 403))
                self.assertNotIn("accounts.sqlite3", reply.text)

    def test_partial_proxy_contract_is_refused(self):
        reply = self.client.get(
            "/v1/portfolios",
            headers={"x-nepse-proxy-secret": "p7-" + "s" * 44})
        self.assertEqual(reply.status_code, 401)

    def test_health_stays_public(self):
        self.assertEqual(self.client.get("/health").status_code, 200)


if __name__ == "__main__":
    unittest.main()
