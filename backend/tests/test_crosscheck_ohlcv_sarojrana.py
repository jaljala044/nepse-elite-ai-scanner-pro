import csv
import json
import tempfile
import unittest
from pathlib import Path

from crosscheck_ohlcv_sarojrana import reconcile


class SarojranaCrosscheckTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.path = self.root / "AAA_2000-01-01_2021-12-31.csv"
        with self.path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=[
                "S.N.", "Date", "Total Transactions", "Total Traded Shares",
                "Total Traded Amount", "Max. Price", "Min. Price", "Close Price",
            ])
            writer.writeheader()
            writer.writerow({
                "S.N.": 1, "Date": "2019-01-02", "Total Transactions": 5,
                "Total Traded Shares": 100, "Total Traded Amount": 900,
                "Max. Price": 10, "Min. Price": 8, "Close Price": 9,
            })

    def tearDown(self):
        self.temp.cleanup()

    def audit(self, rows):
        return {"repositories": {"jaljala044/nepse-smc-data": {
            "commit_sha": "a" * 40,
            "files": [{"symbol": "AAA", "path": "AAA.csv", "sha256": "b" * 64,
                       "invalid_rows": rows}],
        }}}

    def test_matching_non_open_fields_leave_open_unresolved(self):
        report = reconcile(self.audit([{"line": 2, "row": {
            "Date": "2019-01-02", "Open": "7", "High": "10", "Low": "8",
            "Close": "9", "Volume": "100",
        }}]), self.root, expected_blob_shas={})
        row = report["rows"][0]
        self.assertEqual(report["source"]["smc_commit"], "a" * 40)
        self.assertEqual(row["status"], "secondary_non_open_fields_match_open_unresolved")
        self.assertTrue(all(row["field_matches"].values()))
        self.assertEqual(row["open_status"], "not_provided_by_secondary_source")
        self.assertFalse(row["canonical_promotion_allowed"])

    def test_field_conflict_is_not_silently_accepted(self):
        report = reconcile(self.audit([{"line": 2, "row": {
            "Date": "2019-01-02", "Open": "7", "High": "11", "Low": "8",
            "Close": "9", "Volume": "100",
        }}]), self.root, expected_blob_shas={})
        self.assertEqual(report["rows"][0]["status"], "secondary_non_open_fields_conflict")
        self.assertFalse(report["rows"][0]["field_matches"]["high"])

    def test_missing_secondary_date_is_reported(self):
        report = reconcile(self.audit([{"line": 2, "row": {
            "Date": "2019-01-03", "Open": "7", "High": "10", "Low": "8",
            "Close": "9", "Volume": "100",
        }}]), self.root, expected_blob_shas={})
        self.assertEqual(report["rows"][0]["status"], "secondary_date_row_missing")

    def test_preserves_multiple_invalid_source_lines_for_same_missing_date(self):
        rows = [
            {"line": 2, "row": {"Date": "2019-01-03", "Open": "7", "High": "10", "Low": "8", "Close": "9", "Volume": "100"}},
            {"line": 3, "row": {"Date": "2019-01-03", "Open": "7", "High": "10", "Low": "8", "Close": "9", "Volume": "100"}},
        ]
        report = reconcile(self.audit(rows), self.root, expected_blob_shas={})
        self.assertEqual(len(report["rows"]), 2)
        self.assertEqual([row["smc_source_csv_line"] for row in report["rows"]], [2, 3])
        self.assertEqual(report["counts"]["rows_by_status"]["secondary_date_row_missing"], 2)


    def test_identical_duplicate_secondary_rows_are_not_ambiguous(self):
        with self.path.open("a", newline="", encoding="utf-8") as stream:
            stream.write("2,2019-01-02,5,100,900,10,8,9\n")
        report = reconcile(self.audit([{"line": 2, "row": {
            "Date": "2019-01-02", "Open": "7", "High": "10", "Low": "8",
            "Close": "9", "Volume": "100",
        }}]), self.root, expected_blob_shas={})
        self.assertEqual(report["rows"][0]["status"], "secondary_duplicate_identical_rows")
        self.assertEqual(report["rows"][0]["secondary_duplicate_count"], 2)

    def test_duplicate_secondary_date_is_ambiguous(self):
        with self.path.open("a", newline="", encoding="utf-8") as stream:
            stream.write("2,2019-01-02,6,101,910,10,8,9\n")
        report = reconcile(self.audit([{"line": 2, "row": {
            "Date": "2019-01-02", "Open": "7", "High": "10", "Low": "8",
            "Close": "9", "Volume": "100",
        }}]), self.root, expected_blob_shas={})
        self.assertEqual(report["rows"][0]["status"], "secondary_date_duplicate_ambiguous")
        self.assertEqual(len(report["rows"][0]["secondary_rows"]), 2)
        self.assertNotEqual(report["rows"][0]["secondary_rows"][0]["volume"], report["rows"][0]["secondary_rows"][1]["volume"])

    def test_outside_date_coverage_is_not_misclassified_as_missing(self):
        report = reconcile(self.audit([{"line": 2, "row": {
            "Date": "2026-04-27", "Open": "7", "High": "10", "Low": "8",
            "Close": "9", "Volume": "100",
        }}]), self.root, expected_blob_shas={})
        self.assertEqual(report["counts"]["rows_by_status"]["outside_secondary_source_date_coverage"], 1)
        self.assertEqual(len(report["rows"]), 1)
        self.assertEqual(report["rows"][0]["status"], "outside_secondary_source_date_coverage")
        self.assertEqual(report["rows"][0]["smc_source_csv_line"], 2)
        self.assertEqual(report["rows"][0]["smc_raw_ohlcv"]["Open"], "7")


if __name__ == "__main__":
    unittest.main()
