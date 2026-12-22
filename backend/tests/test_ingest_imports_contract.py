"""Independent application tests: ingestion freshness contract.

Regression coverage for a defect where a freshly uploaded batch was returned and
listed by ``/v1/imports`` without ``captured_at``, while the same batch exposed
``captured_at`` after a process restart. Clients could not evaluate data
freshness for the batch they had just written.
"""
import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import main, storage
from app.database import connect

CSV = (
    b"symbol,date,open,high,low,close,volume\n"
    b"NABIL,2025-01-02,10,12,9,11,100\n"
    b"NABIL,2025-01-03,11,13,10,12,120\n"
)


class IngestImportsContractTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        env = patch.dict(os.environ, {
            "NEPSE_API_DATABASE": str(Path(self.tmp.name) / "market.duckdb"),
            "NEPSE_DEPLOYMENT_MODE": "development",
            "NEPSE_ENVIRONMENT": "test",
            "NEPSE_ENV": "test",
            "APP_ENV": "test",
            "ENVIRONMENT": "test",
            "NEPSE_PRODUCTION": "0",
            "NEPSE_ALLOW_UNAUTHENTICATED_DEVELOPMENT": "1"
        })
        env.start()
        self.addCleanup(env.stop)
        history = []
        self.history = history
        for target, attribute, value in (
            (storage, "DATA", {}),
            (storage, "IMPORTS", history),
            (main, "IMPORTS", history),
        ):
            patcher = patch.object(target, attribute, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = TestClient(main.app, raise_server_exceptions=False)

    def _ingest(self):
        response = self.client.post(
            "/v1/ingest/csv", files={"file": ("bars.csv", CSV, "text/csv")}
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_upload_response_reports_capture_time(self):
        body = self._ingest()
        self.assertIn("captured_at", body)
        captured = datetime.fromisoformat(body["captured_at"])
        self.assertIsNotNone(captured.tzinfo, "captured_at must be timezone-aware")
        self.assertEqual(body["rows_accepted"], 2)
        self.assertEqual(body["symbols"], ["NABIL"])
        self.assertEqual(body["latest_session"], "2025-01-03")

    def test_imports_list_matches_the_upload_it_reports(self):
        body = self._ingest()
        listing = self.client.get("/v1/imports").json()["imports"]
        self.assertEqual(len(listing), 1)
        self.assertEqual(listing[-1], body)

    def test_freshness_metadata_survives_a_process_restart(self):
        body = self._ingest()
        con = connect()
        try:
            stored = con.execute(
                "SELECT captured_at, rows_accepted, source_label FROM ingestion_batches WHERE batch_id=?",
                [body["batch_id"]],
            ).fetchone()
        finally:
            con.close()
        self.assertIsNotNone(stored)
        stored_captured, stored_rows, stored_source = stored
        self.assertEqual(stored_rows, body["rows_accepted"])
        self.assertEqual(stored_source, body["source"])
        if isinstance(stored_captured, str):
            stored_captured = datetime.fromisoformat(stored_captured)
        self.assertEqual(
            stored_captured,
            datetime.fromisoformat(body["captured_at"]),
            "the listed batch timestamp must match the persisted ingestion timestamp",
        )

    def test_uploaded_rows_are_visible_to_the_scanner_store(self):
        self._ingest()
        self.assertEqual([row["date"].isoformat() for row in storage.DATA["NABIL"]],
                         ["2025-01-02", "2025-01-03"])


if __name__ == "__main__":
    unittest.main()
