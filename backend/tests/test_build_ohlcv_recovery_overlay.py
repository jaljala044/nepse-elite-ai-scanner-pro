import unittest

from build_ohlcv_recovery_overlay import _matches_candidate_to_secondary, _matching_secondary_rows, _merge_secondary_with_open, _merge_raw_open_high_with_secondary, _valid_candidate_ohlcv, build_overlay, merge_floor_manifests


class RecoveryOverlayTests(unittest.TestCase):
    def test_duplicate_candidate_evidence_key_is_rejected(self):
        duplicate = {"symbol": "MERO", "trade_date": "2026-04-24"}
        with self.assertRaisesRegex(ValueError, "duplicate or invalid candidate evidence key"):
            build_overlay({}, {"candidates": [duplicate, duplicate]}, {"records": []})

    def test_duplicate_floorsheet_evidence_key_is_rejected(self):
        duplicate = {"symbol": "MERO", "date": "2026-04-24"}
        with self.assertRaisesRegex(ValueError, "duplicate or invalid floorsheet evidence key"):
            build_overlay({}, {"candidates": []}, {"records": [duplicate, duplicate]})

    def test_additional_floor_manifest_merges_pins_and_records(self):
        primary = {"source_repositories": {"smc": {"commit_sha": "a"}}, "records": [{"symbol": "MERO", "date": "2026-04-24"}]}
        additional = {"source_repositories": {"history": {"commit_sha": "b"}, "smc": {"commit_sha": "a"}}, "records": [{"symbol": "API", "date": "2016-09-12"}], "non_trading_sessions": [{"symbol": "API", "date": "2016-09-03"}]}
        merged = merge_floor_manifests(primary, [additional])
        self.assertEqual(merged["source_repositories"]["history"]["commit_sha"], "b")
        self.assertEqual(len(merged["records"]), 2)
        self.assertEqual(len(merged["non_trading_sessions"]), 1)

    def test_conflicting_additional_floor_manifest_pin_is_rejected(self):
        primary = {"source_repositories": {"history": {"commit_sha": "a"}}, "records": []}
        additional = {"source_repositories": {"history": {"commit_sha": "b"}}, "records": []}
        with self.assertRaisesRegex(ValueError, "conflicting source repository pin"):
            merge_floor_manifests(primary, [additional])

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

    def test_secondary_archive_can_override_candidate_non_open_conflict(self):
        secondary = {"high": "480", "low": "474", "close": "474", "volume": "140"}
        merged = _merge_secondary_with_open("480", secondary)
        self.assertEqual(merged, {"open": "480", "high": "480", "low": "474", "close": "474", "volume": "140"})

    def test_raw_open_high_and_secondary_fields_can_resolve_conflict(self):
        raw = {"Open": "51", "High": "51", "Close": "50", "Volume": "100"}
        secondary = {"high": "50", "low": "50", "close": "50", "volume": "100"}
        merged = _merge_raw_open_high_with_secondary(raw, secondary)
        self.assertEqual(merged, {"open": "51", "high": "51", "low": "50", "close": "50", "volume": "100"})

    def test_non_open_conflict_is_not_accepted(self):
        candidate = {"candidate_evidence": {"values": {
            "open": "9", "high": "11", "low": "8", "close": "9", "volume": "100",
        }}}
        secondary = {"high": "10", "low": "8", "close": "9", "volume": "100"}
        self.assertEqual(_matches_candidate_to_secondary(candidate, secondary), (False, True))


if __name__ == "__main__":
    unittest.main()
