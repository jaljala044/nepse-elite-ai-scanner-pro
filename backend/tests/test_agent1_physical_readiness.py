"""A11/A14–A18: physical DuckDB readiness contracts; synthetic data only."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import duckdb
from app import main


class PhysicalReadinessTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "readiness.duckdb"
        env = patch.dict(os.environ, {"NEPSE_STAGING_DB": str(self.path),
                                      "NEPSE_API_DATABASE": str(self.path)})
        env.start()
        self.addCleanup(env.stop)
        universe = patch.object(main, "EQUITY_UNIVERSE",
                                {"symbols": ["AAA", "BBB", "CCC"]})
        universe.start()
        self.addCleanup(universe.stop)

    def fixture(self, date_column="trade_date", history=True):
        with duckdb.connect(str(self.path)) as con:
            con.execute("CREATE TABLE staging_release_state "
                        "(id INTEGER, active_bundle VARCHAR, previous_bundle VARCHAR, updated_at TIMESTAMP)")
            con.execute("INSERT INTO staging_release_state VALUES "
                        "(1, 'active', 'previous', CURRENT_TIMESTAMP)")
            con.execute("CREATE TABLE staging_release_generations "
                        "(bundle_id VARCHAR, manifest_json VARCHAR)")
            manifest = {"views": {"ohlcv_test": {"table": "active_prices"}}}
            con.execute("INSERT INTO staging_release_generations VALUES (?, ?)",
                        ["active", json.dumps(manifest)])
            con.execute("CREATE TABLE daily_ohlcv (symbol VARCHAR, trading_date DATE)")
            con.execute("INSERT INTO daily_ohlcv VALUES ('CCC', '2026-12-04')")
            if history:
                con.execute(f"CREATE TABLE active_prices (symbol VARCHAR, {date_column} DATE)")
                con.execute("INSERT INTO active_prices VALUES "
                            "('AAA','2026-12-01'),('AAA','2026-12-02'),"
                            "('BBB','2026-12-02'),('ZZZ','2026-12-03')")

    def test_physical_intersection_trade_date(self):
        self.fixture()
        data = main.research_readiness()
        self.assertEqual(data["symbols_with_price_history"], 2)
        self.assertEqual(data["record_counts"]["history_symbols_total"], 3)
        self.assertEqual(data["universe_reconciliation"]["without_price_history"], 1)
        self.assertEqual(data["latest_loaded_session"], "2026-12-03")
        self.assertEqual(data["active_generation"], "active")
        self.assertEqual(data["previous_generation"], "previous")
        self.assertEqual(data["record_counts"]["admitted_records"], 0)
        self.assertIsNone(data["latest_admitted_session"])

    def test_physical_trading_date_variant(self):
        self.fixture("trading_date")
        self.assertEqual(main.research_readiness()["symbols_with_price_history"], 2)

    def test_missing_candidate_manifest_preserves_measured_active_generation_freshness(self):
        self.fixture()
        with patch.object(main, "EQUITY_UNIVERSE", None):
            data = main.research_readiness()
        self.assertEqual(data["history_status"], "UNAVAILABLE")
        self.assertEqual(data["active_generation"], "active")
        self.assertEqual(data["latest_loaded_session"], "2026-12-03")
        self.assertEqual(data["latest_observed_session"], "2026-12-03")
        self.assertEqual(data["record_counts"]["loaded_price_bars"], 4)
        self.assertEqual(data["record_counts"]["history_symbols_total"], 3)
        self.assertIsNone(data["symbols_with_price_history"])
        self.assertIsNone(data["universe_reconciliation"]["without_price_history"])
        self.assertIsNone(data["latest_eligible_session"])
        self.assertIsNone(data["latest_admitted_session"])
        self.assertEqual(data["record_counts"]["admitted_records"], 0)

    def test_missing_active_history_never_uses_legacy(self):
        self.fixture(history=False)
        data = main.research_readiness()
        self.assertEqual(data["history_status"], "UNAVAILABLE")
        self.assertIsNone(data["symbols_with_price_history"])
        self.assertEqual(data["history_unavailable_reason"], "active_generation_table_missing")

    def test_malformed_physical_schema(self):
        self.fixture("wrong_date")
        data = main.research_readiness()
        self.assertEqual(data["history_status"], "UNAVAILABLE")
        self.assertEqual(data["history_unavailable_reason"], "required_date_column_missing")
        self.assertIsNone(data["symbols_with_price_history"])

    def test_real_connection_failure_sanitized(self):
        self.path.write_bytes(b"not a DuckDB database")
        data = main.research_readiness()
        self.assertEqual(data["record_counts"]["staging_db"], "unreadable")
        self.assertEqual(data["history_status"], "UNAVAILABLE")
        self.assertNotIn(str(self.path), str(data))
        self.assertEqual(data["record_counts"]["admitted_records"], 0)


    def test_readiness_tracks_physical_generation_pointer_rollback(self):
        self.fixture()
        with duckdb.connect(str(self.path)) as con:
            con.execute("CREATE TABLE previous_prices (symbol VARCHAR, trade_date DATE)")
            con.execute("INSERT INTO previous_prices VALUES ('CCC','2026-11-30')")
            manifest = {"views": {"ohlcv_previous": {"table": "previous_prices"}}}
            con.execute("INSERT INTO staging_release_generations VALUES (?, ?)",
                        ["previous", json.dumps(manifest)])
        initial = main.research_readiness()
        self.assertEqual(initial["active_generation"], "active")
        self.assertEqual(initial["symbols_with_price_history"], 2)
        # Model the durable pointer swap, not the storage rollback API.
        with duckdb.connect(str(self.path)) as con:
            con.execute("UPDATE staging_release_state SET active_bundle='previous', "
                        "previous_bundle='active' WHERE id=1")
        after = main.research_readiness()
        self.assertEqual(after["active_generation"], "previous")
        self.assertEqual(after["previous_generation"], "active")
        self.assertEqual(after["symbols_with_price_history"], 1)
        self.assertEqual(after["latest_loaded_session"], "2026-11-30")
        self.assertIsNone(after["latest_admitted_session"])
        self.assertEqual(after["record_counts"]["admitted_records"], 0)

    def test_unbound_certification_cannot_influence_active_readiness(self):
        self.fixture()
        before = main.research_readiness()
        with duckdb.connect(str(self.path)) as con:
            con.execute("CREATE TABLE canonical_record_certification_9999 "
                        "(eligible VARCHAR, trade_date DATE)")
            con.execute("INSERT INTO canonical_record_certification_9999 VALUES "
                        "('ELIGIBLE','2026-12-04'),('BLOCKED','2026-12-05')")
            con.execute("CREATE TABLE held_records (symbol VARCHAR)")
            con.execute("INSERT INTO held_records VALUES ('CCC')")
        after = main.research_readiness()
        for field in ("certification_rows", "eligible_records", "held_records",
                      "admitted_records"):
            self.assertEqual(after["record_counts"][field], before["record_counts"][field])
        self.assertEqual(after["symbols_with_price_history"], 2)
        self.assertFalse(after["production_recommendations_enabled"])
        self.assertFalse(after["ai_recommendations_enabled"])
        self.assertIsNone(after["latest_admitted_session"])


if __name__ == "__main__":
    unittest.main()
