import csv
import hashlib
import tempfile
import unittest
from pathlib import Path

from reconcile_ohlcv_source_daily import reconcile_ohlcv_sources


class OhlcvSourceDailyReconciliationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.a = self.root / "source-a.csv"
        self.b = self.root / "source-b.csv"
        self.controls = self.root / "controls.csv"

    def tearDown(self):
        self.tmp.cleanup()

    def write_rows(self, path, rows):
        with path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=[
                "source_id","symbol","date","open","high","low","close","volume","turnover"])
            writer.writeheader()
            writer.writerows(rows)

    def row(self, source, symbol="AAA", close="10", volume="100", open="9", high="11", low="8", turnover="900"):
        return {"source_id":source,"symbol":symbol,"date":"2026-11-24",
                "open":open,"high":high,"low":low,"close":close,"volume":volume,
                "turnover":turnover}

    def test_daily_source_totals_and_cross_source_match(self):
        self.write_rows(self.a, [self.row("A")])
        self.write_rows(self.b, [self.row("B")])
        result = reconcile_ohlcv_sources([self.a, self.b])
        self.assertEqual(result["source_date_count"], 2)
        self.assertEqual(result["daily_source_totals"][0]["total_volume"], "100")
        self.assertEqual(result["daily_source_totals"][0]["total_turnover_npr"], "900")
        self.assertEqual(result["cross_source_comparisons"][0]["classification"], "exact_cross_source_match")
        self.assertFalse(result["promotion_allowed"])

    def test_empty_input_list_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "at least one source CSV"):
            reconcile_ohlcv_sources([])

    def test_empty_source_csv_is_rejected(self):
        self.a.write_text(
            "source_id,symbol,date,open,high,low,close,volume\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "empty input requires an explicit source_id"):
            reconcile_ohlcv_sources([self.a])

    def test_input_file_manifest_pins_exact_bytes_and_source_id(self):
        self.write_rows(self.a, [self.row("A")])
        result = reconcile_ohlcv_sources([self.a])
        record = result["input_files"][0]
        raw = self.a.read_bytes()
        self.assertEqual(record["source_id"], "A")
        self.assertEqual(record["byte_count"], len(raw))
        self.assertEqual(record["sha256"], hashlib.sha256(raw).hexdigest())

    def test_explicit_source_id_supports_downloaded_csv_without_source_column(self):
        self.a.write_text(
            "symbol,date,open,high,low,close,volume,turnover\n"
            "AAA,2026-11-24,9,11,8,10,100,900\n", encoding="utf-8")
        result = reconcile_ohlcv_sources([self.a], source_ids=["ShareSansar"])
        self.assertEqual(result["daily_source_totals"][0]["source_id"], "ShareSansar")
        self.assertEqual(result["daily_source_totals"][0]["total_turnover_npr"], "900")

    def test_explicit_source_id_must_match_embedded_source_id(self):
        self.write_rows(self.a, [self.row("embedded")])
        with self.assertRaisesRegex(ValueError, "conflicts with explicit input source ID"):
            reconcile_ohlcv_sources([self.a], source_ids=["different"])

    def test_numeric_formatting_does_not_create_false_mismatch(self):
        self.write_rows(self.a, [self.row("A", open="9.0", volume="100.0", turnover="900.00")])
        self.write_rows(self.b, [self.row("B", open="9", volume="100", turnover="900")])
        result = reconcile_ohlcv_sources([self.a, self.b])
        item = result["cross_source_comparisons"][0]
        self.assertEqual(item["classification"], "exact_cross_source_match")
        self.assertTrue(item["turnover_equal"])

    def test_hclv_match_with_open_difference_is_distinguished(self):
        self.write_rows(self.a, [self.row("A", open="9", turnover="900")])
        self.write_rows(self.b, [self.row("B", open="9.5", turnover="901")])
        result = reconcile_ohlcv_sources([self.a, self.b])
        item = result["cross_source_comparisons"][0]
        self.assertEqual(item["classification"], "exact_hclv_open_difference")
        self.assertEqual(item["matched_fields"], ["high", "low", "close", "volume"])
        self.assertTrue(item["hclv_exact"])
        self.assertFalse(item["ohlcv_exact"])
        self.assertTrue(item["turnover_comparable"])
        self.assertFalse(item["turnover_equal"])

    def test_missing_turnover_remains_null_and_is_not_volume(self):
        self.a.write_text(
            "source_id,symbol,date,open,high,low,close,volume\n"
            "A,AAA,2026-11-24,9,11,8,10,100\n", encoding="utf-8")
        result = reconcile_ohlcv_sources([self.a])
        daily = result["daily_source_totals"][0]
        self.assertEqual(daily["total_volume"], "100")
        self.assertFalse(daily["turnover_complete"])
        self.assertIsNone(daily["total_turnover_npr"])
        self.assertEqual(result["field_semantics"]["volume"], "shares traded; never substitute for turnover")

    def test_turnover_control_total_is_checked_separately(self):
        self.write_rows(self.a, [self.row("A", turnover="900")])
        with self.controls.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=[
                "source_id", "date", "row_count", "total_volume", "total_turnover_npr"])
            writer.writeheader()
            writer.writerow({"source_id":"A","date":"2026-11-24","row_count":1,
                             "total_volume":"100","total_turnover_npr":"901"})
        result = reconcile_ohlcv_sources([self.a], self.controls, source_ids=["A"])
        self.assertEqual(result["control_total_results"][0]["differences"], ["total_turnover_npr"])

    def test_cross_source_conflict_preserves_both_values(self):
        self.write_rows(self.a, [self.row("A", close="10")])
        self.write_rows(self.b, [self.row("B", close="10.01")])
        result = reconcile_ohlcv_sources([self.a, self.b])
        item = result["cross_source_comparisons"][0]
        self.assertEqual(item["classification"], "partial_cross_source_match")
        self.assertEqual(item["source_values"]["A"][0]["close"], "10")
        self.assertEqual(item["source_values"]["B"][0]["close"], "10.01")

    def test_all_numeric_fields_differ_is_a_full_conflict(self):
        self.write_rows(self.a, [self.row("A", open="9", close="10", volume="100", turnover="900")])
        self.write_rows(self.b, [self.row("B", open="9.5", high="12", low="7", close="10.5", volume="101", turnover="901")])
        result = reconcile_ohlcv_sources([self.a, self.b])
        item = result["cross_source_comparisons"][0]
        self.assertEqual(item["classification"], "cross_source_conflict")
        self.assertEqual(item["matched_fields"], [])
        self.assertFalse(item["hclv_exact"])
        self.assertFalse(item["ohlcv_exact"])

    def test_duplicate_source_symbol_date_is_preserved_and_flagged(self):
        self.write_rows(self.a, [self.row("A"), self.row("A")])
        result = reconcile_ohlcv_sources([self.a])
        self.assertEqual(result["duplicate_source_symbol_dates"][0]["row_count"], 2)

    def test_daily_control_totals_are_compared_exactly(self):
        self.write_rows(self.a, [self.row("A")])
        with self.controls.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=["source_id","date","row_count","total_volume"])
            writer.writeheader()
            writer.writerow({"source_id":"A","date":"2026-11-24","row_count":1,"total_volume":"100"})
        result = reconcile_ohlcv_sources([self.a], self.controls)
        self.assertEqual(result["control_total_results"][0]["status"], "passed")

    def test_control_total_mismatch_fails(self):
        self.write_rows(self.a, [self.row("A")])
        with self.controls.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=["source_id","date","row_count","total_volume"])
            writer.writeheader()
            writer.writerow({"source_id":"A","date":"2026-11-24","row_count":2,"total_volume":"99"})
        result = reconcile_ohlcv_sources([self.a], self.controls)
        self.assertEqual(result["control_total_results"][0]["status"], "failed")

    def test_control_date_without_source_rows_is_failed(self):
        self.write_rows(self.a, [])
        with self.controls.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=["source_id","date","row_count","total_volume"])
            writer.writeheader()
            writer.writerow({"source_id":"A","date":"2026-11-24","row_count":1,"total_volume":"100"})
        result = reconcile_ohlcv_sources([self.a], self.controls, source_ids=["A"])
        self.assertEqual(result["control_total_results"][0]["differences"], ["missing_source_rows"])

    def test_invalid_ohlc_bounds_rejected(self):
        self.write_rows(self.a, [self.row("A")])
        content = self.a.read_text(encoding="utf-8")
        self.a.write_text(content.replace(",9,11,8,10,", ",9,7,8,10,"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "invalid_ohlc_bounds"):
            reconcile_ohlcv_sources([self.a])

    def test_duplicate_csv_headers_rejected(self):
        self.a.write_text(
            "source_id,symbol,date,open,high,low,close,volume,volume\n",
            encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate CSV headers"):
            reconcile_ohlcv_sources([self.a])

    def test_extra_unmapped_csv_column_rejected(self):
        self.a.write_text(
            "source_id,symbol,date,open,high,low,close,volume,extra\n"
            "A,AAA,2026-11-24,9,11,8,10,100,unmapped\n",
            encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unsupported columns"):
            reconcile_ohlcv_sources([self.a])

    def test_invalid_control_totals_rejected(self):
        self.write_rows(self.a, [self.row("A")])
        for row_count, total_volume in [("-1","100"), ("1","NaN"), ("1","Infinity")]:
            with self.subTest(row_count=row_count, total_volume=total_volume):
                with self.controls.open("w", newline="", encoding="utf-8") as stream:
                    writer = csv.DictWriter(stream, fieldnames=["source_id","date","row_count","total_volume"])
                    writer.writeheader()
                    writer.writerow({"source_id":"A","date":"2026-11-24",
                                     "row_count":row_count,"total_volume":total_volume})
                with self.assertRaisesRegex(ValueError, "control line"):
                    reconcile_ohlcv_sources([self.a], self.controls)

    def test_invalid_ohlcv_numeric_rejected(self):
        self.write_rows(self.a, [self.row("A", volume="NaN")])
        with self.assertRaisesRegex(ValueError, "must be finite"):
            reconcile_ohlcv_sources([self.a])


if __name__ == "__main__":
    unittest.main()
