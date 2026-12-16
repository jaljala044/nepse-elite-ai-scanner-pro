"""Agent 1 A09/A17/A22/A28 physical readiness regressions.

Uses temporary DuckDB files only. Never opens or mutates an owner database.
"""
from __future__ import annotations

import hashlib
import os
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _generation_db(path: Path) -> None:
    import duckdb

    con = duckdb.connect(str(path))
    try:
        con.execute("""
            CREATE TABLE generation_state (
                generation_id VARCHAR PRIMARY KEY,
                release_id VARCHAR NOT NULL,
                status VARCHAR NOT NULL,
                symbol_count BIGINT,
                record_count BIGINT,
                created_at TIMESTAMPTZ NOT NULL,
                activated_at TIMESTAMPTZ,
                rolled_back_at TIMESTAMPTZ
            )
        """)
        con.execute("""
            CREATE TABLE gen_historical_ohlcv (
                security_id VARCHAR NOT NULL,
                trading_date DATE NOT NULL,
                eligibility_status VARCHAR NOT NULL,
                restriction_flags VARCHAR,
                generation_id VARCHAR NOT NULL
            )
        """)
        con.execute("""
            INSERT INTO generation_state VALUES
            ('generation-old', 'release-old', 'activated', 1, 1,
             TIMESTAMPTZ '2026-01-01 09:00:00+00',
             TIMESTAMPTZ '2026-01-01 09:01:00+00', NULL),
            ('generation-new', 'release-new', 'activated', 3, 3,
             TIMESTAMPTZ '2026-02-01 09:00:00+00',
             TIMESTAMPTZ '2026-02-01 09:01:00+00', NULL)
        """)
        con.execute("""
            INSERT INTO gen_historical_ohlcv VALUES
            ('NEPSE:AAA:8101', DATE '2026-01-02', 'ELIGIBLE', '[]', 'generation-old'),
            ('NEPSE:BBB:8102', DATE '2026-02-03', 'ELIGIBLE', '[]', 'generation-new'),
            ('NEPSE:CCC:8103', DATE '2026-03-04', 'BLOCKED', '[]', 'generation-new'),
            ('NEPSE:AAA:8101', DATE '2026-03-05', 'ELIGIBLE', '[\"PENDING_REVIEW\"]', 'generation-new')
        """)
    finally:
        con.close()


