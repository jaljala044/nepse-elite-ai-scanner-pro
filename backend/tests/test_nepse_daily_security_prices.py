import unittest
from pathlib import Path

from capture_nepse_daily_security_prices import analyze_daily_payload


class NepseDailySecurityPriceTests(unittest.TestCase):
    def test_unique_rows_for_requested_date_are_review_only(self):
        payload = {"content": [
            {"businessDate": "2026-11-19", "symbol": "ABC"},
            {"businessDate": "2026-11-19", "symbol": "XYZ"},
        ], "totalPages": 1, "totalElements": 2}
        result = analyze_daily_payload(payload, "2026-11-19")
        self.assertEqual(result["status"], "ROWS_RETURNED_REVIEW_ONLY")
        self.assertEqual(result["unique_symbol_count"], 2)

    def test_empty_rows_are_unknown_not_no_trade(self):
        self.assertEqual(analyze_daily_payload({"content": []}, "2026-11-19")["status"],
                         "UNKNOWN_NO_ROWS_NOT_ZERO_TRADE")

    def test_duplicate_symbol_and_wrong_date_are_exceptions(self):
        payload = {"content": [
            {"businessDate": "2026-11-19", "symbol": "ABC"},
            {"businessDate": "2026-11-19", "symbol": "ABC"},
            {"businessDate": "2026-11-20", "symbol": "XYZ"},
        ]}
        result = analyze_daily_payload(payload, "2026-11-19")
        self.assertEqual(result["status"], "REVIEW_EXCEPTIONS")
        self.assertEqual(result["duplicate_symbols"], ["ABC"])
        self.assertEqual(len(result["out_of_range_rows"]), 1)

    def test_pagination_incomplete_is_flagged(self):
        payload = {"content": [{"businessDate": "2026-11-19", "symbol": "ABC"}],
                   "totalPages": 2, "totalElements": 501}
        result = analyze_daily_payload(payload, "2026-11-19")
        self.assertTrue(result["pagination_incomplete"])
        self.assertEqual(result["status"], "REVIEW_EXCEPTIONS")

    def test_invalid_ohlc_geometry_is_flagged_as_review_exception(self):
        payload = {"content": [{
            "businessDate": "2026-12-18", "symbol": "AHPC",
            "openPrice": "10.0", "highPrice": "9.5",
            "lowPrice": "10.0", "closePrice": "9.5",
        }], "totalPages": 1, "totalElements": 1}
        result = analyze_daily_payload(payload, "2026-12-18")
        self.assertEqual(result["status"], "REVIEW_EXCEPTIONS")
        self.assertEqual(result["invalid_rows"][0]["reason"], "invalid_ohlc_geometry")

    def test_partial_and_nonfinite_ohlc_fields_are_rejected(self):
        cases = [
            {"openPrice": "10", "highPrice": "12", "lowPrice": "9"},
            {"openPrice": "10", "highPrice": "NaN", "lowPrice": "9", "closePrice": "11"},
            {"openPrice": "10", "highPrice": "12", "lowPrice": "0", "closePrice": "11"},
            {"openPrice": True, "highPrice": "12", "lowPrice": "9", "closePrice": "11"},
        ]
        for fields in cases:
            with self.subTest(fields=fields):
                row = {"businessDate": "2026-12-18", "symbol": "AHPC", **fields}
                result = analyze_daily_payload({"content": [row]}, "2026-12-18")
                self.assertEqual(result["status"], "REVIEW_EXCEPTIONS")
                self.assertEqual(result["invalid_rows"][0]["reason"], "invalid_or_partial_ohlc_fields")

    def test_explicit_null_ohlc_fields_are_not_absent(self):
        for fields in (
            {"openPrice": None},
            {key: None for key in ("openPrice", "highPrice", "lowPrice", "closePrice")},
        ):
            with self.subTest(fields=fields):
                row = {"businessDate": "2026-12-18", "symbol": "AHPC", **fields}
                result = analyze_daily_payload({"content": [row]}, "2026-12-18")
                self.assertEqual(result["status"], "REVIEW_EXCEPTIONS")
                self.assertEqual(result["invalid_rows"][0]["reason"], "invalid_or_partial_ohlc_fields")

    def test_conflicting_or_invalid_ohlc_aliases_are_review_exceptions(self):
        for alias in ("12", None, True, "NaN"):
            with self.subTest(alias=alias):
                row = {
                    "businessDate": "2026-12-18", "symbol": "AHPC",
                    "openPrice": "10", "open": alias,
                    "highPrice": "12", "lowPrice": "9", "closePrice": "11",
                }
                result = analyze_daily_payload({"content": [row]}, "2026-12-18")
                self.assertEqual(result["status"], "REVIEW_EXCEPTIONS")
                expected = ("conflicting_ohlc_aliases" if alias == "12"
                            else "invalid_or_partial_ohlc_fields")
                self.assertEqual(result["invalid_rows"][0]["reason"], expected)

    def test_equivalent_ohlc_aliases_remain_review_only(self):
        row = {
            "businessDate": "2026-12-18", "symbol": "AHPC",
            "openPrice": "10.00", "open": 10,
            "highPrice": "12", "lowPrice": "9", "closePrice": "11",
        }
        result = analyze_daily_payload({"content": [row]}, "2026-12-18")
        self.assertEqual(result["status"], "ROWS_RETURNED_REVIEW_ONLY")
        self.assertEqual(result["invalid_rows"], [])

    def test_valid_ohlc_geometry_remains_review_only(self):
        row = {
            "businessDate": "2026-12-18", "symbol": "AHPC",
            "openPrice": "10.0", "highPrice": "12.0",
            "lowPrice": "9.0", "closePrice": "11.0",
        }
        result = analyze_daily_payload({"content": [row]}, "2026-12-18")
        self.assertEqual(result["status"], "ROWS_RETURNED_REVIEW_ONLY")
        self.assertEqual(result["invalid_rows"], [])

    def test_nested_page_shape_is_supported(self):
        payload = {"securityDailyTradeStatVos": {"content": [
            {"businessDate": "2026-11-19", "symbol": "ABC"}
        ], "totalPages": 1, "totalElements": 1}}
        self.assertEqual(analyze_daily_payload(payload, "2026-11-19")["status"],
                         "ROWS_RETURNED_REVIEW_ONLY")


