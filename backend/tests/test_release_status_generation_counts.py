"""Regression tests for generation-bound readiness/release-status counts.

Covers the rel-2026-12-05a live-runtime defects:
- _staging_db_counts must read BOTH the consumer gen_* schema and the
  staging_release_* schema produced by scripts/staging_release_refresh.py.
- symbols_with_price_history must be intersected with the candidate
  universe (non-candidate histories reported separately, never negative).
- certification blocker_overlap must report exact co-occurrence counts.
- turnover corroboration evidence must reconcile with the sidecar.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def _make_staging_db(path):
    """Minimal staging_release_* schema as written by
    scripts/staging_release_refresh.py."""
    import duckdb
    con = duckdb.connect(str(path))
    con.execute("""
        CREATE TABLE staging_release_state
        (id INTEGER PRIMARY KEY, active_bundle VARCHAR,
         previous_bundle VARCHAR, updated_at VARCHAR)""")
    con.execute("""
        CREATE TABLE staging_release_generations
        (bundle_id VARCHAR PRIMARY KEY, gen_id VARCHAR,
         aggregate_sha256 VARCHAR, manifest_json VARCHAR,
         created_at VARCHAR)""")
    con.execute("""
        CREATE TABLE staging_gen_rel_test_ohlcv_2026 (
            symbol VARCHAR, trade_date DATE, open DOUBLE, high DOUBLE,
            low DOUBLE, close DOUBLE, volume BIGINT)""")
    con.execute("""
        INSERT INTO staging_gen_rel_test_ohlcv_2026 VALUES
        ('NMB','2026-01-05',1,2,1,2,10),
        ('NMB','2026-01-06',2,3,2,3,20),
        ('ADBL','2026-01-05',5,6,5,6,30),
        ('ZZZZ','2026-01-05',7,8,7,8,40)""")
    con.execute("""
        CREATE TABLE staging_gen_rel_test_agent6_deduplicated_history (
            symbol VARCHAR, trade_date DATE, open DOUBLE, high DOUBLE,
            low DOUBLE, close DOUBLE, volume BIGINT)""")
    con.execute("""
        INSERT INTO staging_gen_rel_test_agent6_deduplicated_history
        VALUES ('NMB','2026-01-07',1,2,1,2,50)""")
    con.execute("""
        CREATE TABLE staging_gen_rel_test_canonical_record_certification_x (
            symbol VARCHAR, trade_date DATE, eligible VARCHAR,
            ca_clearance VARCHAR, point_in_time VARCHAR,
            adjusted_series_eligible VARCHAR, turnover_evidence VARCHAR)""")
    con.execute("""
        INSERT INTO staging_gen_rel_test_canonical_record_certification_x
        VALUES
        ('NMB','2026-01-05','BLOCKED','UNVERIFIED','UNVERIFIED','UNVERIFIED','SOURCE_TURNOVER_MISSING'),
        ('NMB','2026-01-06','BLOCKED','UNVERIFIED','UNVERIFIED','UNVERIFIED','SOURCE_TURNOVER_MISSING'),
        ('ADBL','2026-01-05','ELIGIBLE','VERIFIED','VERIFIED','VERIFIED','VERIFIED')""")
    con.execute("""
        CREATE TABLE staging_gen_rel_test_canonical_record_turnover_x (
            symbol VARCHAR, trade_date DATE, turnover DOUBLE)""")
    con.execute("""
        INSERT INTO staging_gen_rel_test_canonical_record_turnover_x
        VALUES ('NMB','2026-01-05',100.0)""")
    con.execute("""
        CREATE TABLE staging_gen_rel_test_held_records (
            reason VARCHAR, symbol VARCHAR)""")
    con.execute("""
        INSERT INTO staging_gen_rel_test_held_records
        VALUES ('dup','X'),('session','Y')""")
    con.execute("""
        CREATE TABLE staging_gen_rel_test_duplicate_groups (
            dup_group_id VARCHAR)""")
    con.execute("""
        INSERT INTO staging_gen_rel_test_duplicate_groups
        VALUES ('g1'),('g2'),('g3')""")
    con.execute("""
        CREATE TABLE staging_gen_rel_test_agent6_floorsheet_reconstructed_ohlcv (
            symbol VARCHAR, trade_date DATE, open DOUBLE, high DOUBLE,
            low DOUBLE, close DOUBLE, volume BIGINT,
            agent5_broker_adjudication VARCHAR)""")
    con.execute("""
        INSERT INTO staging_gen_rel_test_agent6_floorsheet_reconstructed_ohlcv
        VALUES
        ('NMB','2026-01-05',1,2,1,2,10,'OK'),
        ('NMB','2024-03-10',1,2,1,2,10,'UNRESOLVED_RESTRICTED'),
        ('ADBL','2024-08-01',1,2,1,2,10,'UNRESOLVED_RESTRICTED')""")
    views = {
        "ohlcv_2026": "staging_gen_rel_test_ohlcv_2026",
        "agent6_deduplicated_history":
            "staging_gen_rel_test_agent6_deduplicated_history",
        "canonical_record_certification_x":
            "staging_gen_rel_test_canonical_record_certification_x",
        "canonical_record_turnover_x":
            "staging_gen_rel_test_canonical_record_turnover_x",
        "held_records": "staging_gen_rel_test_held_records",
        "duplicate_groups": "staging_gen_rel_test_duplicate_groups",
        "agent6_floorsheet_reconstructed_ohlcv":
            "staging_gen_rel_test_agent6_floorsheet_reconstructed_ohlcv",
    }
    cols = {}
    for v, t in views.items():
        schema = {r[0]: r[1] for r in con.execute(
            "SELECT column_name, data_type FROM information_schema.columns"
            " WHERE table_name=?", [t]).fetchall()}
        cols[v] = {"table": t, "columns": schema, "digest": {"count": 0}}
        con.execute(f'CREATE VIEW "{v}" AS SELECT * FROM "{t}"')
    manifest = json.dumps({"views": cols})
    con.execute("INSERT INTO staging_release_state VALUES (1,"
                "'staging_bundle_rel-test_2026-01-01','prev-bundle','now')")
    con.execute("INSERT INTO staging_release_generations VALUES "
                "('staging_bundle_rel-test_2026-01-01','gen-rel-test',"
                "'agg',?, 'now')", [manifest])
    con.execute("INSERT INTO staging_release_generations VALUES "
                "('staging_bundle_prev_2026-01-01','gen-prev','agg','{}',"
                " 'now')")
    con.close()


class TestStagingDbCounts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "staging.duckdb"
        _make_staging_db(self.db)
        self._old = {k: os.environ.get(k) for k in
                     ("NEPSE_STAGING_DB", "NEPSE_API_DATABASE")}
        os.environ["NEPSE_STAGING_DB"] = str(self.db)
        os.environ.pop("NEPSE_API_DATABASE", None)

    def tearDown(self):
        for k, v in self._old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def test_staging_schema_counts(self):
        from app.main import _staging_db_counts
        out = _staging_db_counts(["NMB", "ADBL"])
        self.assertEqual(out["staging_db"], "connected")
        self.assertEqual(out["active_generation"],
                         "staging_bundle_rel-test_2026-01-01")
        self.assertEqual(out["previous_generation"], "prev-bundle")
        # 4 ohlcv + 1 dedup + 3 floorsheet = 8 price observations
        self.assertEqual(out["loaded_price_bars"], 8)
        # distinct symbols across price views: NMB, ADBL, ZZZZ = 3
        self.assertEqual(out["symbols_with_price_history_all"], 3)
        # candidate intersection excludes ZZZZ
        self.assertEqual(out["symbols_with_price_history"], 2)
        self.assertEqual(out["latest_session"].isoformat()
                         if hasattr(out["latest_session"], "isoformat")
                         else out["latest_session"], "2026-01-07")
        self.assertEqual(out["certification_rows"], 3)
        self.assertEqual(out["eligible_records"], 1)
        self.assertEqual(out["turnover_rows"], 1)
        self.assertEqual(out["held_records"], 2)
        self.assertEqual(out["quarantined_records"], 3)
        # 2 UNRESOLVED_RESTRICTED floorsheet rows, 1 OK excluded
        self.assertEqual(out["restricted_or_quarantined"], 2)
        self.assertEqual(len(out["generation_states"]), 2)

    def test_no_candidate_manifest_keeps_intersection_unknown(self):
        from app.main import _staging_db_counts
        out = _staging_db_counts()
        self.assertIsNone(out["symbols_with_price_history"])
        self.assertEqual(out["symbols_with_price_history_all"], 3)

    def test_readiness_reconciliation_non_negative(self):
        from app.main import research_readiness
        r = research_readiness()
        rec = r["universe_reconciliation"]
        self.assertIsNotNone(rec["without_price_history"])
        self.assertGreaterEqual(rec["without_price_history"], 0)
        self.assertEqual(rec["symbols_with_loaded_price_history"],
                         r["symbols_with_price_history"])
        # hardcoded stale figure must be gone
        self.assertNotIn("(204)", rec["explanation"])


class TestReleaseStatusBlockers(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "staging.duckdb"
        _make_staging_db(self.db)
        self.evd = Path(self.tmp.name) / "evidence"
        self.evd.mkdir()
        (self.evd / "owner_decision_package_unsigned_x.json").write_text(
            json.dumps({"decisions": [
                {"decision_status": "UNSIGNED_PENDING_OWNER_REVIEW",
                 "unresolved_category": "UNRESOLVED_A"},
                {"decision_status": "SIGNED",
                 "unresolved_category": None}]}))
        (self.evd / "t08_p349_p350_crosswalk_x.json").write_text(
            json.dumps({"layer_counts": {
                "factual_completeness": {"COMPLETE": 1},
                "mandatory_certification": {"BLOCKED": 1},
                "authorization": {"NOT_GRANTED": 1},
                "admission": {"NOT_ADMITTED": 1}}}))
        (self.evd / "t03_turnover_corroboration_verify_x.json").write_text(
            json.dumps({"schema": "nepse-turnover-corroboration-verify/1",
                        "ok": True, "errors": [],
                        "sidecar": {"rows": 1, "sha256": "ab" * 32},
                        "coverage": {"corroborated_rows": 1,
                                     "uncorroborated_sidecar_rows": 0},
                        "joined_exact": 1, "mismatched": 0,
                        "admitted_records": 0}))
        self._old = {k: os.environ.get(k) for k in
                     ("NEPSE_STAGING_DB", "NEPSE_RELEASE_EVIDENCE_DIR",
                      "NEPSE_RELEASE_STATUS_DB", "NEPSE_API_DATABASE")}
        os.environ["NEPSE_STAGING_DB"] = str(self.db)
        os.environ["NEPSE_RELEASE_EVIDENCE_DIR"] = str(self.evd)
        for k in ("NEPSE_RELEASE_STATUS_DB", "NEPSE_API_DATABASE"):
            os.environ.pop(k, None)

    def tearDown(self):
        for k, v in self._old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        self.tmp.cleanup()

    def test_blocker_overlap_exact(self):
        from app.release_status import build_release_status
        r = build_release_status()
        cert = r["certification"]
        self.assertEqual(cert["status"], "OK")
        combos = cert["blocker_overlap"]
        total = sum(c["records"] for c in combos)
        self.assertEqual(total, cert["ledger_rows"])
        # exact co-occurrence: 2 BLOCKED rows share identical blockers
        blocked = [c for c in combos if c["ca_clearance"] == "UNVERIFIED"]
        self.assertEqual(sum(c["records"] for c in blocked), 2)

    def test_corroboration_reconciled(self):
        from app.release_status import build_release_status
        r = build_release_status()
        tov = r["turnover_coverage"]
        self.assertEqual(tov["corroboration_status"],
                         "evidence_unbound_active_sidecar_source_sha_missing")
        self.assertEqual(tov["corroboration_evidence"]["joined_exact"], 1)
        self.assertEqual(r["turnover_corroboration"]["ok"], True)

    def test_owner_decisions_exposed(self):
        from app.release_status import build_release_status
        r = build_release_status()
        self.assertEqual(r["owner_decisions"]["total"], 2)
        self.assertEqual(r["owner_decisions"]["pending_defer"], 1)



class ActiveGenerationSelectionTests(unittest.TestCase):
    def test_multiple_legacy_activated_generations_fail_closed(self):
        import duckdb
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "ambiguous.duckdb"
            con = duckdb.connect(str(db))
            con.execute("""
                CREATE TABLE generation_state (
                    generation_id VARCHAR, release_id VARCHAR,
                    status VARCHAR, symbol_count BIGINT,
                    record_count BIGINT, created_at TIMESTAMPTZ)
            """)
            con.execute("""
                INSERT INTO generation_state VALUES
                ('gen-old','rel-old','activated',10,100,'2026-12-01'),
                ('gen-new','rel-new','activated',11,110,'2026-12-02')
            """)
            con.close()
            old = {k: os.environ.get(k) for k in
                   ("NEPSE_STAGING_DB", "NEPSE_API_DATABASE")}
            try:
                os.environ["NEPSE_STAGING_DB"] = str(db)
                os.environ.pop("NEPSE_API_DATABASE", None)
                from app.main import _staging_db_counts
                result = _staging_db_counts()
                self.assertEqual(result["status"], "UNAVAILABLE")
                self.assertEqual(
                    result["reason"], "multiple_activated_generations")
                self.assertEqual(
                    result["active_generation_status"],
                    "ambiguous_multiple_activated_generations")
                self.assertIsNone(result["active_generation"])
            finally:
                for key, value in old.items():
                    if value is None:
                        os.environ.pop(key, None)
                    else:
                        os.environ[key] = value


if __name__ == "__main__":
    unittest.main()
