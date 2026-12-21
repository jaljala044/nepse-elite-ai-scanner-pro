import json
import pathlib
import tempfile
import unittest
import zipfile
from unittest.mock import patch

import ingest_kaggle_floorsheet as ingest


class KaggleArchiveStagingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = pathlib.Path(self.temp.name)
        self.staging = self.root / "repo" / "data" / "raw" / "kaggle"
        self.repo_root = self.root / "repo"
        self.patches = [
            patch.object(ingest, "STAGING", self.staging),
            patch.object(ingest, "REPO_ROOT", self.repo_root),
        ]
        for item in self.patches:
            item.start()
            self.addCleanup(item.stop)
        self.archive = self.root / "owner.zip"

    def make_zip(self, entries):
        with zipfile.ZipFile(self.archive, "w") as bundle:
            for name, value in entries:
                bundle.writestr(name, value)

    def stage(self, downloaded=False):
        digest = ingest.sha256_file(self.archive)
        return ingest._extract_to_private_directory(
            self.archive, digest, downloaded
        )

    def test_owner_archive_is_not_mislabeled_as_kaggle(self):
        self.make_zip([("floorsheet.csv", "symbol,price\nTEST,1\n")])
        final_dir, manifest = self.stage(downloaded=False)
        self.assertEqual(manifest["source_type"], "owner_supplied_archive")
        self.assertIsNone(manifest["dataset"])
        self.assertEqual(manifest["source_identity"], "owner_supplied_unverified")
        self.assertTrue((final_dir / "manifest.json").is_file())
        self.assertEqual(manifest["files"][0]["sha256"],
                         ingest.sha256_file(final_dir / "floorsheet.csv"))

    def test_kaggle_download_has_explicit_dataset_provenance(self):
        self.make_zip([("floorsheet.csv", "symbol,price\nTEST,1\n")])
        _, manifest = self.stage(downloaded=True)
        self.assertEqual(manifest["source_type"], "kaggle_dataset")
        self.assertEqual(manifest["dataset"], ingest.DATASET)

    def test_failed_extraction_publishes_no_partial_directory(self):
        self.make_zip([
            ("valid.csv", "symbol,price\nTEST,1\n"),
            ("../escape.csv", "bad"),
        ])
        digest = ingest.sha256_file(self.archive)
        with self.assertRaises(ValueError):
            self.stage()
        self.assertFalse(
            (self.staging / "qramkrishna_nepal_stock_exchange_data" / digest).exists()
        )
        self.assertFalse((self.repo_root / "escape.csv").exists())

    def test_duplicate_member_paths_are_rejected(self):
        self.make_zip([
            ("data.csv", "a\n1\n"),
            ("DATA.csv", "a\n2\n"),
        ])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            self.stage()

    def test_backslash_path_is_rejected(self):
        self.make_zip([("..\\escape.csv", "bad")])
        with self.assertRaisesRegex(ValueError, "Unsafe"):
            self.stage()

    def test_existing_content_addressed_stage_is_never_overwritten(self):
        self.make_zip([("data.csv", "a\n1\n")])
        final_dir, _ = self.stage()
        manifest_before = (final_dir / "manifest.json").read_bytes()
        with self.assertRaises(FileExistsError):
            self.stage()
        self.assertEqual((final_dir / "manifest.json").read_bytes(), manifest_before)
        self.assertEqual((final_dir / "data.csv").read_text(), "a\n1\n")

    def test_manifest_is_published_with_complete_files(self):
        self.make_zip([("nested/data.json", '{"ok":true}')])
        final_dir, manifest = self.stage()
        on_disk = json.loads((final_dir / "manifest.json").read_text())
        self.assertEqual(on_disk, manifest)
        self.assertTrue((final_dir / "nested" / "data.json").is_file())


if __name__ == "__main__":
    unittest.main()
