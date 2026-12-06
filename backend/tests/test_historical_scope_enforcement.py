"""Historical-scope enforcement tests (2011-2014 exclusion).

Proves excluded-period market observations cannot reach analytical
consumers while pre-2011 archive rows and 2015+ primary history are
unaffected, and that the 2015-01-01 boundary is exact.
"""
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from app.historical_scope import (
    EXCLUDED_SCOPE_END, EXCLUDED_SCOPE_START,
    is_excluded_market_date, market_scope_status)
from app import database, feature_pipeline, portfolio_evidence


def _ohlcv_row(day, symbol="AAA", **overrides):
    row = {
        "record_type": "ohlcv", "symbol": symbol, "session_date": day,
        "open": "10", "high": "11", "low": "9", "close": "10.5",
        "volume": "100", "source_id": "src-1",
        "source_payload_sha256": "a" * 64,
        "source_validation_status": "verified",
        "price_basis_status": "verified_unadjusted_no_actions",
        "corporate_action_status": "clear",
        "available_at": "2026-01-01T00:00:00Z",
        "status": "verified", "finality_status": "final",
    }
    row.update(overrides)
    return row


class ScopePredicateTests(unittest.TestCase):
    def test_window_boundaries(self):
        self.assertEqual(EXCLUDED_SCOPE_START, date(2011, 1, 1))
        self.assertEqual(EXCLUDED_SCOPE_END, date(2014, 12, 31))
        self.assertTrue(is_excluded_market_date("2011-01-01"))
        self.assertTrue(is_excluded_market_date("2014-12-31"))
        self.assertTrue(is_excluded_market_date(date(2012, 6, 15)))
        self.assertFalse(is_excluded_market_date("2010-12-31"))
        self.assertFalse(is_excluded_market_date("2015-01-01"))
        self.assertFalse(is_excluded_market_date("2026-01-01"))
        self.assertFalse(is_excluded_market_date("not-a-date"))
        self.assertFalse(is_excluded_market_date(None))

    def test_scope_status_classification(self):
        self.assertEqual(market_scope_status("2010-06-01"),
                         "pre_2011_archive")
        self.assertEqual(market_scope_status("2013-06-01"),
                         "excluded_2011_2014")
        self.assertEqual(market_scope_status("2015-01-01"),
                         "analytical_2015_plus")
        self.assertEqual(market_scope_status("bogus"), "unparseable")


class FeaturePipelineScopeTests(unittest.TestCase):
    """Excluded rows never enter score inputs or descriptive series."""

    def _calendar(self, days):
        return {
            "status": "verified", "policy_version": "session-calendar-v1",
            "expected_session_count": len(days),
            "session_dates_sha256": "b" * 64,
            "first_session_date": days[0], "last_session_date": days[-1],
            "available_at": days[-1] + "T16:00:00Z",
            "sessions": [{"session_date": d, "status": "verified_open",
                          "verified_at_utc": d + "T16:00:00Z"}
                         for d in days],
        }

    def test_excluded_rows_rejected_and_counted(self):
        days = ["2013-01-02", "2015-01-02"]
        rows = [_ohlcv_row(d) for d in days]
        result = feature_pipeline.build_feature_snapshot(
            rows, "2026-01-01T00:00:00Z",
            session_dates=days,
            session_calendar_evidence=[self._calendar(days)])
        contract = result["input_contracts"]["ohlcv"]
        self.assertEqual(contract["scope_excluded_rows"], 1)
        reasons = [e["reason"] for e in contract["exclusions"]]
        self.assertIn("excluded_historical_period_2011_2014", reasons)
        # Descriptive series must not contain the excluded observation.
        feats = result.get("security_features") or {}
        self.assertNotIn("2013-01-02",
                         json.dumps(feats, default=str))

    def test_boundary_2015_01_01_not_excluded(self):
        days = ["2015-01-01"]
        rows = [_ohlcv_row("2015-01-01")]
        result = feature_pipeline.build_feature_snapshot(
            rows, "2026-01-01T00:00:00Z",
            session_dates=days,
            session_calendar_evidence=[self._calendar(days)])
        contract = result["input_contracts"]["ohlcv"]
        self.assertEqual(contract["scope_excluded_rows"], 0)
        self.assertNotIn("excluded_historical_period_2011_2014",
                         [e["reason"] for e in contract["exclusions"]])

    def test_broker_rows_in_window_excluded(self):
        days = ["2012-05-10"]
        row = {"record_type": "broker", "symbol": "AAA",
               "trade_date": "2012-05-10", "side": "buy",
               "quantity": "10", "source_id": "src-1",
               "source_payload_sha256": "a" * 64,
               "session_calendar_status": "confirmed_open",
               "floorsheet_coverage_status": "verified_complete",
               "source_validation_status": "verified",
               "available_at": "2012-05-10T18:00:00Z"}
        result = feature_pipeline.build_feature_snapshot(
            [row], "2026-01-01T00:00:00Z",
            session_dates=days,
            session_calendar_evidence=[self._calendar(days)])
        contract = result["input_contracts"]["broker_floorsheet"]
        self.assertEqual(contract["scope_excluded_rows"], 1)
        self.assertIn("excluded_historical_period_2011_2014",
                      [e["reason"] for e in contract["exclusions"]])


