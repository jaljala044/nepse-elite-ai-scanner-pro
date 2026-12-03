"""T10 — release-status read model tests.

Verifies /v1/release-status reports only actual API-backed values:
unset/missing/unreadable DB -> honest UNKNOWN/not_connected; a real
staging DB -> live generation, certification and restriction counts.
Nothing is hardcoded; production flags stay disabled.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.release_status import build_release_status, UNKNOWN  # noqa: E402


def _make_staging_db(path: Path) -> None:
    import duckdb
    con = duckdb.connect(str(path))
    con.execute("CREATE TABLE staging_release_state "
                "(id INTEGER PRIMARY KEY, active_bundle VARCHAR, "
                "previous_bundle VARCHAR, updated_at VARCHAR)")
    con.execute("INSERT INTO staging_release_state VALUES "
                "(1,'gen-B','gen-A','2026-12-03T00:00:00Z')")
    con.execute("CREATE TABLE staging_release_generations "
                "(bundle_id VARCHAR PRIMARY KEY, gen_id VARCHAR, "
                "aggregate_sha256 VARCHAR, manifest_json VARCHAR, "
                "created_at VARCHAR)")
    con.execute("INSERT INTO staging_release_generations VALUES "
                "('gen-A','g1','aa','{}','t'),('gen-B','g2','bb','{}','t')")
    con.execute("CREATE TABLE cert_src (eligible VARCHAR, trade_date DATE, "
                "ca_clearance VARCHAR, lifecycle VARCHAR)")
    con.execute("INSERT INTO cert_src VALUES "
                "('ELIGIBLE','2026-11-27','VERIFIED','VERIFIED'),"
                "('BLOCKED','2026-11-27','UNVERIFIED','VERIFIED'),"
                "('BLOCKED','2026-11-26','VERIFIED','SUSPENDED')")
    con.execute("CREATE VIEW canonical_record_certification_test AS "
                "SELECT * FROM cert_src")
    con.execute("CREATE VIEW canonical_record_certification_summary AS "
                "SELECT count(*) AS n FROM cert_src")
    con.execute("CREATE TABLE held_src (x INTEGER)")
    con.execute("INSERT INTO held_src VALUES (1),(2),(3)")
    con.execute("CREATE VIEW held_records AS SELECT * FROM held_src")
    con.execute("CREATE TABLE dup_src (x INTEGER)")
    con.execute("INSERT INTO dup_src VALUES (1)")
    con.execute("CREATE VIEW duplicate_groups AS SELECT * FROM dup_src")
    con.execute("CREATE TABLE to_src (x INTEGER)")
    con.execute("INSERT INTO to_src VALUES (1),(2)")
    con.execute("CREATE VIEW turnover_sidecar_test AS SELECT * FROM to_src")
    con.close()


class ReleaseStatusTest(unittest.TestCase):
    def setUp(self):
        self._old = os.environ.pop("NEPSE_RELEASE_STATUS_DB", None)

    def tearDown(self):
        if self._old is not None:
            os.environ["NEPSE_RELEASE_STATUS_DB"] = self._old
        else:
            os.environ.pop("NEPSE_RELEASE_STATUS_DB", None)

    def test_unset_db_reports_not_connected(self):
        d = build_release_status()
        self.assertEqual(d["staging_db"], "not_connected")
        self.assertEqual(d["active_generation"], UNKNOWN)
        self.assertEqual(d["eligible_records"], UNKNOWN)
        self.assertFalse(d["production_recommendations_enabled"])
        self.assertTrue(d["research_only"])

    def test_missing_db_reports_missing(self):
        with tempfile.TemporaryDirectory() as td:
            os.environ["NEPSE_RELEASE_STATUS_DB"] = str(
                Path(td) / "nope.duckdb")
            d = build_release_status()
        self.assertEqual(d["staging_db"], "missing")
        self.assertEqual(d["active_generation"], UNKNOWN)

    def test_connected_db_reports_live_values(self):
        import duckdb  # noqa: F401  (ensures backend dep present)
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "staging.duckdb"
            _make_staging_db(db)
            os.environ["NEPSE_RELEASE_STATUS_DB"] = str(db)
            d = build_release_status()
        self.assertEqual(d["staging_db"], "connected")
        self.assertEqual(d["active_generation"], "gen-B")
        self.assertEqual(d["previous_generation"], "gen-A")
        self.assertEqual(d["imported_generations"], 2)
        self.assertEqual(d["eligible_records"], 1)
        self.assertEqual(d["blocked_records"], 2)
        self.assertEqual(d["latest_certified_session"], "2026-11-27")
        self.assertEqual(d["restricted_records"], 3)
        self.assertEqual(d["quarantined_records"], 1)
        self.assertEqual(d["turnover_coverage"], 2)
        self.assertEqual(d["pending_human_decisions"], 3)
        self.assertEqual(d["ca_restrictions"], 1)
        self.assertEqual(d["suspension_restrictions"], 1)
        self.assertIn("certified rows", d["certification_coverage"])
        self.assertFalse(d["production_recommendations_enabled"])

    def test_corrupt_db_reports_unreadable(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.duckdb"
            bad.write_bytes(b"not a duckdb file")
            os.environ["NEPSE_RELEASE_STATUS_DB"] = str(bad)
            d = build_release_status()
        self.assertEqual(d["staging_db"], "unreadable")
        self.assertEqual(d["active_generation"], UNKNOWN)


if __name__ == "__main__":
    unittest.main()
