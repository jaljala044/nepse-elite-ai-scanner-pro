"""Independent application tests: deployment-mode authentication perimeter.

Regression coverage for a fail-open defect: only the exact string ``private``
enabled the perimeter, so ``NEPSE_DEPLOYMENT_MODE=production`` (or any typo)
left ingest, market and scan routes unauthenticated.
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import main
from app.main import app

SECRET = "k" * 40
ADMIN = "admin@example.com"
ADMIN_HEADERS = {"x-nepse-proxy-secret": SECRET, "x-nepse-subject": ADMIN}

CSV = b"symbol,date,open,high,low,close,volume\nNABIL,2025-01-02,10,12,9,11,100\n"


class DeploymentModeGateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db_env = patch.dict(os.environ, {
            "NEPSE_API_DATABASE": str(Path(self.tmp.name) / "market.duckdb"),
            "NEPSE_PRIVATE_DB": str(Path(self.tmp.name) / "accounts.sqlite3"),
            "NEPSE_PROXY_SECRET": SECRET,
            "NEPSE_ADMIN_SUBJECTS": ADMIN,
        })
        self.db_env.start()
        self.addCleanup(self.db_env.stop)
        self.client = TestClient(app, raise_server_exceptions=False)

    def _with_mode(self, value, allow_anonymous=""):
        # Every gate signal is set explicitly so a developer shell's exported
        # variables (or a previous subTest) cannot leak into this scenario.
        values = {key: "" for key in (
            "NEPSE_ENVIRONMENT", "NEPSE_ENV", "APP_ENV", "ENVIRONMENT",
            "NEPSE_PRODUCTION",
        )}
        values["NEPSE_DEPLOYMENT_MODE"] = "" if value is None else value
        values["NEPSE_ALLOW_UNAUTHENTICATED_DEVELOPMENT"] = allow_anonymous
        manager = patch.dict(os.environ, values)
        manager.start()
        self.addCleanup(manager.stop)

    def test_unknown_deployment_mode_fails_closed(self):
        for mode in ("production", "prod", "staging", "Private ", "typo"):
            with self.subTest(mode=mode):
                self._with_mode(mode)
                self.assertEqual(self.client.get("/health").status_code, 200)
                self.assertEqual(self.client.get("/v1/symbols").status_code, 401)
                self.assertEqual(self.client.get("/v1/imports").status_code, 401)
                self.assertEqual(
                    self.client.post("/v1/scan", json={"symbols": ["NABIL"]}).status_code, 401
                )
                self.assertEqual(
                    self.client.post(
                        "/v1/ingest/csv", files={"file": ("x.csv", CSV, "text/csv")}
                    ).status_code,
                    401,
                )

    def test_authenticated_operator_still_reaches_protected_routes(self):
        self._with_mode("production")
        self.assertEqual(self.client.get("/v1/symbols", headers=ADMIN_HEADERS).status_code, 200)
        response = self.client.post(
            "/v1/ingest/csv",
            files={"file": ("x.csv", CSV, "text/csv")},
            headers=ADMIN_HEADERS,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["rows_accepted"], 1)

    def test_non_admin_operator_cannot_write_market_data(self):
        self._with_mode("production")
        headers = {"x-nepse-proxy-secret": SECRET, "x-nepse-subject": "analyst@example.com"}
        response = self.client.post(
            "/v1/ingest/csv", files={"file": ("x.csv", CSV, "text/csv")}, headers=headers
        )
        self.assertEqual(response.status_code, 403)

    def test_development_mode_requires_an_explicit_opt_in(self):
        for mode in (None, "development", "dev", "local", "test"):
            with self.subTest(mode=mode):
                self._with_mode(mode)
                self.assertEqual(self.client.get("/health").status_code, 200)
                self.assertEqual(self.client.get("/v1/symbols").status_code, 401)
        for mode in ("development", "dev", "local", "test"):
            with self.subTest(mode=mode, opted_in=True):
                self._with_mode(mode, allow_anonymous="1")
                self.assertEqual(self.client.get("/v1/symbols").status_code, 200)


class PublicShellGateTests(unittest.TestCase):
    """The PWA start_url and its shell stay public; nothing else does.

    The exemption is asserted directly so the case does not depend on whether
    a built frontend exists at import time.
    """

    def setUp(self):
        from starlette.requests import Request

        self.Request = Request
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.frontend = Path(self.tmp.name) / "public-build"
        self.frontend.mkdir()
        (self.frontend / "index.html").write_text("<html>shell</html>")
        (self.frontend / "app.js").write_text("console.log('shell')")
        env = patch.dict(os.environ, {
            "NEPSE_PUBLIC_FRONTEND": str(self.frontend),
        })
        env.start()
        self.addCleanup(env.stop)

    def _allowed(self, path, method="GET"):
        scope = {"type": "http", "method": method, "path": path,
                 "headers": [], "query_string": b""}
        return main._is_public_shell_asset(self.Request(scope))

    def test_mount_root_serves_the_public_shell(self):
        self.assertTrue(self._allowed("/terminal/"))
        self.assertTrue(self._allowed("/terminal/index.html"))
        self.assertTrue(self._allowed("/terminal/app.js"))
        self.assertTrue(self._allowed("/terminal/app.js", "HEAD"))

    def test_non_file_and_escaped_paths_remain_gated(self):
        self.assertFalse(self._allowed("/terminal/missing.js"))
        self.assertFalse(self._allowed("/terminal/../secret.txt"))
        self.assertFalse(self._allowed("/terminal/%2e%2e/secret.txt"))
        self.assertFalse(self._allowed("/terminal/app.js", "POST"))
        self.assertFalse(self._allowed("/v1/symbols"))


PRODUCTION_KEYS = (
    "NEPSE_DEPLOYMENT_MODE", "NEPSE_ENVIRONMENT", "NEPSE_ENV",
    "APP_ENV", "ENVIRONMENT", "NEPSE_PRODUCTION",
)


class ProductionEnvironmentGateTests(unittest.TestCase):
    """An unset or empty mode must not bypass auth in a production process."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {
            "NEPSE_API_DATABASE": str(Path(self.tmp.name) / "market.duckdb"),
            "NEPSE_PRIVATE_DB": str(Path(self.tmp.name) / "accounts.sqlite3"),
            "NEPSE_PROXY_SECRET": SECRET,
            "NEPSE_ADMIN_SUBJECTS": ADMIN,
        })
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(app, raise_server_exceptions=False)

    def _environment(self, mode=None, allow_anonymous="", **extra):
        values = {key: "" for key in PRODUCTION_KEYS}
        values["NEPSE_ALLOW_UNAUTHENTICATED_DEVELOPMENT"] = allow_anonymous
        if mode is not None:
            values["NEPSE_DEPLOYMENT_MODE"] = mode
        values.update(extra)
        return patch.dict(os.environ, values)

    def test_unset_or_empty_mode_fails_closed_in_production(self):
        for key, value in (
            ("NEPSE_ENVIRONMENT", "production"),
            ("NEPSE_ENV", "prod"),
            ("APP_ENV", "live"),
            ("ENVIRONMENT", "Production"),
            ("NEPSE_PRODUCTION", "1"),
        ):
            for mode in (None, ""):
                with self.subTest(signal=key, mode=mode):
                    with self._environment(mode, **{key: value}):
                        self.assertEqual(self.client.get("/health").status_code, 200)
                        self.assertEqual(self.client.get("/v1/symbols").status_code, 401)
                        self.assertEqual(self.client.get("/v1/imports").status_code, 401)
                        self.assertEqual(
                            self.client.post(
                                "/v1/ingest/csv",
                                files={"file": ("x.csv", CSV, "text/csv")},
                            ).status_code,
                            401,
                        )

    def test_development_mode_cannot_override_a_production_environment(self):
        with self._environment("development", NEPSE_ENVIRONMENT="production"):
            self.assertEqual(self.client.get("/v1/symbols").status_code, 401)

    def test_opted_in_development_contract_survives_without_production_signals(self):
        for mode in ("development", "dev", "local", "test"):
            with self.subTest(mode=mode):
                with self._environment(mode, allow_anonymous="1"):
                    self.assertEqual(self.client.get("/v1/symbols").status_code, 200)
        with self._environment("development", allow_anonymous="1",
                               NEPSE_ENVIRONMENT="development"):
            self.assertEqual(self.client.get("/v1/symbols").status_code, 200)


if __name__ == "__main__":
    unittest.main()
