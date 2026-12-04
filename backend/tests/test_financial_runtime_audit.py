"""P0 financial runtime integrity audit — independent regression suite.

Read-only audit of the manifest-bound PIT financial data service and
the committed evidence store. Complements test_financial_data_service
with boundary/timezone/restatement/cache cases required by the P0
runtime integrity audit (T02/T05). Runs without app.main so it is
immune to unrelated HTTP-layer import defects.
"""
import hashlib
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.financial_data_service import (  # noqa: E402
    FinancialDataService, FinancialDataServiceError)

REPO_BACKEND = Path(__file__).resolve().parent.parent
EVIDENCE_DIR = (REPO_BACKEND / "evidence" /
                "sharesansar_fundamentals_2026-12-02")
DB = EVIDENCE_DIR / "fundamentals_store.duckdb"
MANIFEST = EVIDENCE_DIR / "extracted" / "artifact_manifest_f01.json"

AS_OF = "2026-12-02T10:30:00+00:00"


def _service():
    return FinancialDataService(DB, manifest_path=MANIFEST)


def _synthetic_store(td: Path) -> tuple[Path, Path]:
    """Manifest-bound store with PIT adversarial rows."""
    import duckdb
    db = Path(td) / "audit.duckdb"
    con = duckdb.connect(str(db))
    con.execute("""
        CREATE TABLE normalized_evidence_records(
            record_id VARCHAR PRIMARY KEY, fetch_id VARCHAR,
            source_id VARCHAR, payload_sha256 VARCHAR,
            source_row_number BIGINT, record_type VARCHAR,
            session_date DATE,
            available_at TIMESTAMP WITH TIME ZONE,
            source_validation_status VARCHAR,
            finality_status VARCHAR, parser_version VARCHAR,
            record_json VARCHAR)""")

    def rec(sym, extra=None):
        d = {"symbol": sym,
             "payload": {"symbol": sym, "metrics": {"m": 1}}}
        d.update(extra or {})
        return json.dumps(d)

    rows = [
        # exact-boundary record: available_at == query as_of
        ("b1", "fundamental_observation",
         rec("BOUND"), datetime(2026, 6, 1, tzinfo=timezone.utc)),
        # NULL authoritative timestamp — must never be served
        ("n1", "fundamental_observation",
         rec("NULLTS"), None),
        # future-dated — must never leak into past queries
        ("f1", "fundamental_observation",
         rec("FUTURE"), datetime(2030, 1, 1, tzinfo=timezone.utc)),
        # restatement published later — PIT hides it before avail
        ("r1", "fundamental_observation",
         rec("REST", {"is_restatement": True, "supersedes": "old"}),
         datetime(2026, 3, 1, tzinfo=timezone.utc)),
    ]
    for i, (rid, rt, rj, avail) in enumerate(rows):
        con.execute(
            "INSERT INTO normalized_evidence_records VALUES "
            "(?,?,?,?,?,?,?,?,?,?,?,?)",
            [rid, f"f{i}", "src", "0" * 64, i, rt, None, avail,
             "review_required", "provisional", "audit", rj])
    con.close()
    mp = Path(td) / "artifact_manifest_f01.json"
    mp.write_text(json.dumps({"artifact_sha256": {
        "audit.duckdb": hashlib.sha256(db.read_bytes()).hexdigest()}}))
    return db, mp


@unittest.skipUnless(DB.exists(), "evidence store not present")
class TestRealStoreAudit(unittest.TestCase):
    """Contract-level assertions against the committed store."""

    def test_symbol_coverage_260(self):
        res = _service().query(as_of=AS_OF)
        syms = {r["symbol"] for r in res["records"] if r["symbol"]}
        self.assertEqual(len(syms), 260)

    def test_ebl_revenue_growth_exact(self):
        res = _service().query(as_of=AS_OF, symbol="EBL",
                               record_type="valuation")
        vals = [r["payload"] for r in res["records"]
                if (r["payload"] or {}).get("status") == "verified"]
        self.assertTrue(vals)
        self.assertAlmostEqual(
            vals[0]["metrics"]["revenue_growth"], 0.111535, places=5)

    def test_provenance_fields_present(self):
        res = _service().query(as_of=AS_OF, symbol="EBL",
                               record_type="fundamental_observation")
        self.assertTrue(res["records"])
        rec = res["records"][0]["record"]
        for key in ("fetch_id", "parser_version", "finality_status",
                    "source_validation_status", "available_at"):
            self.assertIn(key, rec)
        p = rec.get("payload") or {}
        self.assertTrue(p.get("source_sha256") or
                        p.get("source_payload_sha256"))

    def test_pit_boundary_excludes_pre_acquisition(self):
        # First acquisition ~2026-12-02; a 2020 as_of must serve zero.
        res = _service().query(as_of="2020-06-01T00:00:00+00:00")
        self.assertEqual(res["record_count"], 0)

    def test_research_flags_everywhere(self):
        res = _service().query(as_of=AS_OF)
        self.assertTrue(res["research_only"])
        self.assertFalse(res["production_eligible"])
        self.assertTrue(res["manifest_verified"])

    def test_quarantined_conflicts_still_quarantined(self):
        # 37 prior conflicts must remain excluded from merged priors;
        # the quarantine artifact is manifest-bound and unchanged.
        qf = EVIDENCE_DIR / "extracted" / "prior_conflicts_quarantine.jsonl"
        rows = [json.loads(l) for l in qf.read_text().splitlines()
                if l.strip()]
        self.assertEqual(len(rows), 37)
        self.assertTrue(all(r.get("reason") ==
                            "conflicting_same_period_values"
                            for r in rows))


