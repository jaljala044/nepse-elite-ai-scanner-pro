import unittest
from datetime import date, timedelta

from app.relative_strength_features import relative_strength_universe
from app.sector_strength_features import sector_strength_features
from app.liquidity_features import liquidity_tradability_features

DIGEST = "d" * 64


def rs_rows(count=127, rate=0.5, benchmark=False):
    start = date(2025, 1, 1)
    rows = []
    for i in range(count):
        row = {
            "session_date": (start + timedelta(days=i)).isoformat(),
            "close": 100 + i * rate,
            "source_validation_status": "verified",
            "source_id": "pit-source",
            "source_payload_sha256": DIGEST,
        }
        if benchmark:
            row.update(record_type="index_ohlcv", index_code="NEPSE", finality_status="final")
        else:
            row.update(price_basis_status="verified_unadjusted_no_actions",
                       corporate_action_status="clear")
        rows.append(row)
    return rows


def sector_fixture():
    dates = [(date(2025, 1, 1) + timedelta(days=i)).isoformat() for i in range(127)]
    members = {"BANK": ["AAA", "BBB"], "HYDRO": ["CCC", "DDD"]}
    membership = {
        symbol: {"sector_code": sector, "status": "verified", "source_id": "security-master",
                 "source_payload_sha256": DIGEST}
        for sector, symbols in members.items() for symbol in symbols
    }
    prices = []
    for symbol, rate in (("AAA", 0.8), ("BBB", 0.6), ("CCC", 0.4), ("DDD", 0.2)):
        for i, day in enumerate(dates):
            prices.append({"symbol": symbol, "session_date": day, "close": 100 + i * rate})
    return dates, members, membership, prices


def liquidity_fixture(symbols=("AAA", "BBB", "CCC")):
    dates = [(date(2026, 1, 1) + timedelta(days=i)).isoformat() for i in range(20)]
    rows = []
    for index, symbol in enumerate(symbols):
        scale = float(len(symbols) - index)
        for day in dates:
            rows.append({"symbol": symbol, "session_date": day, "turnover": 10000 * scale,
                         "trade_count": 100 * scale, "best_bid": 99.0, "best_ask": 101.0,
                         "bid_depth": 500 * scale, "ask_depth": 400 * scale,
                         "source_validation_status": "verified", "source_id": "eod-book",
                         "source_payload_sha256": DIGEST})
    return dates, rows


class RelativeStrengthBoundaryTests(unittest.TestCase):
    def test_boolean_close_excludes_symbol_fail_closed(self):
        benchmark = rs_rows(benchmark=True)
        aaa = rs_rows()
        aaa[0]["close"] = True
        result = relative_strength_universe({"AAA": aaa, "BBB": rs_rows()},
                                            benchmark, expected_symbols=["AAA", "BBB"])
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["excluded_symbols"]["AAA"], "invalid_stock_price_rows")
        self.assertNotIn("AAA", result["results"])
        self.assertEqual(result["eligible_symbols"], 1)
        self.assertIsNone(result["results"]["BBB"]["score"])

    def test_invalid_benchmark_digest_withholds_relative_strength(self):
        benchmark = rs_rows(benchmark=True)
        benchmark[0]["source_payload_sha256"] = "bad"
        result = relative_strength_universe(
            {"AAA": rs_rows(), "BBB": rs_rows()}, benchmark,
            expected_symbols=["AAA", "BBB"])
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["eligible_symbols"], 0)

    def test_duplicate_stock_session_excludes_symbol_fail_closed(self):
        benchmark = rs_rows(benchmark=True)
        aaa = rs_rows()
        aaa.append(dict(aaa[-1]))
        result = relative_strength_universe({"AAA": aaa, "BBB": rs_rows()},
                                            benchmark, expected_symbols=["AAA", "BBB"])
        self.assertEqual(result["status"], "insufficient_evidence")
        self.assertEqual(result["excluded_symbols"]["AAA"], "invalid_stock_price_rows")
        self.assertNotIn("AAA", result["results"])
        self.assertEqual(result["eligible_symbols"], 1)
        self.assertIsNone(result["results"]["BBB"]["score"])

    def test_universe_coverage_threshold_is_exact(self):
        benchmark = rs_rows(benchmark=True)
        securities = {"AAA": rs_rows(), "BBB": rs_rows()}
        accepted = relative_strength_universe(
            securities, benchmark, expected_symbols=["AAA", "BBB", "CCC"],
            minimum_universe_coverage=2/3)
        rejected = relative_strength_universe(
            securities, benchmark, expected_symbols=["AAA", "BBB", "CCC"],
            minimum_universe_coverage=0.67)
        self.assertEqual(accepted["status"], "observed")
        self.assertEqual(rejected["status"], "insufficient_evidence")
        self.assertIsNone(rejected["results"]["AAA"]["score"])


