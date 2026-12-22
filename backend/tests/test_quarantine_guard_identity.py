import unittest

from app.quarantine_guard import filter_quarantined_feature_rows


class QuarantineFeatureIdentityTests(unittest.TestCase):
    def test_market_row_without_symbol_is_withheld(self):
        rows = [
            {"record_type": "ohlcv", "session_date": "2026-12-21",
             "close": 100},
            {"record_type": "ohlcv", "symbol": "NABIL",
             "session_date": "2026-12-21", "close": 100},
        ]
        result = filter_quarantined_feature_rows(rows, keys=None)
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["symbol"], "NABIL")

    def test_market_row_without_canonical_session_date_is_withheld(self):
        rows = [
            {"record_type": "ohlcv", "symbol": "NABIL", "date": "2026-12-21x",
             "close": 100},
            {"record_type": "ohlcv", "symbol": "NABIL",
             "session_date": "2026-12-21", "close": 100},
        ]
        result = filter_quarantined_feature_rows(rows, keys=frozenset())
        # A malformed session identity poisons the symbol's series; do not
        # retain other rows for that symbol as if the history were complete.
        self.assertEqual(result, [])

    def test_non_market_records_keep_their_existing_filter_behavior(self):
        rows = [{"record_type": "metadata", "value": "x"}]
        self.assertEqual(filter_quarantined_feature_rows(rows, keys=None), rows)


if __name__ == "__main__":
    unittest.main()