@unittest.skipUnless(DB.exists(), "evidence store not present")
class TestPITAdversarial(unittest.TestCase):
    """Synthetic-store boundary, timezone, NULL, restatement, cache."""

    def test_exact_available_at_boundary_inclusive(self):
        with tempfile.TemporaryDirectory() as td:
            db, mp = _synthetic_store(Path(td))
            svc = FinancialDataService(db, manifest_path=mp)
            res = svc.query(as_of="2026-06-01T00:00:00+00:00")
            syms = {r["symbol"] for r in res["records"]}
            self.assertIn("BOUND", syms)   # <= semantics: inclusive
            self.assertIn("REST", syms)
            self.assertNotIn("FUTURE", syms)
            self.assertNotIn("NULLTS", syms)

    def test_null_authoritative_timestamp_never_served(self):
        with tempfile.TemporaryDirectory() as td:
            db, mp = _synthetic_store(Path(td))
            svc = FinancialDataService(db, manifest_path=mp)
            for as_of in ("2026-01-01T00:00:00+00:00",
                          "2031-01-01T00:00:00+00:00"):
                res = svc.query(as_of=as_of)
                self.assertNotIn("NULLTS",
                                 {r["symbol"] for r in res["records"]})

    def test_future_dated_never_leaks(self):
        with tempfile.TemporaryDirectory() as td:
            db, mp = _synthetic_store(Path(td))
            svc = FinancialDataService(db, manifest_path=mp)
            res = svc.query(as_of="2026-12-31T23:59:59+00:00")
            self.assertNotIn("FUTURE",
                             {r["symbol"] for r in res["records"]})

    def test_timezone_variants_normalize(self):
        with tempfile.TemporaryDirectory() as td:
            db, mp = _synthetic_store(Path(td))
            svc = FinancialDataService(db, manifest_path=mp)
            # All of these denote instants >= BOUND's available_at
            # (2026-06-01T00:00Z) except the last which is earlier.
            for as_of in ("2026-06-01T05:30:00+05:30",
                          "2026-06-01T00:00:00Z",
                          "2026-06-01",
                          "2026-05-31T19:00:00-05:00"):
                res = svc.query(as_of=as_of)
                self.assertIn("BOUND",
                              {r["symbol"] for r in res["records"]},
                              as_of)
            res = svc.query(as_of="2026-05-31T00:00:00+00:00")
            self.assertNotIn("BOUND",
                             {r["symbol"] for r in res["records"]})

    def test_naive_as_of_treated_as_utc(self):
        with tempfile.TemporaryDirectory() as td:
            db, mp = _synthetic_store(Path(td))
            svc = FinancialDataService(db, manifest_path=mp)
            # naive "2026-06-01" == 2026-06-01T00:00Z -> boundary hit
            res = svc.query(as_of="2026-06-01")
            self.assertIn("BOUND",
                          {r["symbol"] for r in res["records"]})

    def test_per_query_refresh_across_pit_boundary(self):
        # Same service instance must reflect different as_of cuts —
        # no cached result set may leak across PIT boundaries.
        with tempfile.TemporaryDirectory() as td:
            db, mp = _synthetic_store(Path(td))
            svc = FinancialDataService(db, manifest_path=mp)
            early = svc.query(as_of="2026-02-01T00:00:00+00:00")
            late = svc.query(as_of="2026-12-01T00:00:00+00:00")
            self.assertEqual(early["record_count"], 0)
            self.assertEqual(late["record_count"], 2)
            self.assertTrue(early["manifest_verified"])
            self.assertTrue(late["manifest_verified"])

    def test_restatement_gated_by_availability(self):
        # A restated record is invisible before its own available_at;
        # the service has no "latest wins" shortcut.
        with tempfile.TemporaryDirectory() as td:
            db, mp = _synthetic_store(Path(td))
            svc = FinancialDataService(db, manifest_path=mp)
            before = svc.query(as_of="2026-02-15T00:00:00+00:00")
            self.assertNotIn("REST",
                             {r["symbol"] for r in before["records"]})
            after = svc.query(as_of="2026-04-01T00:00:00+00:00")
            self.assertIn("REST",
                          {r["symbol"] for r in after["records"]})

    def test_symbol_filter_is_case_sensitive_documented(self):
        with tempfile.TemporaryDirectory() as td:
            db, mp = _synthetic_store(Path(td))
            svc = FinancialDataService(db, manifest_path=mp)
            # Symbols are stored uppercase; lowercase queries return
            # zero rather than fuzzy-matching — fail-closed, not a
            # correctness defect. Consumers must normalize case.
            res = svc.query(as_of="2026-12-01T00:00:00+00:00",
                            symbol="bound")
            self.assertEqual(res["record_count"], 0)


if __name__ == "__main__":
    unittest.main()
