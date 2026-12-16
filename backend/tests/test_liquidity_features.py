import unittest
from datetime import date, timedelta

from app.liquidity_features import liquidity_tradability_features

DIGEST = "b" * 64


def fixture():
    dates = [(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(20)]
    rows = []
    for symbol, scale in (("AAA", 4.0), ("BBB", 2.0), ("CCC", 1.0)):
        for day in dates:
            rows.append({"record_type": "liquidity_quote", "symbol": symbol, "session_date": day,
                "turnover": 10000 * scale, "trade_count": 100 * scale,
                "best_bid": 99.0, "best_ask": 101.0 + (4 - scale),
                "bid_depth": 500 * scale, "ask_depth": 400 * scale,
                "source_validation_status": "verified", "source_id": "book-eod",
                "source_payload_sha256": DIGEST})
    return dates, rows


class LiquidityFeatureTests(unittest.TestCase):
    def test_complete_verified_universe_scores(self):
        dates, rows = fixture()
        result = liquidity_tradability_features(rows, expected_symbols=["AAA", "BBB", "CCC"],
                                                session_dates=dates)
        self.assertEqual(result["status"], "observed")
        self.assertEqual(result["symbols"]["AAA"]["score_status"], "observed")
        self.assertGreater(result["symbols"]["AAA"]["score"], result["symbols"]["CCC"]["score"])
        self.assertFalse(result["execution_approval"])

    def test_unverified_rows_are_not_counted(self):
        dates, rows = fixture()
        for row in rows:
            if row["symbol"] == "AAA":
                row["source_validation_status"] = "provisional"
        result = liquidity_tradability_features(rows, expected_symbols=["AAA", "BBB", "CCC"],
                                                session_dates=dates)
        self.assertEqual(result["symbols"]["AAA"]["status"], "insufficient_evidence")
        self.assertEqual(result["observed_symbols"], 2)
        self.assertEqual(result["status"], "insufficient_evidence")

    def test_missing_session_blocks_symbol_score(self):
        dates, rows = fixture()
        rows = [row for row in rows if not (row["symbol"] == "AAA" and row["session_date"] == dates[5])]
        result = liquidity_tradability_features(rows, expected_symbols=["AAA", "BBB", "CCC"],
                                                session_dates=dates)
        self.assertIsNone(result["symbols"]["AAA"]["score"])
        self.assertEqual(result["symbols"]["AAA"]["observed_sessions"], 19)

    def test_duplicate_symbol_session_withholds_symbol_without_crashing(self):
        dates, rows = fixture()
        rows.append(dict(rows[0]))
        result = liquidity_tradability_features(rows, expected_symbols=["AAA", "BBB", "CCC"],
                                                session_dates=dates)
        self.assertEqual(result["symbols"]["AAA"]["status"], "insufficient_evidence")
        self.assertEqual(result["symbols"]["AAA"]["reason"], "invalid_quote_rows")
        self.assertIn("duplicate_symbol_session", result["rejection_counts"])

    def test_crossed_book_withholds_symbol_without_crashing(self):
        dates, rows = fixture()
        rows[0]["best_bid"], rows[0]["best_ask"] = 102, 101
        result = liquidity_tradability_features(rows, expected_symbols=["AAA", "BBB", "CCC"],
                                                session_dates=dates)
        self.assertEqual(result["symbols"]["AAA"]["status"], "insufficient_evidence")
        self.assertIn("crossed_order_book", result["rejection_counts"])

    def test_malformed_numeric_quote_withholds_symbol_without_crashing(self):
        dates, rows = fixture()
        rows[0]["turnover"] = "not-a-number"
        result = liquidity_tradability_features(rows, expected_symbols=["AAA", "BBB", "CCC"],
                                                session_dates=dates)
        self.assertEqual(result["symbols"]["AAA"]["status"], "insufficient_evidence")
        self.assertIn("invalid_quote_numeric_field", result["rejection_counts"])

    def test_malformed_session_date_withholds_symbol_without_crashing(self):
        dates, rows = fixture()
        rows[0]["session_date"] = "2026-02-30"
        result = liquidity_tradability_features(rows, expected_symbols=["AAA", "BBB", "CCC"],
                                                session_dates=dates)
        self.assertEqual(result["symbols"]["AAA"]["status"], "insufficient_evidence")
        self.assertIn("invalid_session_date", result["rejection_counts"])

    def test_malformed_observation_timestamp_withholds_symbol_without_crashing(self):
        dates, rows = fixture()
        for row in rows:
            row["available_at"] = row["session_date"] + "T16:00:00Z"
            row["observed_at"] = row["session_date"] + "T15:00:00Z"
        rows[0]["observed_at"] = "not-a-timestamp"
        result = liquidity_tradability_features(rows, expected_symbols=["AAA", "BBB", "CCC"],
                                                session_dates=dates, decision_time="2026-01-20T17:00:00Z")
        self.assertEqual(result["symbols"]["AAA"]["status"], "insufficient_evidence")
        self.assertIn("invalid_quote_timestamp", result["rejection_counts"])

    def test_short_calendar_fails_closed(self):
        result = liquidity_tradability_features([], expected_symbols=["AAA", "BBB"],
                                                session_dates=["2026-01-01"])
        self.assertEqual(result["reason"], "canonical_calendar_below_20_sessions")


    def test_point_in_time_requires_offset_aware_quote_timestamps(self):
        dates, rows = fixture()
        for row in rows:
            row["available_at"] = row["session_date"] + "T16:00:00Z"
            row["observed_at"] = row["session_date"] + "T15:00:00Z"
        cutoff = "2026-01-20T17:00:00Z"
        result = liquidity_tradability_features(rows, expected_symbols=["AAA", "BBB", "CCC"],
                                                session_dates=dates, decision_time=cutoff)
        self.assertEqual(result["status"], "observed")
        self.assertEqual(result["point_in_time_cutoff"], cutoff)

    def test_missing_or_naive_quote_timestamps_withhold_symbol(self):
        for bad in (None, "", "2026-01-01T15:00:00"):
            dates, rows = fixture()
            for row in rows:
                row["available_at"] = row["session_date"] + "T16:00:00Z"
                row["observed_at"] = row["session_date"] + "T15:00:00Z"
                if row["symbol"] == "AAA":
                    row["available_at"] = bad
            result = liquidity_tradability_features(rows, expected_symbols=["AAA", "BBB", "CCC"],
                                                    session_dates=dates, decision_time="2026-01-20T17:00:00Z")
            self.assertEqual(result["symbols"]["AAA"]["status"], "insufficient_evidence")

    def test_future_publication_or_observation_withheld(self):
        for field in ("available_at", "observed_at"):
            dates, rows = fixture()
            for row in rows:
                row["available_at"] = row["session_date"] + "T16:00:00Z"
                row["observed_at"] = row["session_date"] + "T15:00:00Z"
                if row["symbol"] == "AAA" and row["session_date"] == dates[-1]:
                    row[field] = "2026-01-20T17:00:01Z"
            result = liquidity_tradability_features(rows, expected_symbols=["AAA", "BBB", "CCC"],
                                                    session_dates=dates, decision_time="2026-01-20T17:00:00Z")
            self.assertEqual(result["symbols"]["AAA"]["status"], "insufficient_evidence")

    def test_observation_must_match_session_date(self):
        dates, rows = fixture()
        for row in rows:
            row["available_at"] = row["session_date"] + "T16:00:00Z"
            row["observed_at"] = row["session_date"] + "T15:00:00Z"
            if row["symbol"] == "AAA" and row["session_date"] == dates[0]:
                row["observed_at"] = "2026-01-02T15:00:00Z"
        result = liquidity_tradability_features(rows, expected_symbols=["AAA", "BBB", "CCC"],
                                                session_dates=dates, decision_time="2026-01-20T17:00:00Z")
        self.assertEqual(result["symbols"]["AAA"]["status"], "insufficient_evidence")

    def test_naive_decision_cutoff_rejected(self):
        dates, rows = fixture()
        with self.assertRaisesRegex(ValueError, "offset-aware"):
            liquidity_tradability_features(rows, expected_symbols=["AAA", "BBB", "CCC"],
                                            session_dates=dates, decision_time="2026-01-20T17:00:00")


    def test_publication_cannot_precede_quote_observation(self):
        dates, rows = fixture()
        for row in rows:
            row["available_at"] = row["session_date"] + "T14:00:00Z"
            row["observed_at"] = row["session_date"] + "T15:00:00Z"
        result = liquidity_tradability_features(rows, expected_symbols=["AAA", "BBB", "CCC"],
                                                session_dates=dates, decision_time="2026-01-20T17:00:00Z")
        self.assertEqual(result["symbols"]["AAA"]["status"], "insufficient_evidence")

    def test_incomplete_quote_coverage_has_explicit_reason(self):
        dates, rows = fixture()
        result = liquidity_tradability_features([], expected_symbols=["AAA", "BBB", "CCC"],
                                                session_dates=dates, decision_time="2026-01-20T17:00:00Z")
        self.assertEqual(result["reason"], "verified_quote_depth_evidence_incomplete")


    def test_non_quote_record_type_cannot_supply_liquidity_score(self):
        dates, rows = fixture()
        for row in rows:
            row["available_at"] = row["session_date"] + "T16:00:00Z"
            row["observed_at"] = row["session_date"] + "T15:00:00Z"
            row["record_type"] = "ohlcv"
        result = liquidity_tradability_features(rows, expected_symbols=["AAA", "BBB", "CCC"],
                                                session_dates=dates, decision_time="2026-01-20T17:00:00Z")
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["observed_symbols"], 0)


if __name__ == "__main__":
    unittest.main()
