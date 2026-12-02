import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.verify_issue5_gap_overlap_manifest import verify


class Issue5ManifestVerifierTests(unittest.TestCase):
    def make_report(self, root):
        names = [
            "issue5_cross_source_gap_overlap.json",
            "issue5_cross_source_gap_pair_classification.csv",
            "issue5_cross_source_gap_top_symbols.csv",
            "issue5_cross_source_gap_top_dates.csv",
        ]
        entries = []
        for name in names:
            data = (name + "\n").encode()
            if name.endswith(".json"):
                data = json.dumps({
                    "report_type": "issue5_cross_source_gap_overlap_descriptive_only",
                    "input_csv_sha256": "a" * 64,
                    "gap_adjudication_complete": False,
                    "canonical_or_training_promotion": False,
                    "raw_source_modified": False,
                }).encode()
            (root / name).write_bytes(data)
            entries.append({"path": name, "size_bytes": len(data),
                            "sha256": hashlib.sha256(data).hexdigest()})
        manifest = {
            "manifest_version": 1,
            "report_type": "issue5_cross_source_gap_overlap_descriptive_only",
            "input_csv_sha256": "a" * 64,
            "files": entries,
            "gap_adjudication_complete": False,
            "canonical_or_training_promotion": False,
        }
        (root / "issue5_cross_source_gap_overlap.manifest.json").write_text(
            json.dumps(manifest), encoding="utf-8"
        )

    def test_valid_manifest_verifies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_report(root)
            self.assertTrue(verify(root)["verified"])
            self.assertEqual(verify(root)["verified_files"], 4)

    def test_tampered_file_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_report(root)
            (root / "issue5_cross_source_gap_top_dates.csv").write_text("tampered")
            with self.assertRaisesRegex(ValueError, "size mismatch|SHA-256 mismatch"):
                verify(root)

    def test_missing_manifest_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "manifest is missing"):
                verify(Path(tmp))

    def test_promotion_flag_true_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_report(root)
            path = root / "issue5_cross_source_gap_overlap.manifest.json"
            manifest = json.loads(path.read_text())
            manifest["canonical_or_training_promotion"] = True
            path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "prohibit canonical"):
                verify(root)

    def test_unsafe_manifest_path_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_report(root)
            path = root / "issue5_cross_source_gap_overlap.manifest.json"
            manifest = json.loads(path.read_text())
            manifest["files"][0]["path"] = "../outside.json"
            path.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, "file set is incomplete"):
                verify(root)


    def mutate_manifest(self, root, change):
        path = root / "issue5_cross_source_gap_overlap.manifest.json"
        manifest = json.loads(path.read_text())
        change(manifest)
        path.write_text(json.dumps(manifest))

    def test_trusted_input_pin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_report(root)
            self.assertTrue(verify(root, expected_input_sha256="a" * 64)["trusted_input_pin_checked"])
            with self.assertRaisesRegex(ValueError, "trusted pin"):
                verify(root, expected_input_sha256="b" * 64)

    def test_invalid_manifest_schema(self):
        for change in (
            lambda m: m.update(manifest_version=True),
            lambda m: m.update(input_csv_sha256="not-a-hash"),
            lambda m: m.update(report_type="production"),
            lambda m: m["files"][0].update(size_bytes=True),
            lambda m: m["files"][0].update(sha256="bad"),
            lambda m: m["files"][0].update(path=[]),
        ):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                self.make_report(root)
                self.mutate_manifest(root, change)
                with self.assertRaises(ValueError):
                    verify(root)

    def test_duplicate_manifest_json_keys_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.make_report(root)
            path = root / "issue5_cross_source_gap_overlap.manifest.json"
            path.write_text('{"manifest_version":1,' + path.read_text()[1:])
            with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
                verify(root)

    def test_rehashed_report_cannot_disagree_with_manifest(self):
        for field, value in (("input_csv_sha256", "b" * 64),
                             ("canonical_or_training_promotion", True),
                             ("raw_source_modified", True),
                             ("gap_adjudication_complete", True)):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                self.make_report(root)
                name = "issue5_cross_source_gap_overlap.json"
                path = root / name
                report = json.loads(path.read_text())
                report[field] = value
                data = json.dumps(report).encode()
                path.write_bytes(data)
                def update(manifest):
                    entry = next(e for e in manifest["files"] if e["path"] == name)
                    entry.update(size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
                self.mutate_manifest(root, update)
                with self.assertRaisesRegex(ValueError, "JSON report"):
                    verify(root)


if __name__ == "__main__":
    unittest.main()
