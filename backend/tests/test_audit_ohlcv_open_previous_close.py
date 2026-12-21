import csv
import hashlib
import tempfile
import unittest
from pathlib import Path

from audit_ohlcv_open_previous_close import analyze, git_blob_sha1


class OpenPreviousCloseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.file = self.root / "AAA.csv"
        self.content = (
            "Date,Open,High,Low,Close,Volume\n"
            "2020-01-01,10,10,9,10,100\n"
            "2020-01-02,10,11,10,11,200\n"
            "2020-01-03,12,12,11,12,300\n"
        ).encode()
        self.file.write_bytes(self.content)

    def tearDown(self):
        self.temp.cleanup()

    def audit(self):
        return {"repositories": {"jaljala044/nepse-smc-data": {
            "commit_sha": "ef9e217cd143f840ab22521b51293284d8e7a063",
            "files": [{
                "symbol": "AAA",
                "path": "AAA.csv",
                "sha256": hashlib.sha256(self.content).hexdigest(),
                "repository_blob_sha": git_blob_sha1(self.content),
                "invalid_rows": [
                    {"line": 3, "row": {"Date": "2020-01-02", "Open": "10"}},
                    {"line": 4, "row": {"Date": "2020-01-03", "Open": "12"}},
                ],
            }],
        }}}

    def test_identifies_previous_close_substitution_without_correcting(self):
        report = analyze(self.audit(), self.root)
        self.assertEqual(report["summary"]["invalid_rows"], 2)
        self.assertEqual(report["summary"]["open_equals_previous_session_close"], 1)
        self.assertEqual(report["summary"]["open_differs_from_previous_session_close"], 1)
        self.assertFalse(report["rows"][0]["automatic_open_correction_allowed"])

    def test_skips_non_invalid_files_outside_sparse_checkout(self):
        audit = self.audit()
        audit["repositories"]["jaljala044/nepse-smc-data"]["files"].append({
            "symbol": "BBB", "path": "missing.csv", "sha256": "0" * 64,
            "repository_blob_sha": "0" * 40, "invalid_rows": [],
        })
        report = analyze(audit, self.root)
        self.assertEqual(report["summary"]["invalid_rows"], 2)

    def test_rejects_changed_source_file(self):
        self.file.write_text("Date,Open,High,Low,Close,Volume\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            analyze(self.audit(), self.root)


if __name__ == "__main__":
    unittest.main()
