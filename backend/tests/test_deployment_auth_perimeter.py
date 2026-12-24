"""Regression tests for the deployment authentication perimeter.

The old gate authenticated only when NEPSE_DEPLOYMENT_MODE was exactly
"private"; production, staging, unset and misspelled values failed open.
"""
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app

SECRET = "test-proxy-secret-" + ("x" * 40)
HEADERS = {
    "x-nepse-proxy-secret": SECRET,
    "x-nepse-subject": "nabil-test-user",
}
ENV_KEYS = (
    "NEPSE_DEPLOYMENT_MODE", "NEPSE_ENVIRONMENT", "NEPSE_ENV",
    "APP_ENV", "ENVIRONMENT", "NEPSE_PRODUCTION",
    "NEPSE_ALLOW_UNAUTHENTICATED_DEVELOPMENT",
)


class DeploymentAuthPerimeterTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app, raise_server_exceptions=False)
        self.clean_env = patch.dict(os.environ, {
            key: "" for key in ENV_KEYS
        } | {"NEPSE_PROXY_SECRET": SECRET})
        self.clean_env.start()
        self.addCleanup(self.clean_env.stop)

    def _request_environment(self, **values):
        env = {key: "" for key in ENV_KEYS}
        env.update(values)
        return patch.dict(os.environ, env)

    def test_unset_and_unknown_modes_fail_closed_for_history(self):
        for mode in ("", "production", "prod", "staging", "Private ", "typo"):
            with self.subTest(mode=mode):
                with self._request_environment(NEPSE_DEPLOYMENT_MODE=mode):
                    self.assertEqual(self.client.get("/health").status_code, 200)
                    response = self.client.get("/v1/data/NABIL")
                    self.assertEqual(response.status_code, 401)
                    self.assertEqual(response.headers.get("Cache-Control"),
                                     "private, no-store, max-age=0")

    def test_staging_environment_overrides_development_opt_in(self):
        with self._request_environment(
            NEPSE_DEPLOYMENT_MODE="development",
            NEPSE_ALLOW_UNAUTHENTICATED_DEVELOPMENT="1",
            ENVIRONMENT="staging",
        ):
            self.assertEqual(self.client.get("/v1/data/NABIL").status_code, 401)

    def test_development_requires_explicit_opt_in(self):
        with self._request_environment(NEPSE_DEPLOYMENT_MODE="development"):
            self.assertEqual(self.client.get("/v1/data/NABIL").status_code, 401)
        with self._request_environment(
            NEPSE_DEPLOYMENT_MODE="development",
            NEPSE_ALLOW_UNAUTHENTICATED_DEVELOPMENT="1",
        ):
            self.assertNotEqual(self.client.get("/v1/data/NABIL").status_code, 401)

    def test_authenticated_user_passes_perimeter(self):
        with self._request_environment(NEPSE_DEPLOYMENT_MODE="production"):
            response = self.client.get("/v1/data/NABIL", headers=HEADERS)
            self.assertNotEqual(response.status_code, 401)

    def test_backend_market_route_requires_proxy_identity_in_production(self):
        # Public access is provided by the Caddy edge, not direct backend access.
        with self._request_environment(NEPSE_DEPLOYMENT_MODE="production"):
            self.assertEqual(self.client.get("/v1/market-health").status_code, 401)
            response = self.client.get("/v1/market-health", headers=HEADERS)
            self.assertEqual(response.status_code, 200)

    def test_explicit_development_opt_in_allows_direct_public_market_read(self):
        with self._request_environment(
            NEPSE_DEPLOYMENT_MODE="development",
            NEPSE_ALLOW_UNAUTHENTICATED_DEVELOPMENT="1",
        ):
            self.assertEqual(self.client.get("/v1/market-health").status_code, 200)


if __name__ == "__main__":
    unittest.main()
