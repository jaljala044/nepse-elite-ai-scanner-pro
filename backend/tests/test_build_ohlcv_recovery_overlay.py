import unittest

from build_ohlcv_recovery_overlay import _matches_candidate_to_secondary, _matching_secondary_rows, _valid_candidate_ohlcv, build_overlay


class RecoveryOverlayTests(unittest.TestCase):
    def test_duplicate_candidate_evidence_key_is_rejected(self):
        duplicate = {"symbol": "MERO", "trade_date": "2026-04-24"}
        with self.assertRaisesRegex(ValueError, "duplicate or invalid candidate evidence key"):
            build_overlay({}, {"candidates": [duplicate, duplicate]}, {"records": []})

    def test_duplicate_floorsheet_evidence_key_is_rejected(self):
        duplicate = {"symbol": "MERO", "date": "2026-04-24"}
        with self.assertRaisesRegex(ValueError, "duplicate or invalid floorsheet evidence key"):
            build_overlay({}, {"candidates": []}, {"records": [duplicate, duplicate]})

    def test_candidate_requires_all_non_open_fields_and_open_in_range(self):
        candidate = {"candidate_evidence": {"values": {
            "open": "9", "high": "10", "low": "8", "close": "9", "volume": "100",
        }}}
        secondary = {"high": "10", "low": "8", "close": "9", "volume": "100"}
        self.assertEqual(_matches_candidate_to_secondary(candidate, secondary), (True, True))

    def test_open_outside_secondary_range_is_not_accepted(self):
        candidate = {"candidate_evidence": {"values": {
            "open": "7", "high": "10", "low": "8", "close": "9", "volume": "100",
        }}}
        secondary = {"high": "10", "low": "8", "close": "9", "volume": "100"}
        self.assertEqual(_matches_candidate_to_secondary(candidate, secondary), (True, False))

    def test_owner_approved_missing_date_candidate_requires_valid_ohlcv(self):
        valid = {"open": "9", "high": "10", "low": "8", "close": "9", "volume": "100"}
        invalid = {"open": "11", "high": "10", "low": "8", "close": "9", "volume": "100"}
        self.assertTrue(_valid_candidate_ohlcv(valid))
        self.assertFalse(_valid_candidate_ohlcv(invalid))

    def test_ambiguous_secondary_rows_can_be_disambiguated_by_candidate(self):
        candidate = {"candidate_evidence": {"values": {
            "open": "9", "high": "10", "low": "8", "close": "9", "volume": "100",
        }}}
        rows = [
            {"high": "11", "low": "8", "close": "9", "volume": "100"},
            {"high": "10", "low": "8", "close": "9", "volume": "100"},
        ]
        self.assertEqual(_matching_secondary_rows(candidate, rows), [rows[1]])

    def test_non_open_conflict_is_not_accepted(self):
        candidate = {"candidate_evidence": {"values": {
            "open": "9", "high": "11", "low": "8", "close": "9", "volume": "100",
        }}}
        secondary = {"high": "10", "low": "8", "close": "9", "volume": "100"}
        self.assertEqual(_matches_candidate_to_secondary(candidate, secondary), (False, True))


if __name__ == "__main__":
    unittest.main()
