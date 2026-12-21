"""Release-status tests — unified F03 schema ``nepse-release-status/1``.

Verifies /v1/release-status (and the /v1/research/release-status alias)
report only actual API-backed values: unset/missing/unreadable DB ->
honest UNKNOWN/UNAVAILABLE; a real staging DB -> live generation,
certification, turnover and restriction values; producer evidence dir ->
pending decisions, certification layers and blockers. Nothing is
hardcoded; admitted_records stays 0; production flags stay disabled.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.release_status import build_release_status, release_status, UNKNOWN  # noqa: E402

ENV_KEYS = ("NEPSE_STAGING_DB", "NEPSE_RELEASE_STATUS_DB",
            "NEPSE_RELEASE_EVIDENCE_DIR")


def _make_staging_db(path: Path) -> None:
    """View-discovery fixture (no manifest views): live values must be
    read from duckdb_views() when manifest_json carries no views."""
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


def _make_manifest_db(path: Path, active="staging_bundle_rel-2026-01-05a_2026-01-05e",
                      previous=None, eligible=1, total=2):
    """Manifest-driven fixture (Agent-8 shape): generation tables +
    manifest_json views map; live values resolved via the manifest."""
    import duckdb
    con = duckdb.connect(str(path))
    con.execute("CREATE TABLE staging_release_state (id INTEGER PRIMARY KEY,"
                " active_bundle VARCHAR, previous_bundle VARCHAR,"
                " updated_at VARCHAR)")
    con.execute("INSERT INTO staging_release_state VALUES (1,?,?,?)",
                [active, previous, "2026-12-03T00:00:00+00:00"])
    manifest = {"views": {
        "ohlcv_2015": {"table": "gen_ohlcv",
                       "columns": {"trade_date": "DATE"},
                       "digest": {"count": 2}},
        "canonical_record_certification_x": {
            "table": "gen_ledger",
            "columns": {"eligible": "VARCHAR"},
            "digest": {"count": total}},
        "canonical_record_turnover_x": {
            "table": "gen_to",
            "columns": {"turnover": "DECIMAL"},
            "digest": {"count": total}},
        "corroboration_p341": {
            "table": "gen_corr",
            "columns": {"verdict": "VARCHAR"},
            "digest": {"count": 8947}},
    }}
    con.execute("CREATE TABLE staging_release_generations "
                "(bundle_id VARCHAR PRIMARY KEY, gen_id VARCHAR, "
                "aggregate_sha256 VARCHAR, manifest_json VARCHAR, "
                "created_at VARCHAR)")
    con.execute("INSERT INTO staging_release_generations VALUES (?,?,?,?,?)",
                [active, "gen_x", "0" * 64, json.dumps(manifest),
                 "2026-12-03T00:00:00+00:00"])
    con.execute("CREATE TABLE gen_ohlcv (trade_date DATE, close DOUBLE)")
    con.execute("INSERT INTO gen_ohlcv VALUES ('2015-01-01',1.0),"
                "('2015-01-02',2.0)")
    con.execute("CREATE TABLE gen_ledger (eligible VARCHAR)")
    for i in range(total):
        con.execute("INSERT INTO gen_ledger VALUES (?)",
                    ["ELIGIBLE" if i < eligible else "BLOCKED"])
    con.execute("CREATE TABLE gen_to (turnover DOUBLE)")
    con.execute("INSERT INTO gen_to VALUES (1.0)")
    con.execute("CREATE TABLE gen_corr (verdict VARCHAR)")
    for i in range(8947):
        con.execute("INSERT INTO gen_corr VALUES ('EXACT_AGREE')")
    con.close()


def _write_evidence(root: Path) -> None:
    root.mkdir(exist_ok=True)
    (root / "owner_decision_package_unsigned_2026-12-03.json"
     ).write_text(json.dumps({"decisions": [
         {"decision_status": "UNSIGNED_PENDING_OWNER_REVIEW"}
     ] * 148}))
    (root / "t08_p349_p350_crosswalk_2026-12-03.json"
     ).write_text(json.dumps({"layer_counts": {
         "factual_completeness": {"COMPLETE": 7574},
         "mandatory_certification":
             {"BLOCKED_MISSING_MANDATORY_EVIDENCE": 11743}}}))


def _add_agent6_history(path: Path) -> None:
    """Add the supported non-prefixed Agent 6 price-history manifest view."""
    import duckdb
    con = duckdb.connect(str(path))
    row = con.execute(
        "SELECT manifest_json FROM staging_release_generations "
        "WHERE bundle_id='staging_bundle_rel-2026-01-05a_2026-01-05e'"
    ).fetchone()
    manifest = json.loads(row[0])
    manifest["views"]["agent6_deduplicated_history"] = {
        "table": "agent6_history",
        "columns": {"trade_date": "DATE"},
    }
    con.execute(
        "UPDATE staging_release_generations SET manifest_json=? "
        "WHERE bundle_id='staging_bundle_rel-2026-01-05a_2026-01-05e'",
        [json.dumps(manifest)])
    con.execute("CREATE TABLE agent6_history (symbol VARCHAR, trade_date DATE)")
    con.execute("INSERT INTO agent6_history VALUES "
                "('NABIL','2026-12-05'),('NABIL','2026-12-06')")
    con.close()


class ReleaseStatusTest(unittest.TestCase):
    def setUp(self):
        self._old = {k: os.environ.pop(k, None) for k in ENV_KEYS}

    def tearDown(self):
        for k, v in self._old.items():
            if v is not None:
                os.environ[k] = v

    def test_unset_db_reports_not_connected(self):
        d = build_release_status()
        self.assertEqual(d["staging_db"], "not_connected")
        self.assertEqual(d["active_generation"], UNKNOWN)
        self.assertEqual(d["eligible_records"], UNKNOWN)
        self.assertEqual(d["admitted_records"], 0)
        self.assertFalse(d["production_recommendations_enabled"])
        self.assertEqual(d["production_recommendations"], "DISABLED")
        self.assertTrue(d["research_only"])

    def test_missing_db_reports_missing(self):
        with tempfile.TemporaryDirectory() as td:
            os.environ["NEPSE_RELEASE_STATUS_DB"] = str(
                Path(td) / "nope.duckdb")
            d = build_release_status()
        self.assertEqual(d["staging_db"], "missing")
        self.assertEqual(d["active_generation"], UNKNOWN)

    def test_connected_db_reports_live_values(self):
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
        self.assertEqual(d["certification"]["ledger_rows"], 3)
        self.assertEqual(d["latest_certified_session"], "2026-11-27")
        self.assertEqual(d["restricted_records"], 3)
        self.assertEqual(d["quarantined_records"], 1)
        self.assertEqual(d["turnover_coverage"]["sidecar_rows"], 2)
        self.assertEqual(d["pending_human_decisions"]["held_records"], 3)
        self.assertEqual(d["ca_restrictions"], 1)
        self.assertEqual(d["suspension_restrictions"], 1)
        self.assertEqual(d["certification_coverage"], "3 certification ledger rows")
        self.assertFalse(d["production_recommendations_enabled"])

    def test_manifest_db_reports_generation_detail(self):
        """Agent-8 manifest-driven shape: per-generation digests, ledger
        via manifest views, turnover sidecar + corroboration, ohlcv
        session fallback."""
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "staging.duckdb"
            _make_manifest_db(db)
            ev = Path(td) / "evidence"
            _write_evidence(ev)
            os.environ["NEPSE_STAGING_DB"] = str(db)
            os.environ["NEPSE_RELEASE_EVIDENCE_DIR"] = str(ev)
            d = build_release_status()
        self.assertEqual(d["staging_db"], "connected")
        self.assertEqual(
            d["active_generation"],
            "staging_bundle_rel-2026-01-05a_2026-01-05e")
        self.assertEqual(d["latest_certified_session"], "2015-01-02")
        self.assertEqual(d["certification"]["eligible_records"], 1)
        self.assertEqual(d["certification"]["blocked_or_unverified"], 1)
        self.assertEqual(d["turnover_coverage"]["sidecar_rows"], 1)
        self.assertEqual(
            d["turnover_coverage"]["corroboration_exact_agree"], 8947)
        self.assertEqual(d["generations"][
            "staging_bundle_rel-2026-01-05a_2026-01-05e"]["tables"], 4)
        phd = d["pending_human_decisions"]
        self.assertEqual(phd["owner_decisions_pending"], 148)
        self.assertEqual(
            d["certification_layers"]["factual_completeness"]["COMPLETE"],
            7574)
        self.assertEqual(d["admitted_records"], 0)
        self.assertEqual(d["authorized_records"], UNKNOWN)

    def test_latest_loaded_session_includes_agent6_deduplicated_history(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "staging.duckdb"
            _make_manifest_db(db)
            _add_agent6_history(db)
            os.environ["NEPSE_STAGING_DB"] = str(db)
            data = build_release_status()
        self.assertEqual(data["latest_loaded_session"], "2026-12-06")
        self.assertEqual(data["latest_certified_session"], "2015-01-02")

    def test_evidence_dir_absent_is_unavailable_not_fabricated(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "staging.duckdb"
            _make_staging_db(db)
            os.environ["NEPSE_STAGING_DB"] = str(db)
            os.environ["NEPSE_RELEASE_EVIDENCE_DIR"] = str(
                Path(td) / "missing")
            d = build_release_status()
        self.assertEqual(d["staging_db"], "connected")
        self.assertEqual(d["certification_layers"]["status"],
                         "UNAVAILABLE")
        self.assertIsNone(d["blockers"])

    def test_alias_route_returns_identical_payload(self):
        d1 = build_release_status()
        d2 = release_status()
        self.assertEqual(d1, d2)

    def test_api_routes(self):
        from fastapi.testclient import TestClient
        from app.main import app
        with TestClient(app) as client:
            for path in ("/v1/release-status",
                         "/v1/research/release-status"):
                r = client.get(path)
                self.assertEqual(r.status_code, 200, path)
                d = r.json()
                self.assertEqual(d["schema"], "nepse-release-status/1")
                self.assertIn("active_generation", d)
                self.assertEqual(d["production_recommendations"],
                                 "DISABLED")
                self.assertTrue(d["research_only"])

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
