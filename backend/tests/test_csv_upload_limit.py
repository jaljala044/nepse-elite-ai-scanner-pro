"""Independent application tests: bounded CSV upload reading.

Regression coverage for buffering an entire upload before the 15 MiB check:
the endpoint now stops reading as soon as the limit is crossed.
"""
import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException
from fastapi.testclient import TestClient

from app import main

LIMIT = 15 * 1024 * 1024
HEADER = b"symbol,date,open,high,low,close,volume\n"


class RecordingStream:
    """Minimal UploadFile stand-in that records how much was read."""

    def __init__(self, payload, chunk=LIMIT // 4):
        self.payload = payload
        self.chunk = chunk
        self.offset = 0
        self.bytes_served = 0

    async def read(self, size=-1):
        if self.offset >= len(self.payload):
            return b""
        size = self.chunk if size in (-1, None) else min(size, self.chunk)
        data = self.payload[self.offset:self.offset + size]
        self.offset += len(data)
        self.bytes_served += len(data)
        return data


class CsvUploadLimitTests(unittest.TestCase):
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
        self.client = TestClient(main.app, raise_server_exceptions=False)

    def test_reader_stops_once_the_limit_is_crossed(self):
        stream = RecordingStream(b"x" * (LIMIT + 1_000_000), chunk=1024 * 1024)
        with self.assertRaises(HTTPException) as raised:
            asyncio.run(main._read_csv_upload(stream))
        self.assertEqual(raised.exception.status_code, 413)
        self.assertLessEqual(
            stream.bytes_served,
            LIMIT + main.CSV_UPLOAD_CHUNK_BYTES,
            "the reader must not consume the whole oversized upload",
        )

    def test_oversized_upload_is_rejected_without_parsing(self):
        oversized = HEADER + b"NABIL,2025-01-02,10,12,9,11,100\n" + b"#" * (LIMIT + 10)
        with patch.object(main, "store_rows") as store_rows:
            response = self.client.post(
                "/v1/ingest/csv", files={"file": ("bars.csv", oversized, "text/csv")}
            )
        self.assertEqual(response.status_code, 413)
        store_rows.assert_not_called()

    def test_upload_at_the_limit_is_still_accepted(self):
        stream = RecordingStream(b"x" * LIMIT, chunk=1024 * 1024)
        self.assertEqual(len(asyncio.run(main._read_csv_upload(stream))), LIMIT)

    def test_valid_upload_still_ingests(self):
        csv = HEADER + b"NABIL,2025-01-02,10,12,9,11,100\n"
        response = self.client.post(
            "/v1/ingest/csv", files={"file": ("bars.csv", csv, "text/csv")}
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["rows_accepted"], 1)
        self.assertIn("captured_at", response.json())


if __name__ == "__main__":
    unittest.main()
