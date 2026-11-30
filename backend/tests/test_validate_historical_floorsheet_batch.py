import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from validate_historical_floorsheet_batch import safe_validate, validate


class HistoricalFloorsheetBatchTest(unittest.TestCase):
    def run_csv(self, rows, header="date,transaction_no,symbol,buyer,seller,quantity,rate,amount"):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "source.csv"
            path.write_text(header + "\n" + "\n".join(rows) + "\n")
            return validate(("2024-01-01", path))

    def test_duplicate_and_conflict_are_separated(self):
        a = "2024-01-01,202401010000001,ABC,12,13,2,10.50,21"
        b = "2024-01-01,202401010000002,ABC,12,13,3,10,30"
        result = self.run_csv([a, a, b, b.replace(",3,10,30", ",4,10,40")])
        self.assertEqual((result["valid_contracts"], result["exact_duplicates"], result["conflicting_ids"]), (1, 1, 1))
        self.assertEqual(result["turnover_npr"], "21.00")
        self.assertEqual(result["complete_session"], "UNESTABLISHED")

    def test_wrong_date_and_nonpositive_values_are_excluded(self):
        result = self.run_csv([
            "2024-01-02,202401020000001,ABC,12,13,2,10,20",
            "2024-01-01,202401010000002,ABC,12,13,0,10,0",
        ])
        self.assertEqual((result["valid_contracts"], result["wrong_session"], result["invalid_rows"]), (0, 1, 1))

    def test_safe_validate_quarantines_malformed_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "malformed.csv"
            raw = b'date,transaction_no,symbol,buyer,seller,quantity,rate,amount\n2024-01-01,"202401010000001,ABC,12,13,2,10,20\n'
            path.write_bytes(raw)
            result = safe_validate(("2024-01-01", path))
        import hashlib
        self.assertEqual(result["activity"], "ERROR_Error")
        self.assertEqual(result["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(result["byte_count"], len(raw))
        self.assertEqual(result["complete_session"], "UNESTABLISHED")

    def test_safe_validate_preserves_original_error_when_file_cannot_be_reopened(self):
        path = Path("unreadable-source.csv")
        with (patch.object(Path, "read_bytes", side_effect=PermissionError("denied")),
              patch.object(Path, "is_file", return_value=True)):
            result = safe_validate(("2024-01-01", path))
        self.assertEqual(result["activity"], "ERROR_PermissionError")
        self.assertEqual(result["sha256"], "")
        self.assertEqual(result["byte_count"], 0)
        self.assertEqual(result["complete_session"], "UNESTABLISHED")

    def test_legacy_short_transaction_ids_are_validated_as_opaque_daily_ids(self):
        result = self.run_csv([
            "2018-12-17,96,ABC,12,13,2,10,20",
            "2018-12-17,95,XYZ,14,15,3,11,33",
        ])
        self.assertEqual(result["valid_contracts"], 2)
        self.assertEqual(result["quantity"], 5)
        self.assertEqual(result["turnover_npr"], "53")
        self.assertEqual(result["wrong_session"], 0)
        self.assertEqual(result["invalid_rows"], 0)
        self.assertEqual(result["amount_mismatches"], 0)

    def test_unsupported_intermediate_transaction_id_length_is_rejected(self):
        result = self.run_csv([
            "2024-01-01,12345,ABC,12,13,2,10,20",
        ])
        self.assertEqual(result["valid_contracts"], 0)
        self.assertEqual(result["invalid_rows"], 1)

    def test_alternate_integer_quantity_and_broker_coverage(self):
        result = self.run_csv(
            ["202401010000001,ABC,0,13,2.0,10,20.1,2024-01-01"],
            header="transaction,symbol,buyer,seller,quantity,rate,amount,date",
        )
        self.assertEqual((result["valid_contracts"], result["broker_pair_numeric"], result["amount_mismatches"]), (1, 0, 1))