class SectorStrengthBoundaryTests(unittest.TestCase):
    def test_bad_membership_digest_withholds_sector_score(self):
        dates, members, mapping, prices = sector_fixture()
        mapping["AAA"]["source_payload_sha256"] = "bad"
        result = sector_strength_features(prices, sector_membership=mapping,
            expected_sector_members=members, session_dates=dates)
        self.assertEqual(result["sectors"]["BANK"]["mapped_members"], 1)
        self.assertEqual(result["sectors"]["BANK"]["score_status"], "insufficient_evidence")

    def test_duplicate_exchange_session_is_rejected(self):
        dates, members, mapping, prices = sector_fixture()
        dates.append(dates[-1])
        with self.assertRaisesRegex(ValueError, "session_dates must be unique and ascending"):
            sector_strength_features(prices, sector_membership=mapping,
                expected_sector_members=members, session_dates=dates)

    def test_boolean_close_is_rejected(self):
        dates, members, mapping, prices = sector_fixture()
        prices[0]["close"] = True
        with self.assertRaisesRegex(ValueError, "must be numeric"):
            sector_strength_features(prices, sector_membership=mapping,
                expected_sector_members=members, session_dates=dates)


class LiquidityBoundaryTests(unittest.TestCase):
    def test_boolean_turnover_is_rejected(self):
        dates, rows = liquidity_fixture()
        rows[0]["turnover"] = True
        with self.assertRaisesRegex(ValueError, "turnover must be numeric"):
            liquidity_tradability_features(rows, expected_symbols=["AAA", "BBB", "CCC"],
                                            session_dates=dates)

    def test_invalid_digest_does_not_complete_session_coverage(self):
        dates, rows = liquidity_fixture()
        rows[0]["source_payload_sha256"] = "bad"
        result = liquidity_tradability_features(rows, expected_symbols=["AAA", "BBB", "CCC"],
                                                 session_dates=dates)
        self.assertEqual(result["symbols"]["AAA"]["observed_sessions"], 19)
        self.assertEqual(result["symbols"]["AAA"]["status"], "insufficient_evidence")
        self.assertIsNone(result["symbols"]["AAA"]["score"])

    def test_universe_coverage_80_percent_boundary(self):
        dates, rows = liquidity_fixture(("AAA", "BBB", "CCC", "DDD", "EEE"))
        rows = [row for row in rows if row["symbol"] != "EEE"]
        accepted = liquidity_tradability_features(rows,
            expected_symbols=["AAA", "BBB", "CCC", "DDD", "EEE"],
            session_dates=dates, minimum_universe_coverage=0.80)
        rejected = liquidity_tradability_features(rows,
            expected_symbols=["AAA", "BBB", "CCC", "DDD", "EEE"],
            session_dates=dates, minimum_universe_coverage=0.81)
        self.assertEqual(accepted["observed_symbols"], 4)
        self.assertEqual(accepted["status"], "observed")
        self.assertEqual(rejected["status"], "insufficient_evidence")
        self.assertFalse(accepted["execution_approval"])


if __name__ == "__main__":
    unittest.main()
