import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from audit_source_evidence_inventory import audit_source_evidence_inventory


class SourceEvidenceInventoryTests(unittest.TestCase):
    def test_raw_object_hash_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw = root / "raw"
            raw.mkdir()
            obj = raw / "source.csv"
            obj.write_bytes(b"symbol,date\nAAA,2026-01-01\n")
            manifest = root / "manifest.jsonl"
            manifest.write_text(json.dumps({
                "source_id":"source-a","path":"source.csv","local_path":str(obj),
                "sha256":hashlib.sha256(obj.read_bytes()).hexdigest()
            }) + "\n", encoding="utf-8")
            report = audit_source_evidence_inventory([manifest], raw)
            self.assertEqual(report["status"], "passed")
            self.assertEqual(report["verified_raw_object_count"], 1)
            self.assertFalse(report["canonical_promotion_allowed"])

    def test_missing_raw_object_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.jsonl"
            manifest.write_text(json.dumps({
                "source_id":"source-a","path":"missing.csv","sha256":"a"*64
            }) + "\n", encoding="utf-8")
            report = audit_source_evidence_inventory([manifest], root)
            self.assertEqual(report["errors"][0]["status"], "missing_raw_object")

    def test_intentionally_unstaged_source_is_not_misreported_as_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.jsonl"
            manifest.write_text(json.dumps({
                "source_id": "source-a",
                "path": "data/floorsheet/2026/2026-11-18.csv",
                "source_blob_oid": "1b6562f00bca756e60ce87cd8e342b7283c71fe5",
                "sha256": "b" * 64,
                "rights_status": "source redistribution rights not independently verified; raw copy not staged",
            }) + "\\n", encoding="utf-8")
            report = audit_source_evidence_inventory([manifest], root)
            self.assertEqual(report["status"], "incomplete_not_staged")
            self.assertEqual(report["not_staged_count"], 1)
            self.assertEqual(report["missing_or_mismatched_count"], 0)
            self.assertEqual(report["unresolved_count"], 1)
            self.assertEqual(
                report["errors"][0]["status"],
                "not_staged_rights_review_pending",
            )
            self.assertFalse(report["canonical_promotion_allowed"])

    def test_hash_mismatch_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            obj = root / "source.csv"
            obj.write_bytes(b"changed")
            manifest = root / "manifest.jsonl"
            manifest.write_text(json.dumps({
                "source_id":"source-a","path":"source.csv","sha256":"a"*64
            }) + "\n", encoding="utf-8")
            report = audit_source_evidence_inventory([manifest], root)
            self.assertEqual(report["errors"][0]["status"], "sha256_mismatch")

    def test_non_hex_sha256_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = root / "manifest.jsonl"
            manifest.write_text(json.dumps({
                "source_id":"source-a","path":"missing.csv","sha256":"z"*64
            }) + "\n", encoding="utf-8")
            report = audit_source_evidence_inventory([manifest], root)
            self.assertEqual(report["errors"][0]["status"], "invalid_manifest_row")
            self.assertIn("hexadecimal sha256", report["errors"][0]["error"])

    def test_path_escape_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside = root.parent / "outside.csv"
            manifest = root / "manifest.jsonl"
            manifest.write_text(json.dumps({
                "source_id":"source-a","path":"../outside.csv",
                "local_path":str(outside),"sha256":"a"*64
            }) + "\n", encoding="utf-8")
            report = audit_source_evidence_inventory([manifest], root)
            self.assertEqual(report["errors"][0]["status"], "invalid_manifest_row")


if __name__ == "__main__":
    unittest.main()
