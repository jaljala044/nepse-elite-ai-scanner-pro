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
from app.reviewed_capture_verification import VerifiedPayloadCache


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
        self.original_record = self.read()[0]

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

    def test_missing_manifest_parser_version_uses_writer_fallback(self):
        fetch_id = "test-fetch-unassigned"
        manifest = build_capture_manifest(
            self.payload, source_id="test-source", source_url="https://example.invalid",
            request_method="GET", request_metadata={},
            requested_at="2026-01-05T10:00:00Z", received_at="2026-01-05T10:01:00Z",
            claimed_session_date="2026-01-05", fetch_id=fetch_id,
            parser_version="",
        )
        result = persist_evidence_batch(
            self.payload, manifest, [self.row],
            storage_root=self.root, database_path=self.db,
        )
        record_id = hashlib.sha256(
            f'{fetch_id}:test-source:{manifest["payload_sha256"]}:1:unassigned'.encode()
        ).hexdigest()
        record, payload = read_bronze_capture(
            record_id, database_path=self.db, capture_root=self.root
        )
        self.assertEqual(payload, self.payload)
        self.assertEqual(record["parser_version"], "unassigned")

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

    def test_equivalent_receipt_timestamp_offsets_match_by_instant(self):
        self.change("UPDATE source_captures SET received_at=?",
                    ["2026-01-05T15:46:00+05:45"])
        record, payload = self.read()
        self.assertEqual(payload, self.payload)
        self.assertEqual(record["record_id"], self.record_id)

    def test_manifest_receipt_timestamp_offset_matches_catalog_instant(self):
        manifest = dict(self.manifest)
        manifest["received_at_utc"] = "2026-01-05T15:46:00+05:45"
        self.change("UPDATE source_captures SET manifest_json=?", [json.dumps(manifest)])
        record, payload = self.read()
        self.assertEqual(payload, self.payload)
        self.assertEqual(record["record_id"], self.record_id)

    def test_manifest_receipt_timestamp_must_be_aware(self):
        manifest = dict(self.manifest)
        manifest["received_at_utc"] = "2026-01-05T10:01:00"
        self.change("UPDATE source_captures SET manifest_json=?", [json.dumps(manifest)])
        self.assertIsNone(self.read())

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


    def _replace_json_field(self, field, literal, *, manifest=False):
        table, column = ("source_captures", "manifest_json") if manifest else (
            "normalized_evidence_records", "record_json")
        record = dict(self.manifest if manifest else self.original_record)
        if field in record:
            # json.loads intentionally accepts NaN/Infinity for the malformed
            # payload regressions; json.dumps preserves those nonstandard tokens.
            record[field] = json.loads(literal)
            raw = json.dumps(record)
        else:
            # Preserve raw nested duplicate-key fixtures for parser rejection.
            raw = json.dumps(record)[:-1] + ", " + json.dumps(field) + ": " + literal + "}"
        self.change(f"UPDATE {table} SET {column}=?", [raw])

    def test_nonfinite_normalized_nan(self):
        self._replace_json_field("test_metric", "NaN")
        self.assertIsNone(self.read())

    def test_nonfinite_normalized_positive_infinity(self):
        self._replace_json_field("test_metric", "Infinity")
        self.assertIsNone(self.read())

    def test_nonfinite_normalized_negative_infinity(self):
        self._replace_json_field("test_metric", "-Infinity")
        self.assertIsNone(self.read())

    def test_normalized_float_overflow(self):
        self._replace_json_field("test_metric", "1e999")
        self.assertIsNone(self.read())

    def test_manifest_nested_nonfinite(self):
        self._replace_json_field("test_metric", '{"nested":[NaN]}', manifest=True)
        self.assertIsNone(self.read())

    def test_manifest_float_overflow(self):
        self._replace_json_field("test_metric", "-1e999", manifest=True)
        self.assertIsNone(self.read())

    def test_duplicate_nested_json_keys(self):
        self._replace_json_field("test_metric", '{"value":1,"value":2}')
        self.assertIsNone(self.read())

    def test_duplicate_manifest_keys(self):
        raw = json.dumps(self.manifest)[:-1] + ', "fetch_id":"duplicate"}'
        self.change("UPDATE source_captures SET manifest_json=?", [raw])
        self.assertIsNone(self.read())

    def test_nonpositive_catalog_row_number(self):
        self.change("UPDATE normalized_evidence_records SET source_row_number=0")
        self.assertIsNone(self.read())

    def test_blank_catalog_record_type(self):
        self.change("UPDATE normalized_evidence_records SET record_type=' '")
        self.assertIsNone(self.read())

    def test_json_source_row_number_rejects_boolean_and_float(self):
        for literal in ("true", "1.0"):
            with self.subTest(literal=literal):
                self._replace_json_field("source_row_number", literal)
                self.assertIsNone(self.read())
                # Each iteration rewrites from the immutable original fixture.

    def test_manifest_payload_bytes_rejects_boolean_and_float(self):
        for literal in ("true", str(len(self.payload)) + ".0"):
            with self.subTest(literal=literal):
                self._replace_json_field("payload_bytes", literal, manifest=True)
                self.assertIsNone(self.read())

    def test_payload_limit_exact_size(self):
        record, payload = self.read(max_payload_bytes=len(self.payload))
        self.assertEqual(record["record_id"], self.record_id)
        self.assertEqual(payload, self.payload)

    def test_boolean_payload_limit(self):
        self.assertIsNone(self.read(max_payload_bytes=True))

    def test_zero_payload_limit(self):
        self.assertIsNone(self.read(max_payload_bytes=0))

    def test_negative_payload_limit(self):
        self.assertIsNone(self.read(max_payload_bytes=-1))

    def test_trailing_raw_byte_rejected(self):
        self.path.write_bytes(self.payload + b"x")
        self.assertIsNone(self.read())

    def test_truncated_raw_file_rejected(self):
        self.path.write_bytes(self.payload[:-1])
        self.assertIsNone(self.read())

    def test_fifo_rejected_without_read(self):
        import os
        if not hasattr(os, "mkfifo") or not hasattr(os, "O_NONBLOCK"):
            self.skipTest("FIFO unsupported")
        self.path.unlink()
        os.mkfifo(self.path)
        self.assertIsNone(self.read())

    def test_directory_payload_rejected(self):
        self.path.unlink()
        self.path.mkdir()
        self.assertIsNone(self.read())

    def test_descriptor_metadata_change_during_read(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        import os
        original_fstat = os.fstat
        def metadata(fd):
            st = original_fstat(fd)
            return SimpleNamespace(st_mode=st.st_mode, st_size=st.st_size,
                                   st_mtime_ns=st.st_mtime_ns, st_ctime_ns=st.st_ctime_ns)
        def changed(fd):
            st = metadata(fd)
            st.st_mtime_ns += 1
            return st
        calls = 0
        def changing_fstat(fd):
            nonlocal calls
            calls += 1
            return changed(fd) if calls == 2 else metadata(fd)
        with patch("app.reviewed_capture_readback.os.fstat", side_effect=changing_fstat):
            self.assertIsNone(self.read())

    def test_naive_catalog_timestamp_rejected(self):
        from datetime import datetime
        from app.reviewed_capture_readback import _utc
        with self.assertRaisesRegex(ValueError, "naive catalog timestamp"):
            _utc(datetime(2026, 1, 5, 10, 0))
    def test_descriptor_closes_when_fdopen_fails(self):
        import os
        from unittest.mock import patch
        with patch("app.reviewed_capture_readback.os.fdopen",
                   side_effect=OSError("fdopen failed")), \
             patch("app.reviewed_capture_readback.os.close", wraps=os.close) as close:
            self.assertIsNone(self.read())
        close.assert_called()

    def test_cached_payload_is_digest_checked_before_reuse(self):
        cache = VerifiedPayloadCache()
        self.assertIsNotNone(self.read(_payload_cache=cache))
        key = next(iter(cache._entries))
        cache._entries[key] = b"tampered"
        self.assertIsNone(self.read(_payload_cache=cache))

    def test_aggregate_cache_byte_limit_bounds_distinct_capture_objects(self):
        payload2 = b"symbol,close\\nSECOND,200\\n"
        manifest2 = build_capture_manifest(
            payload2, source_id="test-source", source_url="https://example.invalid",
            request_method="GET", request_metadata={},
            requested_at="2026-01-05T10:02:00Z", received_at="2026-01-05T10:03:00Z",
            claimed_session_date="2026-01-05", fetch_id="test-fetch-2",
            parser_version="test-v1",
        )
        persist_evidence_batch(
            payload2, manifest2, [self.row],
            storage_root=self.root, database_path=self.db,
        )
        second_id = hashlib.sha256(
            f'test-fetch-2:test-source:{manifest2["payload_sha256"]}:1:test-v1'.encode()
        ).hexdigest()
        cache = VerifiedPayloadCache()
        limit = len(self.payload) + len(payload2) - 1
        self.assertIsNotNone(self.read(_payload_cache=cache,
                                       _max_total_payload_bytes=limit))
        self.assertIsNone(read_bronze_capture(
            second_id, database_path=self.db, capture_root=self.root,
            _payload_cache=cache, _max_total_payload_bytes=limit))



    def test_verified_payload_cache_reuses_one_immutable_buffer(self):
        import os
        from unittest.mock import patch
        from app.reviewed_capture_readback import read_bronze_capture

        cache = VerifiedPayloadCache()
        with patch("app.reviewed_capture_readback.os.open", wraps=os.open) as opened:
            first = read_bronze_capture(
                self.record_id, database_path=self.db, capture_root=self.root,
                _payload_cache=cache)
            second = read_bronze_capture(
                self.record_id, database_path=self.db, capture_root=self.root,
                _payload_cache=cache)
        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        self.assertIs(first[1], second[1])
        self.assertEqual(opened.call_count, 1)

    def test_aggregate_payload_budget_denies_before_read(self):
        from unittest.mock import patch
        from app.reviewed_capture_readback import read_bronze_capture

        cache = VerifiedPayloadCache()
        with patch("app.reviewed_capture_readback.os.open") as opened:
            result = read_bronze_capture(
                self.record_id, database_path=self.db, capture_root=self.root,
                _payload_cache=cache,
                _max_total_payload_bytes=len(self.payload) - 1)
        self.assertIsNone(result)
        self.assertEqual(cache._entries, {})
        opened.assert_not_called()



    def test_raw_capture_digest_is_computed_once_per_cached_buffer(self):
        import hashlib
        from unittest.mock import patch
        cache = VerifiedPayloadCache()
        real_sha256 = hashlib.sha256
        payload_hash_inputs = []
        def observed(value=b"", *args, **kwargs):
            if value == self.payload:
                payload_hash_inputs.append(value)
            return real_sha256(value, *args, **kwargs)
        with patch("app.reviewed_capture_verification.hashlib.sha256",
                   side_effect=observed):
            first = self.read(_payload_cache=cache)
            second = self.read(_payload_cache=cache)
        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        self.assertIs(first[1], second[1])
        self.assertEqual(payload_hash_inputs, [self.payload])


if __name__ == "__main__":
    unittest.main()
