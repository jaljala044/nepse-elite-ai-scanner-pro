"""Physical active-generation readiness contracts.

Fixtures deliberately separate generation-bound tables from unrelated legacy
tables. No production data or admission state is changed.
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import duckdb

from app import main
from app.release_status import build_release_status


def make_db(path, *, gap_view=True, gap_table=True, malformed=False):
    con = duckdb.connect(str(path))
    con.execute("CREATE TABLE staging_release_state (id INTEGER, active_bundle VARCHAR, previous_bundle VARCHAR, updated_at VARCHAR)")
    con.execute("INSERT INTO staging_release_state VALUES (1, 'active-g', 'previous-g', '2026-12-03T00:00:00Z')")
    con.execute("CREATE TABLE staging_release_generations (bundle_id VARCHAR, manifest_json VARCHAR)")
    views = {
        "ohlcv_main": {"table": "active_ohlcv", "columns": {"symbol": "VARCHAR", "trade_date": "DATE"}, "digest": {"count": 2}}
    }
    if gap_view:
        views["turnover_gap_fill"] = {
            "table": "active_gap_fill" if gap_table else "missing_gap_fill",
            "columns": {"symbol": "VARCHAR", "trade_date": "DATE", "turnover": "DECIMAL"},
            "digest": {"count": 1426},
        }
    manifest = "{" if malformed else json.dumps({"views": views})
    con.execute("INSERT INTO staging_release_generations VALUES ('active-g', ?)", [manifest])
    con.execute("CREATE TABLE active_ohlcv (symbol VARCHAR, trade_date DATE)")
    con.execute("INSERT INTO active_ohlcv VALUES ('NABIL','2026-12-03'),('NICA','2026-12-03')")
    if gap_table:
        con.execute("CREATE TABLE active_gap_fill (symbol VARCHAR, trade_date DATE, turnover DECIMAL)")
        con.execute("INSERT INTO active_gap_fill SELECT 'NABIL', DATE '2026-11-01' + i::INTEGER, 100 FROM range(1426) t(i)")
    # Decoy legacy relation must never be used for an active generation.
    con.execute("CREATE TABLE research_turnover_gap_fill_g04 (symbol VARCHAR)")
    con.execute("INSERT INTO research_turnover_gap_fill_g04 SELECT 'LEGACY' FROM range(999)")
    con.close()


class ActiveGenerationRuntimeContracts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "staging.duckdb"

    def test_active_manifest_gap_fill_reports_exact_physical_rows(self):
        make_db(self.db)
        with patch.dict(os.environ, {"NEPSE_STAGING_DB": str(self.db), "NEPSE_API_DATABASE": ""}):
            result = main._staging_db_counts(["NABIL", "NICA"])
        self.assertEqual(result["gap_fill_rows"], 1426)
        self.assertEqual(result["symbols_with_price_history"], 2)
        self.assertEqual(result["latest_session"], "2026-12-03")

    def test_missing_active_gap_table_does_not_fall_back_to_legacy(self):
        make_db(self.db, gap_table=False)
        with patch.dict(os.environ, {"NEPSE_STAGING_DB": str(self.db), "NEPSE_API_DATABASE": ""}):
            result = main._staging_db_counts(["NABIL", "NICA"])
        self.assertIsNone(result["gap_fill_rows"])
        self.assertEqual(result["gap_fill_unavailable_reason"],
                         "manifest_gap_fill_table_missing_or_invalid")

    def test_absent_gap_view_does_not_fall_back_to_legacy(self):
        make_db(self.db, gap_view=False)
        with patch.dict(os.environ, {"NEPSE_STAGING_DB": str(self.db), "NEPSE_API_DATABASE": ""}):
            result = main._staging_db_counts(["NABIL", "NICA"])
        self.assertIsNone(result["gap_fill_rows"])
        self.assertEqual(result["gap_fill_unavailable_reason"],
                         "turnover_gap_fill_view_absent_from_active_manifest")

    def test_malformed_manifest_does_not_fall_back_to_legacy(self):
        make_db(self.db, malformed=True)
        with patch.dict(os.environ, {"NEPSE_STAGING_DB": str(self.db), "NEPSE_API_DATABASE": ""}):
            result = main._staging_db_counts(["NABIL", "NICA"])
        self.assertIsNone(result["gap_fill_rows"])

    def test_universe_symbols_include_active_generation_not_only_upload_cache(self):
        make_db(self.db)
        with patch.dict(os.environ, {"NEPSE_STAGING_DB": str(self.db), "NEPSE_API_DATABASE": ""}):
            with patch.object(main, "EQUITY_UNIVERSE", {"symbols": ["NABIL", "NICA", "EBL"]}):
                with patch.object(main, "DATA", {"EBL": [{"date": "2026-12-03"}]}):
                    result = main.symbols()
        self.assertEqual(result["symbols"], ["NABIL", "NICA"])
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["loaded_symbol_source"],
                         "active_generation_physical_ohlcv")
        self.assertEqual(result["admitted_records"], 0)

    def test_release_status_keeps_loaded_and_certification_sessions_distinct(self):
        make_db(self.db)
        with patch.dict(os.environ, {
            "NEPSE_STAGING_DB": str(self.db),
            "NEPSE_RELEASE_STATUS_DB": "",
            "NEPSE_RELEASE_EVIDENCE_DIR": str(Path(self.tmp.name) / "absent"),
        }):
            result = build_release_status()
        self.assertEqual(result["latest_loaded_session"], "2026-12-03")
        self.assertEqual(result["turnover_coverage"]["gap_fill_rows"], 1426)
        self.assertEqual(result["turnover_coverage"]["sidecar_rows"], None)
        self.assertEqual(result["latest_certified_session"], "UNKNOWN")
        self.assertEqual(result["app_latest_ingest_session"], "UNKNOWN")
        self.assertEqual(result["admitted_records"], 0)
        self.assertTrue(result["research_only"])
        self.assertFalse(result["production_recommendations_enabled"])

    def test_universe_symbols_endpoint_marks_generation_rows_loaded(self):
        from fastapi.testclient import TestClient
        make_db(self.db)
        with patch.dict(os.environ, {"NEPSE_STAGING_DB": str(self.db), "NEPSE_API_DATABASE": ""}):
            with patch.object(main, "EQUITY_UNIVERSE", {"symbols": ["NABIL", "NICA", "EBL"]}):
                with patch.object(main, "DATA", {
                    "EBL": [{"date": "2026-12-03"}],
                    "UPLOAD_ONLY": [{"date": "2026-12-03"}],
                }):
                    with TestClient(main.app) as client:
                        response = client.get("/v1/universe/symbols")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["loaded_count"], 2)
        by_symbol = {row["symbol"]: row for row in payload["symbols"]}
        self.assertEqual(by_symbol["NABIL"]["price_history"], "loaded")
        self.assertEqual(by_symbol["NICA"]["price_history"], "loaded")
        self.assertEqual(by_symbol["EBL"]["price_history"], "candidate_only")
        self.assertEqual(payload["loaded_symbol_source"],
                         "active_generation_physical_ohlcv")
        self.assertNotIn("UPLOAD_ONLY", by_symbol)
        self.assertFalse(payload["production_eligible"])

    def test_configured_invalid_generation_does_not_fall_back_to_upload_cache(self):
        missing_db = Path(self.tmp.name) / "missing-staging.duckdb"
        with patch.dict(os.environ, {
            "NEPSE_STAGING_DB": str(missing_db),
            "NEPSE_API_DATABASE": "",
        }):
            with patch.object(main, "EQUITY_UNIVERSE", {
                "symbols": ["NABIL", "UPLOAD_ONLY"]
            }):
                with patch.object(main, "DATA", {
                    "NABIL": [{"date": "2026-12-03"}],
                    "UPLOAD_ONLY": [{"date": "2026-12-03"}],
                }):
                    symbols = main.symbols()
                    from fastapi.testclient import TestClient
                    with TestClient(main.app) as client:
                        response = client.get("/v1/universe/symbols")
        self.assertEqual(symbols["symbols"], [])
        self.assertEqual(symbols["universe_status"], "unavailable")
        payload = response.json()
        self.assertEqual(payload["loaded_count"], 0)
        self.assertEqual(payload["loaded_symbol_source"], "unavailable")
        self.assertNotIn("UPLOAD_ONLY", {
            row["symbol"] for row in payload["symbols"]
        })


    def test_release_status_does_not_use_legacy_gap_fill_decoy(self):
        make_db(self.db, gap_view=False)
        with patch.dict(os.environ, {
            "NEPSE_STAGING_DB": str(self.db),
            "NEPSE_RELEASE_STATUS_DB": "",
            "NEPSE_RELEASE_EVIDENCE_DIR": str(Path(self.tmp.name) / "absent"),
        }):
            result = build_release_status()
        self.assertIsNone(result["turnover_coverage"]["gap_fill_rows"])
        self.assertEqual(
            result["turnover_coverage"]["gap_fill_status"],
            "absent_from_active_generation_manifest")


if __name__ == "__main__":
    unittest.main()
