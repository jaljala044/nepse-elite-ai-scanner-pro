import unittest
from datetime import date

from audit_ohlcv_archives import _repository_snapshot, audit_ohlcv_csv, nepse_weekly_calendar_classification


class AuditOhlcvCsvTests(unittest.TestCase):
    def test_header_only_csv_returns_zero_repeat_classification_counts(self):
        result = audit_ohlcv_csv(
            b"Date,Open,High,Low,Close,Volume\n",
            "03_stock_charts_ohlcv/EMPTY_OHLCV.csv",
        )
        self.assertEqual(result["rows"], 0)
        self.assertEqual(result["repeated_adjacent_calendar_rows"], 0)
        self.assertEqual(result["repeated_weekly_closure_rows"], 0)
        self.assertEqual(result["repeated_scheduled_trading_weekday_rows"], 0)
        self.assertEqual(result["unclassified_calendar_rows"], 0)

    def test_numeric_formatting_is_normalized_and_consecutive_repeat_is_flagged(self):
        content = (
            "Date,Open,High,Low,Close,Volume\n"
            "2024-01-02,10.00,11.0,9.00,10.50,100.0\n"
            "2024-01-03,10,11,9,10.5,100\n"
        ).encode()
        result = audit_ohlcv_csv(content, "03_stock_charts_ohlcv/TEST_OHLCV.csv")
        self.assertEqual(result["valid_rows"], 2)
        self.assertEqual(result["unique_dates"], 2)
        self.assertEqual(result["invalid_rows"], [])
        self.assertEqual(result["repeated_adjacent_calendar_rows"], 1)
        self.assertEqual(result["observations"]["2024-01-02"][0]["volume"], "100")
        self.assertEqual(result["observations"]["2024-01-02"][0]["source_csv_line"], 2)

    def test_2020_suspension_and_restricted_session_policy_is_explicit(self):
        self.assertEqual(nepse_weekly_calendar_classification(date(2020, 5, 11)), "unclassified_calendar_day")
        self.assertEqual(\n            nepse_weekly_calendar_classification(date(2020, 5, 12)),\n            "restricted_exceptional_session",\n        )
        self.assertEqual(nepse_weekly_calendar_classification(date(2020, 5, 13)), "restricted_exceptional_session")
        self.assertEqual(nepse_weekly_calendar_classification(date(2020, 5, 14)), "unclassified_calendar_day")

    def test_nepse_weekly_schedule_before_2026_change(self):
        self.assertEqual(nepse_weekly_calendar_classification(date(2024, 3, 8)), "weekly_closure")  # Friday
        self.assertEqual(nepse_weekly_calendar_classification(date(2024, 3, 9)), "weekly_closure")  # Saturday
        self.assertEqual(nepse_weekly_calendar_classification(date(2024, 3, 10)), "scheduled_trading_weekday")  # Sunday

    def test_dated_friday_regimes_are_classified_correctly(self):
        self.assertEqual(nepse_weekly_calendar_classification(date(2021, 6, 18)), "restricted_odd_lot_only_session")  # Friday odd-lot only
        self.assertEqual(nepse_weekly_calendar_classification(date(2022, 5, 13)), "restricted_odd_lot_only_session")  # Friday odd-lot only
        self.assertEqual(nepse_weekly_calendar_classification(date(2022, 6, 17)), "restricted_half_day_session")  # Friday half-day
        self.assertEqual(
            nepse_weekly_calendar_classification(date(2020, 5, 12)),
            "restricted_exceptional_session",
        )
        self.assertEqual(nepse_weekly_calendar_classification(date(2022, 9, 23)), "weekly_closure")  # Friday closure restored
        self.assertEqual(nepse_weekly_calendar_classification(date(2020, 4, 3)), "unclassified_calendar_day")  # COVID suspension

    def test_nepse_weekly_schedule_from_2026_04_06(self):
        self.assertEqual(nepse_weekly_calendar_classification(date(2026, 4, 5)), "scheduled_trading_weekday")  # Sunday, old schedule
        self.assertEqual(nepse_weekly_calendar_classification(date(2026, 4, 6)), "scheduled_trading_weekday")  # Monday, new schedule
        self.assertEqual(nepse_weekly_calendar_classification(date(2026, 4, 11)), "weekly_closure")  # Saturday
        self.assertEqual(nepse_weekly_calendar_classification(date(2026, 4, 12)), "weekly_closure")  # Sunday

    def test_repeated_rows_during_suspension_are_unclassified(self):
        content = (
            "Date,Open,High,Low,Close,Volume\n"
            "2020-04-02,10,11,9,10,100\n"
            "2020-04-03,10,11,9,10,100\n"
        ).encode()
        result = audit_ohlcv_csv(content, "03_stock_charts_ohlcv/TEST_OHLCV.csv")
        self.assertEqual(result["repeated_adjacent_calendar_rows"], 1)
        self.assertEqual(result["repeated_weekly_closure_rows"], 0)
        self.assertEqual(result["repeated_scheduled_trading_weekday_rows"], 0)
        self.assertEqual(result["unclassified_calendar_rows"], 1)

    def test_repeated_rows_on_odd_lot_friday_are_not_counted_as_regular_sessions(self):
        content = ("Date,Open,High,Low,Close,Volume\n2021-06-17,10,11,9,10,100\n2021-06-18,10,11,9,10,100\n").encode()
        result = audit_ohlcv_csv(content, "03_stock_charts_ohlcv/TEST_OHLCV.csv")
        self.assertEqual(result["repeated_restricted_odd_lot_rows"], 1)
        self.assertEqual(result["repeated_scheduled_trading_weekday_rows"], 0)

    def test_repeated_rows_on_half_day_friday_are_separately_classified(self):
        content = ("Date,Open,High,Low,Close,Volume\n2022-06-16,10,11,9,10,100\n2022-06-17,10,11,9,10,100\n").encode()
        result = audit_ohlcv_csv(content, "03_stock_charts_ohlcv/TEST_OHLCV.csv")
        self.assertEqual(result["repeated_restricted_half_day_rows"], 1)
        self.assertEqual(result["repeated_scheduled_trading_weekday_rows"], 0)

    def test_repeated_rows_are_split_by_weekly_closure_vs_trading_weekday(self):
        content = (
            "Date,Open,High,Low,Close,Volume\n"
            "2024-03-07,10,11,9,10,100\n"
            "2024-03-08,10,11,9,10,100\n"  # Friday closure
            "2024-03-09,10,11,9,10,100\n"  # Saturday closure
            "2024-03-10,10,11,9,10,100\n"  # Sunday trading weekday
        ).encode()
        result = audit_ohlcv_csv(content, "03_stock_charts_ohlcv/TEST_OHLCV.csv")
        self.assertEqual(result["repeated_adjacent_calendar_rows"], 3)
        self.assertEqual(result["repeated_weekly_closure_rows"], 2)
        self.assertEqual(result["repeated_scheduled_trading_weekday_rows"], 1)
        self.assertEqual(result["unclassified_calendar_rows"], 0)

    def test_duplicate_date_and_out_of_order_are_detected(self):
        content = (
            "Date,Open,High,Low,Close,Volume\n"
            "2024-01-03,10,11,9,10,100\n"
            "2024-01-03,10,11,9,10,100\n"
            "2024-01-02,10,11,9,10,100\n"
        ).encode()
        result = audit_ohlcv_csv(content, "TEST_OHLCV.csv")
        self.assertEqual(result["duplicate_dates"], [{"date": "2024-01-03", "count": 2}])
        self.assertEqual(result["out_of_order_transitions"], 1)

    def test_invalid_ohlc_and_non_integer_volume_are_rejected(self):
        content = (
            "Date,Open,High,Low,Close,Volume\n"
            "2024-01-02,10,9,8,10,100\n"
            "2024-01-03,10,11,9,10,100.5\n"
        ).encode()
        result = audit_ohlcv_csv(content, "TEST_OHLCV.csv")
        self.assertEqual(result["valid_rows"], 0)
        self.assertEqual(len(result["invalid_rows"]), 2)

    def test_scoped_audit_rejects_nonpositive_prices_without_renumbering_rows(self):
        content = (
            "Date,Open,High,Low,Close,Volume\n"
            "2014-12-31,10,11,9,10,200\n"
            "2015-01-01,0,0,0,0,0\n"
            "2015-01-04,10,11,-1,10,200\n"
            "2015-01-05,10,11,9,10,0\n"
        ).encode()
        result = audit_ohlcv_csv(content, "TEST_OHLCV.csv", start_date=date(2015, 1, 1))
        self.assertEqual(result["rows"], 3)
        self.assertEqual(result["valid_rows"], 1)
        self.assertEqual([row["line"] for row in result["invalid_rows"]], [3, 4])
        self.assertTrue(all("must be positive" in row["error"] for row in result["invalid_rows"]))
        self.assertEqual(result["observations"]["2015-01-05"][0]["source_csv_line"], 5)

    def test_missing_required_column_fails_closed(self):
        content = b"Date,Open,High,Low,Close\n2024-01-02,10,11,9,10\n"
        with self.assertRaises(ValueError):
            audit_ohlcv_csv(content, "TEST_OHLCV.csv")


    def test_repository_snapshot_uses_exact_requested_commit_not_default_branch(self):
        class Response:
            status_code = 200
            def __init__(self, payload):
                self.payload = payload
            def json(self):
                return self.payload
            def raise_for_status(self):
                return None

        class Client:
            def __init__(self):
                self.urls = []
            def get(self, url):
                self.urls.append(url)
                if url.endswith("/repos/owner/repo"):
                    return Response({"default_branch": "main"})
                if url.endswith("/commits/" + "a" * 40):
                    return Response({"sha": "a" * 40, "commit": {"tree": {"sha": "b" * 40}}})
                if url.endswith("/git/trees/" + "b" * 40 + "?recursive=1"):
                    return Response({"truncated": False, "tree": []})
                raise AssertionError(f"unexpected URL: {url}")

        client = Client()
        commit, tree, files = _repository_snapshot(client, "owner/repo", "a" * 40)
        self.assertEqual(commit, "a" * 40)
        self.assertEqual(tree, "b" * 40)
        self.assertEqual(files, [])
        self.assertIn("/commits/" + "a" * 40, client.urls[1])

    def test_repository_snapshot_rejects_commit_ref_mismatch(self):
        class Response:
            status_code = 200
            def __init__(self, payload):
                self.payload = payload
            def json(self):
                return self.payload
            def raise_for_status(self):
                return None

        class Client:
            def get(self, url):
                if url.endswith("/repos/owner/repo"):
                    return Response({"default_branch": "main"})
                return Response({"sha": "c" * 40, "commit": {"tree": {"sha": "b" * 40}}})

        with self.assertRaisesRegex(RuntimeError, "requested pinned commit"):
            _repository_snapshot(Client(), "owner/repo", "a" * 40)

if __name__ == "__main__":
    unittest.main()
