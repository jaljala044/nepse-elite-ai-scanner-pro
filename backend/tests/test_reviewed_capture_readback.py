"""Physical DuckDB readback regressions using synthetic captures only."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import duckdb

from app.evidence_store import persist_evidence_batch
from app.raw_capture import build_capture_manifest
from app.reviewed_capture_readback import read_bronze_capture, read_reviewed_capture


class CaptureReadbackTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "captures"
        self.db = Path(tmp.name) / "evidence.duckdb"
        self.payload = b"symbol,close\nSYNTH,100\nOTHER,101\n"
        self.manifest = build_capture_manifest(
            self.payload, source_id="test-source", source_url="https://example.invalid",
            request_method="GET", request_metadata={},
            requested_at="2026-01-05T10:00:00Z", received_at="2026-01-05T10:01:00Z",
            claimed_session_date="2026-01-05", fetch_id="test-fetch",
            parser_version="test-v1",
        )
        self.row = {
            "record_type": "ohlcv", "session_date": "2026-01-05",
            "source_row_number": 1, "symbol": "SYNTH", "close": 100,
        }
        result = persist_evidence_batch(
            self.payload, self.manifest, [self.row],
            storage_root=self.root, database_path=self.db,
        )
        self.path = Path(result["raw_object_path"])
        self.record_id = hashlib.sha256(
            f'test-fetch:test-source:{self.manifest["payload_sha256"]}:1:test-v1'.encode()
        ).hexdigest()

    def read(self, **changes):
        args = dict(database_path=self.db, capture_root=self.root)
        args.update(changes)
        return read_bronze_capture(self.record_id, **args)

    def change(self, sql, params=()):
        con = duckdb.connect(str(self.db))
        try:
            con.execute(sql, list(params))
        finally:
            con.close()

    def test_exact_raw_batch_and_bronze_status(self):
        before = hashlib.sha256(self.db.read_bytes()).hexdigest()
        record, payload = self.read()
        self.assertEqual(payload, self.payload)
        self.assertEqual(record["record_id"], self.record_id)
        self.assertEqual(record["source_validation_status"], "review_required")
        self.assertEqual(record["finality_status"], "provisional")
        self.assertEqual(before, hashlib.sha256(self.db.read_bytes()).hexdigest())

    def test_missing_object(self):
        self.path.unlink()
        self.assertIsNone(self.read())

    def test_modified_object(self):
        self.path.write_bytes(b"x" * len(self.payload))
        self.assertIsNone(self.read())

    def test_wrong_root(self):
        self.assertIsNone(self.read(capture_root=self.root.parent / "absent"))

    def test_missing_database_no_creation(self):
        path = self.db.with_name("missing.duckdb")
        self.assertIsNone(self.read(database_path=path))
        self.assertFalse(path.exists())

    def test_payload_limit(self):
        self.assertIsNone(self.read(max_payload_bytes=len(self.payload) - 1))

    def test_forged_catalog_status(self):
        self.change("UPDATE normalized_evidence_records SET finality_status='final'")
        self.assertIsNone(self.read())

    def test_broken_capture_join(self):
        self.change("UPDATE source_captures SET source_id='other'")
        self.assertIsNone(self.read())

    def test_normalized_metadata_disagreement(self):
        record, _ = self.read()
        record["source_id"] = "other"
        self.change("UPDATE normalized_evidence_records SET record_json=?", [json.dumps(record)])
        self.assertIsNone(self.read())

    def test_outside_root_even_with_matching_bytes(self):
        outside = self.root.parent / "payload.bin"
        outside.write_bytes(self.payload)
        self.change("UPDATE raw_source_objects SET payload_path=?", [str(outside)])
        self.assertIsNone(self.read())

    def test_invalid_record_id(self):
        self.assertIsNone(read_bronze_capture(
            "' OR 1=1 --", database_path=self.db, capture_root=self.root))


if __name__ == "__main__":
    unittest.main()
