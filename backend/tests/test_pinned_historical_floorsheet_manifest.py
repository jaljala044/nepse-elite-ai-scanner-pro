import json
from pathlib import Path
import unittest


class PinnedHistoricalFloorsheetManifestTests(unittest.TestCase):
    def test_stratified_manifests_use_retrieved_blob_hashes(self):
        acquired = Path(__file__).resolve().parents[2] / "data/evidence/acquired"
        revision = "927a15986012b31dba6c29c2266fb17f966a087b"
        # Independently recomputed from bytes fetched at this revision and
        # checked against the Git blob IDs and manifest byte counts.
        raw_objects = {
            "data/floorsheet/2015/2015-01-04.csv": (
                "5cfa8b59c09cc13f4e0e96b55fc4dba06eee920a",
                "b5ec754b84c08dd64a44a1b83bbe557d70b9fb24eb604a77a6e8f531de110401",
                129999,
            ),
            "data/floorsheet/2026/2026-11-18.csv": (
                "1b6562f00bca756e60ce87cd8e342b7283c71fe5",
                "b216c08966bba55d25ff53bacb38fa73cc158dd8b66e62ed7791bebd725c82a7",
                2344131,
            ),
            "data/floorsheet/2026/2026-11-19.csv": (
                "4bbe20319f12b993218b27047f8e46567cfb8cbf",
                "771d856187844f5608cb31225c03d065a4ce13fe655601d465c4e167a7b62e15",
                2300941,
            ),
        }
        for name, blob_field, size_field in (
            ("source-file-date-manifest.jsonl", "blob_oid", "size_bytes"),
            ("source-object-manifest.jsonl", "source_blob_oid", "byte_count"),
        ):
            rows = [
                json.loads(line)
                for line in (acquired / name).read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            for path, (blob, digest, size) in raw_objects.items():
                with self.subTest(manifest=name, path=path):
                    matched = [row for row in rows if (row.get("revision"), row.get("path")) == (revision, path)]
                    self.assertEqual(len(matched), 1)
                    row = matched[0]
                    self.assertEqual((row[blob_field], row["sha256"], row[size_field]), (blob, digest, size))

        audit = json.loads((acquired / "stratified-floorsheet-sample-audit.json").read_text(encoding="utf-8"))
        self.assertEqual(audit["revision"], revision)
        self.assertEqual(len(audit["samples"]), len(raw_objects))
        self.assertEqual(
            {row["path"]: (row["blob_oid"], row["sha256"], row["byte_count"]) for row in audit["samples"]},
            raw_objects,
        )
        path = "data/floorsheet/2015/2015-01-04.csv"
        blob, digest, _ = raw_objects[path]
        exception = json.loads((acquired / "floorsheet-2015-01-04-amount-exception.json").read_text(encoding="utf-8"))
        self.assertEqual(exception["source_revision"], revision)
        self.assertEqual(exception["source_path"], path)
        self.assertEqual(exception["source_blob_oid"], blob)
        self.assertEqual(exception["source_bytes_sha256"], digest)
        self.assertFalse(exception["canonical_promotion_allowed"])
