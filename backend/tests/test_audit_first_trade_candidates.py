import csv
import hashlib
import tempfile
import unittest
from pathlib import Path

from audit_first_trade_candidates import audit_first_trade_candidates


class FirstTradeCandidateAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.a = self.root / "a.csv"
        self.b = self.root / "b.csv"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, path, rows, *, ohlc=True, source_id=True):
        fields = (["source_id"] if source_id else []) + ["symbol", "date"]
        if ohlc:
            fields += ["open", "high", "low", "close"]
        fields += ["volume"]
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)

    def row(self, day, volume="100", symbol="AAA", source="A",
            open="9", high="11", low="8", close="10"):
        return {"source_id": source, "symbol": symbol, "date": day,
                "open": open, "high": high, "low": low, "close": close,
                "volume": volume}

    def candidate(self, result, symbol="AAA", source="A"):
        return next(x for x in result["candidates"]
                    if x["symbol"] == symbol and x["source_id"] == source)

    def test_first_positive_at_archive_boundary_is_candidate_not_verified_trade(self):
        self.write(self.a, [self.row("2016-01-03")])
        result = audit_first_trade_candidates([self.a])
        item = self.candidate(result)
        self.assertEqual(item["candidate_classification"], "archive_boundary_first_positive_candidate")
        self.assertEqual(item["first_positive_volume_date"], "2016-01-03")
        self.assertFalse(item["first_trade_verified"])
        self.assertFalse(item["lifecycle_valid_from_inferred"])
        self.assertFalse(result["promotion_allowed"])

    def test_earlier_zero_volume_rows_are_not_treated_as_first_trade(self):
        self.write(self.a, [
            self.row("2016-01-04", volume="0"),
            self.row("2016-01-03", volume="0"),
            self.row("2016-01-05", volume="25"),
        ])
        result = audit_first_trade_candidates([self.a])
        item = self.candidate(result)
        self.assertEqual(item["first_available_archive_date"], "2016-01-03")
        self.assertEqual(item["first_positive_volume_date"], "2016-01-05")
        self.assertEqual(item["candidate_classification"], "positive_volume_after_earlier_archive_rows")

    def test_invalid_ohlc_positive_volume_is_not_a_valid_price_bar(self):
        self.write(self.a, [self.row("2016-01-03", open="0")])
        result = audit_first_trade_candidates([self.a])
        item = self.candidate(result)
        self.assertEqual(item["candidate_classification"], "positive_volume_on_invalid_ohlc_bar")
        self.assertFalse(item["first_positive_volume_bar_valid"])
        self.assertFalse(item["first_trade_verified"])

    def test_missing_ohlc_fields_remain_unverified(self):
        self.write(self.a, [{"source_id":"A","symbol":"AAA","date":"2016-01-03","volume":"5"}], ohlc=False)
        result = audit_first_trade_candidates([self.a])
        item = self.candidate(result)
        self.assertIsNone(item["first_positive_volume_bar_valid"])
        self.assertEqual(item["candidate_classification"], "positive_volume_ohlc_unverified")

    def test_blank_ohlc_values_remain_unverified(self):
        self.write(self.a, [self.row("2016-01-03", open="", high="", low="", close="")])
        result = audit_first_trade_candidates([self.a])
        item = self.candidate(result)
        self.assertIsNone(item["first_positive_volume_bar_valid"])
        self.assertEqual(item["first_positive_volume_bar_reason"], "ohlc_values_missing")

    def test_duplicate_first_positive_rows_are_flagged_not_selected(self):
        self.write(self.a, [
            self.row("2016-01-03", volume="10"),
            self.row("2016-01-03", volume="15"),
        ])
        result = audit_first_trade_candidates([self.a])
        item = self.candidate(result)
        self.assertEqual(item["first_positive_volume_row_count"], 2)
        self.assertEqual(item["candidate_classification"], "duplicate_first_positive_date_rows_review_required")
        self.assertIsNone(item["first_positive_volume_bar_valid"])

    def test_no_positive_volume_is_not_converted_to_zero_price_signal(self):
        self.write(self.a, [
            self.row("2016-01-03", volume="0"),
            self.row("2016-01-04", volume="0"),
        ])
        result = audit_first_trade_candidates([self.a])
        item = self.candidate(result)
        self.assertIsNone(item["first_positive_volume_date"])
        self.assertEqual(item["candidate_classification"], "no_positive_volume_observed")

    def test_cross_source_date_conflict_is_preserved(self):
        self.write(self.a, [self.row("2016-01-03", source="A")])
        self.write(self.b, [self.row("2016-01-04", source="B")])
        result = audit_first_trade_candidates([self.a, self.b])
        comparison = result["cross_source_date_comparison"][0]
        self.assertEqual(comparison["classification"], "source_first_positive_date_conflict")
        self.assertFalse(comparison["date_agreement"])

    def test_single_source_is_not_reported_as_cross_source_agreement(self):
        self.write(self.a, [self.row("2016-01-03", source="A")])
        result = audit_first_trade_candidates([self.a])
        comparison = result["cross_source_date_comparison"][0]
        self.assertEqual(comparison["classification"], "single_source_only_no_crosscheck")
        self.assertIsNone(comparison["date_agreement"])

    def test_matching_source_dates_are_not_called_verified(self):
        self.write(self.a, [self.row("2016-01-03", source="A")])
        self.write(self.b, [self.row("2016-01-03", source="B")])
        result = audit_first_trade_candidates([self.a, self.b])
        comparison = result["cross_source_date_comparison"][0]
        self.assertEqual(comparison["classification"], "secondary_source_date_agreement_not_verification")
        self.assertTrue(comparison["date_agreement"])
        self.assertFalse(result["first_trade_verified"])

    def test_explicit_source_id_and_exact_file_hash_are_recorded(self):
        self.write(self.a, [{"symbol":"AAA","date":"2016-01-03","open":"9","high":"11",
                             "low":"8","close":"10","volume":"5"}], source_id=False)
        result = audit_first_trade_candidates([self.a], source_ids=["ShareSansar"])
        record = result["input_files"][0]
        self.assertEqual(record["source_id"], "ShareSansar")
        self.assertEqual(record["sha256"], hashlib.sha256(self.a.read_bytes()).hexdigest())

    def test_one_input_file_cannot_mix_source_identities(self):
        self.write(self.a, [
            self.row("2016-01-03", source="A"),
            self.row("2016-01-04", source="B"),
        ])
        with self.assertRaisesRegex(ValueError, "multiple_source_ids_in_one_input_file"):
            audit_first_trade_candidates([self.a])

    def test_source_id_override_conflict_is_rejected(self):
        self.write(self.a, [self.row("2016-01-03", source="A")])
        with self.assertRaisesRegex(ValueError, "conflicts_with_override"):
            audit_first_trade_candidates([self.a], source_ids=["B"])

    def test_empty_input_and_mismatched_source_ids_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "at least one source CSV"):
            audit_first_trade_candidates([])
        with self.assertRaisesRegex(ValueError, "align one-to-one"):
            audit_first_trade_candidates([self.a], source_ids=[])


if __name__ == "__main__":
    unittest.main()