class PriceMarkScopeTests(unittest.TestCase):
    def _record(self, day):
        return _ohlcv_row(day)

    def test_excluded_session_rejects_price_mark(self):
        for day in ("2011-06-01", "2014-12-31"):
            with self.subTest(day=day):
                resolved = portfolio_evidence.resolve_price_mark(
                    "ev-1", "AAA", as_of="2026-01-01",
                    record_provider=lambda eid: self._record(day))
                self.assertEqual(resolved["status"], "unavailable")
                self.assertEqual(
                    resolved["reason"],
                    "excluded_historical_period_2011_2014")

    def test_2015_boundary_and_pre2011_archive(self):
        # 2015+ resolves normally through the standard checks (stale_record
        # may still fire for old marks — scope must not add a new reason).
        resolved = portfolio_evidence.resolve_price_mark(
            "ev-1", "AAA", as_of="2015-06-01",
            record_provider=lambda eid: self._record("2015-01-02"),
            max_age_days=400)
        self.assertNotEqual(
            resolved.get("reason"), "excluded_historical_period_2011_2014")
        # Pre-2011 archive dates are preserved, not scope-excluded.
        resolved = portfolio_evidence.resolve_price_mark(
            "ev-1", "AAA", as_of="2010-06-01",
            record_provider=lambda eid: self._record("2010-01-04"),
            max_age_days=400)
        self.assertNotEqual(
            resolved.get("reason"), "excluded_historical_period_2011_2014")


class DatabaseScopeTests(unittest.TestCase):
    def test_persist_import_rejects_excluded_dates(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "t.duckdb"
            parsed = {"AAA": [{"date": "2012-05-10", "open": 1.0,
                               "high": 2.0, "low": 0.5, "close": 1.5,
                               "volume": 10}]}
            with mock.patch.dict("os.environ",
                                 {"NEPSE_API_DATABASE": str(db)}):
                with self.assertRaises(ValueError) as ctx:
                    database.persist_import("test", parsed)
                self.assertIn("2011-2014", str(ctx.exception))

    def test_persist_import_accepts_boundary_and_archive(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "t.duckdb"
            parsed = {"AAA": [
                {"date": "2010-12-31", "open": 1.0, "high": 2.0,
                 "low": 0.5, "close": 1.5, "volume": 10},
                {"date": "2015-01-01", "open": 1.0, "high": 2.0,
                 "low": 0.5, "close": 1.5, "volume": 10}]}
            with mock.patch.dict("os.environ",
                                 {"NEPSE_API_DATABASE": str(db)}):
                result = database.persist_import("test", parsed)
            self.assertEqual(result["rows_accepted"], 2)

    def test_load_state_filters_existing_excluded_rows(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "t.duckdb"
            # Insert directly, bypassing persist_import's ingest gate —
            # simulates rows present before the scope policy existed.
            con = database.connect.__wrapped__() if hasattr(
                database.connect, "__wrapped__") else None
            import duckdb
            con = duckdb.connect(str(db))
            con.execute("""
                CREATE TABLE IF NOT EXISTS daily_ohlcv (
                    symbol VARCHAR NOT NULL, trading_date DATE NOT NULL,
                    open DOUBLE NOT NULL, high DOUBLE NOT NULL,
                    low DOUBLE NOT NULL, close DOUBLE NOT NULL,
                    volume BIGINT NOT NULL, first_batch_id VARCHAR NOT NULL,
                    PRIMARY KEY (symbol, trading_date))""")
            con.execute("""
                CREATE TABLE IF NOT EXISTS ingestion_batches (
                    batch_id VARCHAR PRIMARY KEY, source_label VARCHAR NOT NULL,
                    captured_at TIMESTAMPTZ NOT NULL, rows_accepted BIGINT NOT NULL,
                    symbols VARCHAR NOT NULL, latest_session DATE)""")
            for d in ("2010-12-30", "2012-05-10", "2015-01-02"):
                con.execute(
                    "INSERT INTO daily_ohlcv VALUES ('AAA', ?, 1,2,0.5,1.5,10,'b')",
                    [d])
            con.close()
            with mock.patch.dict("os.environ",
                                 {"NEPSE_API_DATABASE": str(db)}):
                data, _ = database.load_state()
            days = [str(r["date"]) for r in data["AAA"]]
            self.assertIn("2010-12-30", days)
            self.assertIn("2015-01-02", days)
            self.assertNotIn("2012-05-10", days)


if __name__ == "__main__":
    unittest.main()
