import json
import os
import tempfile
import unittest
from pathlib import Path

import duckdb
from fastapi.testclient import TestClient

from app.main import app
from app import release_status as rs


def _make_db(path: Path, active="staging_bundle_rel-2026-01-05a_2026-01-05e",
             previous=None, eligible=1, total=2):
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


class ReleaseStatusTests(unittest.TestCase):
    def test_unavailable_without_env(self):
        old = {k: os.environ.pop(k, None) for k in
               ("NEPSE_STAGING_DB", "NEPSE_RELEASE_EVIDENCE_DIR")}
        try:
            d = rs.release_status()
            self.assertEqual(d["active_generation"], "UNAVAILABLE")
            self.assertEqual(d["admitted_records"], 0)
            self.assertEqual(d["research_only"], True)
            self.assertEqual(d["production_recommendations"],
                             "DISABLED")
        finally:
            for k, v in old.items():
                if v is not None:
                    os.environ[k] = v

    def test_full_status_from_artifacts(self):
        with tempfile.TemporaryDirectory() as td:
            db = Path(td) / "staging.duckdb"
            _make_db(db)
            ev = Path(td) / "evidence"
            ev.mkdir()
            (ev / "owner_decision_package_unsigned_2026-12-03.json"
             ).write_text(json.dumps({"decisions": [
                 {"decision_status": "UNSIGNED_PENDING_OWNER_REVIEW"}
             ] * 148}))
            (ev / "t08_p349_p350_crosswalk_2026-12-03.json"
             ).write_text(json.dumps({"layer_counts": {
                 "factual_completeness": {"COMPLETE": 7574},
                 "mandatory_certification":
                     {"BLOCKED_MISSING_MANDATORY_EVIDENCE": 11743}}}))
            os.environ["NEPSE_STAGING_DB"] = str(db)
            os.environ["NEPSE_RELEASE_EVIDENCE_DIR"] = str(ev)
            try:
                d = rs.release_status()
            finally:
                os.environ.pop("NEPSE_STAGING_DB", None)
                os.environ.pop("NEPSE_RELEASE_EVIDENCE_DIR", None)
            self.assertEqual(d["active_generation"],
                             "staging_bundle_rel-2026-01-05a_2026-01-05e")
            self.assertIsNone(d["previous_generation"])
            self.assertEqual(
                d["latest_certified_session"]["latest_certified_session"],
                "2015-01-02")
            self.assertEqual(d["certification_coverage"]
                             ["eligible_records"], 1)
            self.assertEqual(d["certification_coverage"]
                             ["blocked_or_unverified"], 1)
            self.assertEqual(d["turnover_coverage"]["sidecar_rows"], 1)
            self.assertEqual(
                d["turnover_coverage"]["corroboration_exact_agree"],
                8947)
            self.assertEqual(d["pending_human_decisions"]["total"], 148)
            self.assertEqual(
                d["certification_layers"]
                ["factual_completeness"]["COMPLETE"], 7574)
            self.assertEqual(d["admitted_records"], 0)

    def test_api_route(self):
        with TestClient(app) as client:
            r = client.get("/v1/research/release-status")
            self.assertEqual(r.status_code, 200)
            d = r.json()
            self.assertIn("active_generation", d)
            self.assertEqual(d["production_recommendations"],
                             "DISABLED")
            self.assertTrue(d["research_only"])


if __name__ == "__main__":
    unittest.main()
