import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from app.main import app
from app.chart_preferences import factory_settings


class ChartPreferenceRouteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {
            "NEPSE_PRIVATE_DB": str(Path(self.tmp.name) / "accounts.sqlite3"),
            "NEPSE_PROXY_SECRET": "x" * 40,
        })
        self.env.start()
        self.client = TestClient(app)
        self.headers = {
            "x-nepse-proxy-secret": "x" * 40,
            "x-nepse-subject": "investor-1",
        }
        self.write_headers = {**self.headers, "Origin": "http://testserver"}

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    @staticmethod
    def snapshot():
        return {"schema_version": 1, "settings": factory_settings(), "layouts": []}

    def test_authentication_and_no_store(self):
        response = self.client.get("/v1/chart-preferences")
        self.assertEqual(response.status_code, 401)
        self.assertIn("no-store", response.headers.get("cache-control", ""))
        response = self.client.get("/v1/chart-preferences", headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["revision"], 0)
        self.assertRegex(response.json()["owner_key"], r"^[a-f0-9]{64}$")
        other = self.client.get("/v1/chart-preferences", headers={
            **self.headers, "x-nepse-subject": "investor-2"})
        self.assertNotEqual(response.json()["owner_key"], other.json()["owner_key"])
        self.assertIn("no-store", response.headers["cache-control"])

    def test_owner_scoped_read_write_and_delete(self):
        payload = {"expected_revision": 0, "snapshot": self.snapshot()}
        saved = self.client.put("/v1/chart-preferences", headers=self.write_headers, json=payload)
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()["revision"], 1)
        self.assertEqual(saved.json()["settings"], payload["snapshot"]["settings"])
        other = {**self.headers, "x-nepse-subject": "investor-2"}
        self.assertEqual(self.client.get("/v1/chart-preferences", headers=other).json()["revision"], 0)
        deleted = self.client.delete("/v1/chart-preferences", headers=self.write_headers)
        self.assertEqual(deleted.status_code, 204)
        self.assertIn("no-store", deleted.headers["cache-control"])
        after_delete = self.client.get("/v1/chart-preferences", headers=self.headers).json()
        self.assertEqual(after_delete["revision"], 2)
        self.assertEqual(after_delete["layouts"], [])
        self.assertEqual(after_delete["settings"], factory_settings())
        self.assertEqual(self.client.get("/v1/chart-preferences", headers=other).json()["revision"], 0)
        stale = self.client.put("/v1/chart-preferences", headers=self.write_headers,
                                json={"expected_revision": 1, "snapshot": self.snapshot()})
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()["detail"]["current"]["revision"], 2)

    def test_stale_write_returns_current_snapshot_without_overwriting(self):
        first = self.client.put("/v1/chart-preferences", headers=self.write_headers,
                                json={"expected_revision": 0, "snapshot": self.snapshot()})
        self.assertEqual(first.status_code, 200)
        stale_snapshot = self.snapshot()
        stale_snapshot["settings"]["periods"]["rsi"] = 22
        stale = self.client.put("/v1/chart-preferences", headers=self.write_headers,
                                json={"expected_revision": 0, "snapshot": stale_snapshot})
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()["detail"]["current"]["revision"], 1)
        self.assertEqual(self.client.get("/v1/chart-preferences", headers=self.headers)
                         .json()["settings"]["periods"]["rsi"], 14)

    def test_delete_preserves_monotonic_revision_for_stale_clients(self):
        saved = self.client.put("/v1/chart-preferences", headers=self.write_headers,
            json={"expected_revision": 0, "snapshot": self.snapshot()})
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(self.client.delete("/v1/chart-preferences", headers=self.write_headers).status_code, 204)
        current = self.client.get("/v1/chart-preferences", headers=self.headers).json()
        self.assertEqual(current["revision"], 2)
        stale = self.client.put("/v1/chart-preferences", headers=self.write_headers,
            json={"expected_revision": 1, "snapshot": self.snapshot()})
        self.assertEqual(stale.status_code, 409)

    def test_mutations_require_exact_same_origin(self):
        bad = {**self.headers, "Origin": "https://attacker.example"}
        self.assertEqual(self.client.put("/v1/chart-preferences", headers=bad,
            json={"expected_revision": 0, "snapshot": self.snapshot()}).status_code, 403)
        self.assertEqual(self.client.delete("/v1/chart-preferences", headers=self.headers).status_code, 403)
        self.assertEqual(self.client.get("/v1/chart-preferences", headers=self.headers).status_code, 200)
        default_port = self.client.put("/v1/chart-preferences", headers={
            **self.write_headers, "Origin": "http://testserver:80",
        }, json={"expected_revision": 0, "snapshot": self.snapshot()})
        self.assertEqual(default_port.status_code, 200)

    def test_database_open_failures_return_private_503_for_every_method(self):
        from unittest.mock import patch
        with patch("app.chart_preferences_api._connect", side_effect=sqlite3.OperationalError("offline")):
            responses = [
                self.client.get("/v1/chart-preferences", headers=self.headers),
                self.client.put("/v1/chart-preferences", headers=self.write_headers,
                    json={"expected_revision": 0, "snapshot": self.snapshot()}),
                self.client.delete("/v1/chart-preferences", headers=self.write_headers),
            ]
        for response in responses:
            self.assertEqual(response.status_code, 503)
            self.assertIn("no-store", response.headers.get("cache-control", ""))

    def test_oversized_body_rejected_before_json_parsing(self):
        response = self.client.put("/v1/chart-preferences", headers={
            **self.write_headers, "Content-Type": "application/json",
        }, content=b" " * (128 * 1024 + 1))
        self.assertEqual(response.status_code, 413)

    def test_non_finite_revision_validation_error_is_private_no_store(self):
        body = json.dumps({
            "expected_revision": 0,
            "snapshot": self.snapshot(),
        }).replace('"expected_revision": 0', '"expected_revision": 1e400').encode()
        response = self.client.put(
            "/v1/chart-preferences",
            headers={**self.write_headers, "Content-Type": "application/json"},
            content=body,
        )
        self.assertEqual(response.status_code, 422)
        self.assertIn("no-store", response.headers.get("cache-control", ""))
        self.assertEqual(
            self.client.get("/v1/chart-preferences", headers=self.headers).json()["revision"],
            0,
        )


if __name__ == "__main__":
    unittest.main()