class NepseDailySecurityCaptureWorkflowContractTests(unittest.TestCase):
    def test_workflow_uses_the_existing_capture_cli_and_supported_arguments(self):
        root = Path(__file__).resolve().parents[2]
        workflow = (root / ".github/workflows/capture-nepse-price-volume-daily.yml").read_text(encoding="utf-8")
        script_path = root / "backend/capture_nepse_daily_security_prices.py"
        self.assertTrue(script_path.is_file())
        script = script_path.read_text(encoding="utf-8")
        self.assertIn("backend/capture_nepse_daily_security_prices.py", workflow)
        self.assertIn("--dates", workflow)
        self.assertIn("--output-dir", workflow)
        self.assertIn('parser.add_argument("--dates"', script)
        self.assertIn('parser.add_argument("--output-dir"', script)
        self.assertNotIn("capture_nepse_price_volume_history.py", workflow)
        self.assertNotIn("--start ", workflow)
        self.assertNotIn("--end ", workflow)

    def test_workflow_reads_the_capture_report_schema_before_archiving(self):
        root = Path(__file__).resolve().parents[2]
        workflow = (root / ".github/workflows/capture-nepse-price-volume-daily.yml").read_text(encoding="utf-8")
        for field in ("date_reports", "capture_event", "origin_verified",
                      "query_business_date", "analysis", "row_count", "raw_file"):
            self.assertIn(field, workflow)
        self.assertNotIn("day_reports", workflow)
        self.assertIn("GITHUB_RUN_ID", workflow)
        self.assertIn("GITHUB_RUN_ATTEMPT", workflow)
        self.assertIn("Refusing to overwrite existing evidence run", workflow)


if __name__ == "__main__":
    unittest.main()
