import unittest
from datetime import date

from audit_ohlcv_archives import _repository_snapshot, audit_ohlcv_csv


class AuditOhlcvCsvTests(unittest.TestCase):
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

    def test_scoped_audit_keeps_unparseable_dates_out_of_scoped_row_count(self):
        content = (
            "Date,Open,High,Low,Close,Volume\n"
            "not-a-date,10,11,9,10,200\n"
            "2014-12-31,10,11,9,10,200\n"
            "2015-01-01,10,11,9,10,200\n"
        ).encode()
        result = audit_ohlcv_csv(content, "TEST_OHLCV.csv", start_date=date(2015, 1, 1))
        self.assertEqual(result["rows"], 1)
        self.assertEqual(result["valid_rows"], 1)
        self.assertEqual(result["unscoped_invalid_date_row_count"], 1)
        self.assertEqual(len(result["invalid_rows"]), 1)
        self.assertEqual(result["invalid_rows"][0]["scope_status"], "UNSCOPED_INVALID_DATE")
        self.assertEqual(result["invalid_rows"][0]["line"], 2)

    def test_unparseable_dates_remain_counted_without_scope_cutoff(self):
        content = (
            "Date,Open,High,Low,Close,Volume\\n"
            "not-a-date,10,11,9,10,200\\n"
            "2015-01-01,10,11,9,10,200\\n"
        ).encode()
        result = audit_ohlcv_csv(content, "TEST_OHLCV.csv")
        self.assertEqual(result["rows"], 2)
        self.assertEqual(result["valid_rows"], 1)
        self.assertEqual(result["unscoped_invalid_date_row_count"], 1)
        self.assertEqual(len(result["invalid_rows"]), 1)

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
