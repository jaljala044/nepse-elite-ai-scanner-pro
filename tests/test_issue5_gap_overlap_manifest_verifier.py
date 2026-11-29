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
            (root / name).write_bytes(data)
            entries.append({"path": name, "size_bytes": len(data),
                            "sha256": hashlib.sha256(data).hexdigest()})
        manifest = {
            "manifest_version": 1,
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


if __name__ == "__main__":
    unittest.main()