class Agent1PhysicalReadinessTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "readiness.duckdb"
        self.app_db = Path(self.tmp.name) / "application.duckdb"
        self._database_env = patch.dict(os.environ, {
            "NEPSE_STAGING_DB": str(self.db),
            "NEPSE_API_DATABASE": str(self.app_db),
        })
        self._database_env.start()
        self.addCleanup(self._database_env.stop)
        _generation_db(self.db)

    def _counts(self, candidates=("AAA", "BBB", "CCC")):
        from app.main import _staging_db_counts
        with patch.dict(os.environ, {"NEPSE_STAGING_DB": str(self.db)}):
            return _staging_db_counts(list(candidates))

    def test_a09_loaded_and_eligible_session_dates_are_separate(self):
        result = self._counts()
        self.assertEqual(result["latest_session"], "2026-03-05")
        self.assertEqual(result["latest_observed_session"], "2026-03-05")
        self.assertEqual(result["latest_eligible_session"], "2026-02-03")

    def test_a09_legacy_upload_date_is_observed_not_eligible(self):
        import duckdb
        from app import main
        legacy_db = Path(self.tmp.name) / "legacy.duckdb"
        con = duckdb.connect(str(legacy_db))
        try:
            con.execute("CREATE TABLE daily_ohlcv (symbol VARCHAR, trading_date DATE)")
            con.execute("""
                INSERT INTO daily_ohlcv VALUES
                ('AAA', DATE '2026-12-01'),
                ('AAA', DATE '2026-12-02')
            """)
        finally:
            con.close()
        with patch.dict(os.environ, {"NEPSE_STAGING_DB": str(legacy_db)}):
            counts = main._staging_db_counts(["AAA"])
            with patch.object(main, "EQUITY_UNIVERSE", {"symbols": ["AAA"]}):
                readiness = main.research_readiness()
        self.assertEqual(counts["latest_session"], "2026-12-02")
        self.assertEqual(counts["latest_observed_session"], "2026-12-02")
        self.assertIsNone(counts["latest_eligible_session"])
        self.assertEqual(readiness["latest_loaded_session"], "2026-12-02")
        self.assertEqual(readiness["latest_observed_session"], "2026-12-02")
        self.assertIsNone(readiness["latest_eligible_session"])
        self.assertEqual(readiness["record_counts"]["admitted_records"], 0)

    def test_a09_physical_ledger_coverage_is_not_latest_eligible_session(self):
        from app import release_status
        from test_release_status_generation_counts import _make_staging_db

        ledger_db = Path(self.tmp.name) / "ledger.duckdb"
        _make_staging_db(ledger_db)
        result = release_status._db_status(str(ledger_db))
        self.assertEqual(result["latest_ledger_session"], "2026-01-06")
        self.assertEqual(result["latest_certified_session"], "2026-01-06")
        self.assertEqual(result["latest_eligible_session"], "2026-01-05")
        self.assertEqual(result["admitted_records"], 0)

    def test_a17_latest_activation_is_selected_when_multiple_generations_remain_active(self):
        result = self._counts()
        self.assertEqual(result["active_generation"], "generation-new")
        self.assertEqual(result["symbols_with_price_history"], 1)
        self.assertEqual(result["candidate_symbols_with_price_history"], 3)
        self.assertEqual(result["eligible_candidate_symbols_with_price_history"], 1)

    def test_a17_rollback_of_latest_generation_restores_previous_readiness_source(self):
        import duckdb
        con = duckdb.connect(str(self.db))
        try:
            con.execute("""
                UPDATE generation_state
                SET status='rolled_back',
                    rolled_back_at=TIMESTAMPTZ '2026-02-02 09:00:00+00'
                WHERE generation_id='generation-new'
            """)
        finally:
            con.close()
        result = self._counts()
        self.assertEqual(result["active_generation"], "generation-old")
        self.assertEqual(result["latest_session"], "2026-01-02")
        self.assertEqual(result["latest_eligible_session"], "2026-01-02")
        self.assertEqual(result["symbols_with_price_history"], 1)

    def test_a17_rollback_does_not_fall_back_to_unactivated_legacy_rows(self):
        import duckdb
        con = duckdb.connect(str(self.db))
        try:
            con.execute("UPDATE generation_state SET status='rolled_back'")
            con.execute("""
                CREATE TABLE daily_ohlcv (
                    symbol VARCHAR, trading_date DATE
                )
            """)
            con.execute("INSERT INTO daily_ohlcv VALUES ('AAA', DATE '2026-12-01')")
        finally:
            con.close()
        result = self._counts()
        self.assertIsNone(result["active_generation"])
        self.assertIsNone(result["symbols_with_price_history"])
        self.assertIsNone(result["latest_session"])

    def test_a28_rows_without_explicit_eligibility_evidence_are_not_eligible(self):
        import duckdb
        from app.main import _staging_db_counts
        db = Path(self.tmp.name) / "unproven.duckdb"
        con = duckdb.connect(str(db))
        try:
            con.execute("""
                CREATE TABLE generation_state (
                    generation_id VARCHAR, release_id VARCHAR, status VARCHAR,
                    symbol_count BIGINT, record_count BIGINT,
                    created_at TIMESTAMPTZ, activated_at TIMESTAMPTZ,
                    rolled_back_at TIMESTAMPTZ
                )
            """)
            con.execute("""
                INSERT INTO generation_state VALUES
                ('g1', 'r1', 'activated', 1, 1,
                 TIMESTAMPTZ '2026-01-01 09:00:00+00',
                 TIMESTAMPTZ '2026-01-01 09:01:00+00', NULL)
            """)
            con.execute("""
                CREATE TABLE gen_historical_ohlcv (
                    security_id VARCHAR, symbol VARCHAR, trading_date DATE,
                    restriction_flags VARCHAR, generation_id VARCHAR
                )
            """)
            con.execute("""
                INSERT INTO gen_historical_ohlcv VALUES
                ('NEPSE:AAA:8101', 'AAA', DATE '2026-01-02', '[]', 'g1')
            """)
        finally:
            con.close()
        with patch.dict(os.environ, {"NEPSE_STAGING_DB": str(db)}):
            result = _staging_db_counts(["AAA"])
        self.assertEqual(result["candidate_symbols_with_price_history"], 1)
        self.assertEqual(result["eligible_candidate_symbols_with_price_history"], 0)
        self.assertIsNone(result["latest_eligible_session"])

    def test_a28_restricted_symbols_remain_loaded_but_not_eligible_candidate_history(self):
        result = self._counts()
        self.assertEqual(result["symbols_with_price_history"], 1)
        self.assertEqual(result["symbols_with_price_history_all"], 3)
        self.assertEqual(result["candidate_symbols_with_price_history"], 3)
        self.assertEqual(result["eligible_candidate_symbols_with_price_history"], 1)
        self.assertEqual(result["restricted_or_quarantined"], 2)

    def test_a28_restricted_rows_cannot_advance_latest_eligible_session(self):
        result = self._counts()
        self.assertEqual(result["latest_session"], "2026-03-05")
        self.assertEqual(result["latest_eligible_session"], "2026-02-03")

    def test_a28_readiness_endpoint_preserves_zero_admissions_and_eligible_membership(self):
        from app import main
        candidates = {"symbols": ["AAA", "BBB", "CCC"]}
        with patch.object(main, "EQUITY_UNIVERSE", candidates), \
             patch.dict(os.environ, {"NEPSE_STAGING_DB": str(self.db)}):
            result = main.research_readiness()
        self.assertEqual(result["history_status"], "OK")
        self.assertEqual(result["symbols_with_price_history"], 3)
        self.assertEqual(result["universe_reconciliation"]["eligible_candidate_symbols_with_price_history"], 1)
        self.assertEqual(result["universe_reconciliation"]["non_candidate_price_symbols"], 0)
        self.assertEqual(result["universe_reconciliation"]["without_price_history"], 0)
        self.assertEqual(result["latest_loaded_session"], "2026-03-05")
        self.assertEqual(result["latest_eligible_session"], "2026-02-03")
        self.assertEqual(result["record_counts"]["restricted_or_quarantined"], 2)
        self.assertEqual(result["record_counts"]["admitted_records"], 0)
        self.assertIsNone(result["latest_admitted_session"])

    def test_a22_concurrent_readiness_reads_preserve_database_bytes(self):
        before = hashlib.sha256(self.db.read_bytes()).hexdigest()
        def read_once(_):
            result = self._counts()
            return (result["active_generation"],
                    result["symbols_with_price_history"],
                    result["latest_eligible_session"])
        from app.main import _staging_db_counts
        with patch.dict(os.environ, {"NEPSE_STAGING_DB": str(self.db)}):
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(
                    lambda _: (
                        (lambda result: (
                            result["active_generation"],
                            result["symbols_with_price_history"],
                            result["latest_eligible_session"],
                        ))(_staging_db_counts(["AAA", "BBB", "CCC"]))
                    ),
                    range(24),
                ))
        self.assertEqual(set(results), {("generation-new", 1, "2026-02-03")})
        after = hashlib.sha256(self.db.read_bytes()).hexdigest()
        self.assertEqual(after, before)

    def test_a22_database_environment_is_restored_after_concurrent_reads(self):
        before = dict(os.environ)
        from app.main import _staging_db_counts
        with patch.dict(os.environ, {"NEPSE_STAGING_DB": str(self.db)}):
            with ThreadPoolExecutor(max_workers=4) as pool:
                list(pool.map(
                    lambda _: _staging_db_counts(["AAA", "BBB", "CCC"]),
                    range(8),
                ))
        self.assertEqual(dict(os.environ), before)


if __name__ == "__main__":
    unittest.main()
