"""P0 regression tests: unauthenticated development is an explicit opt-in.

Confirmed defects: an unset ``NEPSE_DEPLOYMENT_MODE`` skipped the perimeter in
any process that did not declare production, and staging declared through
``ENVIRONMENT`` was not treated as a secured environment, so
``development`` + ``ENVIRONMENT=staging`` served anonymous responses.
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import main

SECRET = "k" * 40
ADMIN = "admin@example.com"
ADMIN_HEADERS = {"x-nepse-proxy-secret": SECRET, "x-nepse-subject": ADMIN}
CSV = b"symbol,date,open,high,low,close,volume\nNABIL,2025-01-02,10,12,9,11,100\n"

ALLOW = main.ALLOW_UNAUTHENTICATED_DEVELOPMENT_ENV
ENVIRONMENT_KEYS = (
    "NEPSE_DEPLOYMENT_MODE", "NEPSE_ENVIRONMENT", "NEPSE_ENV",
    "APP_ENV", "ENVIRONMENT", "NEPSE_PRODUCTION",
)
DEVELOPMENT_MODES = ("development", "dev", "local", "test")


class AuthGateOptInTests(unittest.TestCase):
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
        self.client = TestClient(main.app, raise_server_exceptions=False)

    def _configure(self, mode=None, allow="", **extra):
        values = {key: "" for key in ENVIRONMENT_KEYS}
        values[ALLOW] = allow
        if mode is not None:
            values["NEPSE_DEPLOYMENT_MODE"] = mode
        values.update(extra)
        return patch.dict(os.environ, values)

    def _assert_anonymous_rejected(self):
        self.assertEqual(self.client.get("/health").status_code, 200)
        self.assertEqual(self.client.get("/v1/symbols").status_code, 401)
        self.assertEqual(self.client.get("/v1/imports").status_code, 401)
        self.assertEqual(
            self.client.post(
                "/v1/ingest/csv", files={"file": ("x.csv", CSV, "text/csv")}
            ).status_code,
            401,
        )

    def test_unset_mode_requires_authentication_by_default(self):
        with self._configure():
            self._assert_anonymous_rejected()

    def test_development_modes_require_the_explicit_opt_in(self):
        for mode in DEVELOPMENT_MODES:
            with self.subTest(mode=mode):
                with self._configure(mode):
                    self._assert_anonymous_rejected()

    def test_opt_in_restores_the_local_development_contract(self):
        for value in ("1", "true", "yes", "on"):
            with self.subTest(opt_in=value):
                with self._configure("development", allow=value):
                    self.assertEqual(self.client.get("/v1/symbols").status_code, 200)

    def test_opt_in_cannot_enable_anonymous_staging(self):
        for key in ("NEPSE_ENVIRONMENT", "NEPSE_ENV", "APP_ENV", "ENVIRONMENT"):
            for value in ("staging", "stage", "qa", "preprod", "production"):
                with self.subTest(signal=key, value=value):
                    with self._configure(
                        "development", allow="1", **{key: value}
                    ):
                        self._assert_anonymous_rejected()

    def test_gate_decisions_do_not_leak_between_scenarios(self):
        # Each block asserts its own contract from a clean environment, so a
        # passing development opt-in cannot mask a later production check.
        scenarios = (
            ({}, 401),
            ({"mode": "development"}, 401),
            ({"mode": "development", "allow": "1"}, 200),
            ({"mode": "staging"}, 401),
            ({"mode": "production"}, 401),
            ({"mode": "development", "allow": "1",
              "NEPSE_ENVIRONMENT": "staging"}, 401),
            ({}, 401),
        )
        for options, expected in scenarios:
            with self.subTest(options=options, expected=expected):
                with self._configure(**options):
                    self.assertEqual(
                        self.client.get("/v1/symbols").status_code, expected
                    )

    def test_authenticated_operator_still_reaches_staging(self):
        with self._configure(
            "development", allow="1", NEPSE_ENVIRONMENT="staging"
        ):
            self.assertEqual(
                self.client.get("/v1/symbols", headers=ADMIN_HEADERS).status_code, 200
            )
            response = self.client.post(
                "/v1/ingest/csv",
                files={"file": ("x.csv", CSV, "text/csv")},
                headers=ADMIN_HEADERS,
            )
            self.assertEqual(response.status_code, 200, response.text)


if __name__ == "__main__":
    unittest.main()
