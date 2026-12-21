import unittest
from unittest.mock import patch

from app import main


class LiveHistoryUploadSeparationTests(unittest.TestCase):
    def test_csv_upload_rows_are_not_passed_as_certified_history(self):
        old_data = main.DATA
        old_universe = main.EQUITY_UNIVERSE
        try:
            main.DATA = {"AAA": [{
                "date": "2026-12-01", "open": 10, "high": 11,
                "low": 9, "close": 10, "volume": 100}]}
            main.EQUITY_UNIVERSE = {"symbols": ["AAA"]}
            with patch("app.live_market.live_history", return_value={
                "certified_rows": [], "provisional_rows": [],
                "latest_certified_session": None, "certified": False}) as builder:
                result = main.live_history("AAA")
            self.assertEqual(builder.call_args.args[1], [])
            self.assertEqual(result["certified_rows"], [])
            self.assertEqual(result["latest_certified_session"], None)
            self.assertEqual(result["uploaded_unverified_row_count"], 1)
            self.assertEqual(
                result["uploaded_unverified_rows"][0]["data_class"],
                "interactive_upload_unverified")
        finally:
            main.DATA = old_data
            main.EQUITY_UNIVERSE = old_universe


if __name__ == "__main__":
    unittest.main()
