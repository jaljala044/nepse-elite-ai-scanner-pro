import unittest

from build_ohlcv_recovery_overlay import _matches_candidate_to_secondary


class RecoveryOverlayTests(unittest.TestCase):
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

    def test_non_open_conflict_is_not_accepted(self):
        candidate = {"candidate_evidence": {"values": {
            "open": "9", "high": "11", "low": "8", "close": "9", "volume": "100",
        }}}
        secondary = {"high": "10", "low": "8", "close": "9", "volume": "100"}
        self.assertEqual(_matches_candidate_to_secondary(candidate, secondary), (False, True))


if __name__ == "__main__":
    unittest.main()
