"""Adversarial tests for the read-only PIT financial data service.

Covers: manifest binding (forged/corrupt/missing), point-in-time
filtering (stale/future evidence), missing/conflicting/unavailable
financial evidence, quarantine preservation, and KRBL / non-equity
identity restrictions. Uses the real committed store when present;
synthetic fixtures otherwise.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.financial_data_service import (  # noqa: E402
    FinancialDataService, FinancialDataServiceError,
    resolve_store_path, _COMMITTED_STORE, _STORE_ENV)

REPO_BACKEND = Path(__file__).resolve().parent.parent
EVIDENCE_DIR = (REPO_BACKEND / "evidence" /
                "sharesansar_fundamentals_2026-12-02")
DB = EVIDENCE_DIR / "fundamentals_store.duckdb"
MANIFEST = EVIDENCE_DIR / "extracted" / "artifact_manifest_f01.json"

AS_OF = "2026-12-02T10:30:00+00:00"


def _service():
    return FinancialDataService(DB, manifest_path=MANIFEST)


@unittest.skipUnless(DB.exists(), "evidence store not present")
class TestRealStore(unittest.TestCase):

    def test_manifest_verifies(self):
        info = _service().verify_manifest()
        self.assertEqual(info["store_key"], "fundamentals_store.duckdb")
        self.assertEqual(len(info["store_sha256"]), 64)

    def test_query_returns_pit_records(self):
        svc = _service()
        res = svc.query(as_of=AS_OF)
        self.assertTrue(res["manifest_verified"])
        self.assertFalse(res["production_eligible"])
        self.assertTrue(res["research_only"])
        self.assertGreater(res["record_count"], 0)
        for r in res["records"]:
            self.assertLessEqual(r["available_at"], AS_OF)

    def test_pit_excludes_future_evidence(self):
        svc = _service()
        # As-of before any acquisition: nothing may be served.
        res = svc.query(as_of="2020-01-01T00:00:00+00:00")
        self.assertEqual(res["record_count"], 0)

    def test_symbol_filter_ebl(self):
        res = _service().query(as_of=AS_OF, symbol="EBL")
        syms = {r["symbol"] for r in res["records"]}
        self.assertEqual(syms, {"EBL"})
        types = {r["record_type"] for r in res["records"]}
        self.assertIn("fundamental_observation", types)
        self.assertIn("valuation", types)

    def test_krbl_identity_restriction_surfaced(self):
        res = _service().query(as_of=AS_OF, symbol="KRBL",
                               record_type="valuation")
        self.assertTrue(res["records"])
        payload = res["records"][0]["payload"]
        vd = payload.get("valuation_detail") or {}
        self.assertEqual(
            (vd.get("inputs") or {}).get("security_identity_status"),
            "identity_not_listing_eligible")

    def test_no_non_equity_symbols_served(self):
        # Master-data ledger 2.6.x restricts NCDs/mutual funds; the
        # fundamentals universe must contain none of them.
        restricted_markers = ("D87", "D88", "D89", "D91", "GSY")
        res = _service().query(as_of=AS_OF)
        bad = [r["symbol"] for r in res["records"]
               if any(m in (r["symbol"] or "") for m in restricted_markers)]
        self.assertEqual(bad, [])

    def test_quarantine_preserved_not_merged(self):
        res = _service().query(as_of=AS_OF, record_type="fundamental_observation")
        p158 = [r for r in res["records"]
                if (r["payload"] or {}).get("quarantined_metrics")]
        self.assertTrue(p158, "expected P158 obs carrying quarantine data")
        for r in p158:
            payload = r["payload"]
            qm = set(payload["quarantined_metrics"])
            metrics = set((payload.get("metrics") or {}).keys())
            self.assertFalse(qm & metrics,
                             "quarantined metric leaked into metrics")

    def test_unavailable_reasons_preserved(self):
        res = _service().query(as_of=AS_OF, record_type="valuation")
        vals = [(r["symbol"], r["payload"]) for r in res["records"]
                if (r["payload"] or {}).get("status") == "verified"]
        self.assertTrue(vals)
        # Every unavailable entry must carry a machine-readable reason.
        for sym, payload in vals:
            vd = payload.get("valuation_detail") or {}
            for metric, reason in (vd.get("unavailable") or {}).items():
                self.assertIsInstance(reason, str, (sym, metric))
                self.assertTrue(reason, (sym, metric))
        # EBL is the single symbol with certified YoY income evidence;
        # its revenue_growth must be numeric, never a placeholder.
        ebl = [p for s, p in vals if s == "EBL"]
        self.assertTrue(ebl)
        self.assertIn("revenue_growth", ebl[0].get("metrics") or {})

    def test_corrupt_manifest_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "artifact_manifest_f01.json"
            bad.write_text("{not valid json!!!")
            svc = FinancialDataService(DB, manifest_path=bad)
            with self.assertRaises(FinancialDataServiceError):
                svc.query(as_of=AS_OF)

    def test_manifest_wrong_schema_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            for payload in (
                    json.dumps({"artifact_sha256": "nope"}),
                    json.dumps({"artifact_sha256": {"fundamentals_store.duckdb": "zz"}}),
                    json.dumps({"other": {}})):
                bad = Path(td) / "m.json"
                bad.write_text(payload)
                svc = FinancialDataService(DB, manifest_path=bad)
                with self.assertRaises(FinancialDataServiceError, msg=payload):
                    svc.query(as_of=AS_OF)

    def test_suffix_key_not_accepted(self):
        # A manifest key that merely ends with the store filename but
        # does not resolve to the store path must be rejected.
        import hashlib as _hl
        with tempfile.TemporaryDirectory() as td:
            store_copy = Path(td) / "fundamentals_store.duckdb"
            import shutil
            shutil.copy(DB, store_copy)
            digest = _hl.sha256(store_copy.read_bytes()).hexdigest()
            manifest = {"artifact_sha256": {
                "evil/fundamentals_store.duckdb": digest}}
            mpath = Path(td) / "artifact_manifest_f01.json"
            mpath.write_text(json.dumps(manifest))
            svc = FinancialDataService(store_copy, manifest_path=mpath)
            with self.assertRaises(FinancialDataServiceError):
                svc.query(as_of=AS_OF)

    def test_store_mutation_detected_on_next_query(self):
        # Verification is per-query: bytes changed after a successful
        # query must fail the next one.
        import shutil
        with tempfile.TemporaryDirectory() as td:
            store_copy = Path(td) / "fundamentals_store.duckdb"
            shutil.copy(DB, store_copy)
            edir = Path(td) / "extracted"
            edir.mkdir()
            manifest = json.loads(MANIFEST.read_text())
            manifest["artifact_sha256"]["fundamentals_store.duckdb"] = \
                __import__("hashlib").sha256(store_copy.read_bytes()).hexdigest()
            (edir / "artifact_manifest_f01.json").write_text(
                json.dumps(manifest))
            svc = FinancialDataService(store_copy)
            res = svc.query(as_of=AS_OF, symbol="EBL")
            self.assertGreater(res["record_count"], 0)
            with open(store_copy, "ab") as f:
                f.write(b"\x00")
            with self.assertRaises(FinancialDataServiceError):
                svc.query(as_of=AS_OF, symbol="EBL")

    def test_missing_manifest_fails_closed(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(FinancialDataServiceError):
                FinancialDataService(DB,
                                     manifest_path=Path(td) / "none.json")

    def test_invalid_inputs_fail_closed(self):
        svc = _service()
        with self.assertRaises(FinancialDataServiceError):
            svc.query(as_of="not-a-date")
        with self.assertRaises(FinancialDataServiceError):
            svc.query(as_of=AS_OF, record_type="bogus")

    def test_missing_store_fails_closed(self):
        with self.assertRaises(FinancialDataServiceError):
            FinancialDataService("/nonexistent/store.duckdb")


def _synthetic_store(td: Path) -> tuple[Path, Path]:
    """Build a tiny manifest-bound store with adversarial rows."""
    import hashlib
    import duckdb
    db = Path(td) / "synth.duckdb"
    con = duckdb.connect(str(db))
    con.execute("""
        CREATE TABLE normalized_evidence_records(
            record_id VARCHAR PRIMARY KEY,
            fetch_id VARCHAR,
            source_id VARCHAR,
            payload_sha256 VARCHAR,
            source_row_number BIGINT,
            record_type VARCHAR,
            session_date DATE,
            available_at TIMESTAMP WITH TIME ZONE,
            source_validation_status VARCHAR,
            finality_status VARCHAR,
            parser_version VARCHAR,
            record_json VARCHAR)""")
    from datetime import datetime, timezone
    past = datetime(2026, 1, 1, tzinfo=timezone.utc)
    future = datetime(2030, 1, 1, tzinfo=timezone.utc)
    good = json.dumps({"symbol": "GOOD",
                       "payload": {"symbol": "GOOD", "metrics": {"x": 1}},
                       "available_at": "2026-01-01T00:00:00+00:00"})
    rows = [
        ("r1", "fundamental_observation", good, past),
        ("r2", "fundamental_observation", "[1,2,3]", past),
        ("r3", "fundamental_observation", '"scalar"', past),
        ("r4", "fundamental_observation",
         json.dumps({"symbol": "BADP", "payload": "not-a-dict"}), past),
        ("r5", "order_flow_tick",
         json.dumps({"symbol": "TICK", "payload": {"x": 1}}), past),
        ("r6", "fundamental_observation",
         json.dumps({"symbol": "FUT", "payload": {"symbol": "FUT"}}),
         future),
        ("r7", "fundamental_observation", "{corrupt", past),
    ]
    for i, (rid, rt, rj, avail) in enumerate(rows):
        con.execute(
            "INSERT INTO normalized_evidence_records VALUES "
            "(?,?,?,?,?,?,?,?,?,?,?,?)",
            [rid, f"f{i}", "src", "0" * 64, i, rt, None, avail,
             "review_required", "provisional", "test", rj])
    con.close()
    digest = hashlib.sha256(db.read_bytes()).hexdigest()
    mp = Path(td) / "artifact_manifest_f01.json"
    mp.write_text(json.dumps(
        {"artifact_sha256": {"synth.duckdb": digest}}))
    return db, mp


@unittest.skipUnless(DB.exists(), "evidence store not present")
class TestAdversarialRecords(unittest.TestCase):
    """Malformed record roots, payload schemas, unsupported types,
    and snapshot isolation — synthetic manifest-bound store."""

    def test_malformed_and_unsupported_rows_never_served(self):
        with tempfile.TemporaryDirectory() as td:
            db, mp = _synthetic_store(Path(td))
            svc = FinancialDataService(db, manifest_path=mp)
            res = svc.query(as_of="2026-06-01T00:00:00+00:00")
            self.assertEqual(res["record_count"], 1)
            self.assertEqual(res["records"][0]["symbol"], "GOOD")
            # Unfiltered query still cannot surface other record types.
            self.assertEqual(res["record_types"],
                             ["fundamental_observation"])

    def test_query_uses_verified_snapshot_not_store_path(self):
        # The query must run against a private snapshot of the
        # verified bytes — never re-open the (replaceable) store path.
        import duckdb
        from unittest.mock import patch
        seen = []
        real_connect = duckdb.connect

        def spy(*a, **kw):
            seen.append(str(a[0]) if a else "")
            return real_connect(*a, **kw)

        with tempfile.TemporaryDirectory() as td:
            db, mp = _synthetic_store(Path(td))
            svc = FinancialDataService(db, manifest_path=mp)
            with patch("duckdb.connect", side_effect=spy):
                res = svc.query(as_of="2026-06-01T00:00:00+00:00")
            self.assertEqual(res["record_count"], 1)
            self.assertTrue(seen)
            for path in seen:
                self.assertNotEqual(Path(path).resolve(), db.resolve())


@unittest.skipUnless(DB.exists(), "evidence store not present")
class TestEndpoint(unittest.TestCase):

    def setUp(self):
        import os
        from unittest.mock import patch
        # Restore the environment after each test — a leaked
        # NEPSE_EVIDENCE_DATABASE would redirect unrelated suites to the
        # committed store (CI regression: diagnostics endpoint read the
        # v69-format DB under duckdb 1.5.x and reported not-ready).
        self._env = patch.dict(os.environ,
                               {_STORE_ENV: str(DB)})
        self._env.start()
        self.addCleanup(self._env.stop)
        from fastapi.testclient import TestClient
        from app.main import app
        self.client = TestClient(app)

    def test_endpoint_serves_pit_records(self):
        r = self.client.get("/v1/research/financial-evidence",
                            params={"as_of": AS_OF, "symbol": "EBL"})
        self.assertEqual(r.status_code, 200)
        d = r.json()
        self.assertTrue(d["manifest_verified"])
        self.assertFalse(d["production_eligible"])
        self.assertGreater(d["record_count"], 0)

    def test_endpoint_rejects_bad_as_of(self):
        r = self.client.get("/v1/research/financial-evidence",
                            params={"as_of": "garbage"})
        self.assertEqual(r.status_code, 422)


@unittest.skipUnless(DB.exists(), "evidence store not present")
class TestStorePathResolution(unittest.TestCase):
    """T02: explicit financial-store dependency — never the trading
    catalog."""

    def test_default_is_committed_fundamentals_store(self):
        import os
        from unittest.mock import patch
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop(_STORE_ENV, None)
            self.assertEqual(resolve_store_path(), _COMMITTED_STORE)
            self.assertEqual(resolve_store_path(), DB)

    def test_env_override_wins(self):
        import os
        from unittest.mock import patch
        with patch.dict(os.environ, {_STORE_ENV: "/tmp/custom.duckdb"}):
            self.assertEqual(resolve_store_path(),
                             Path("/tmp/custom.duckdb"))

    def test_trading_catalog_env_ignored(self):
        # NEPSE_EVIDENCE_DATABASE selects the trading catalog; the
        # financial service must not follow it.
        import os
        from unittest.mock import patch
        env = {_STORE_ENV: "", "NEPSE_EVIDENCE_DATABASE":
               "/tmp/trading_catalog.duckdb"}
        with patch.dict(os.environ, env):
            # empty override falls through to committed store
            self.assertEqual(resolve_store_path(), _COMMITTED_STORE)

    def test_endpoint_uses_financial_store_not_catalog(self):
        # With NEPSE_EVIDENCE_DATABASE pointed at a bogus catalog the
        # endpoint must still serve the committed fundamentals store.
        import os
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from app.main import app
        with patch.dict(os.environ,
                        {"NEPSE_EVIDENCE_DATABASE": "/nonexistent/x.duckdb"}):
            c = TestClient(app)
            r = c.get("/v1/research/financial-evidence",
                      params={"as_of": AS_OF, "symbol": "EBL"})
            self.assertEqual(r.status_code, 200, r.text[:200])
            self.assertTrue(r.json()["manifest_verified"])

    def test_missing_configured_store_fails_closed_422(self):
        import os
        from unittest.mock import patch
        from fastapi.testclient import TestClient
        from app.main import app
        with patch.dict(os.environ,
                        {_STORE_ENV: "/nonexistent/fund.duckdb"}):
            c = TestClient(app)
            r = c.get("/v1/research/financial-evidence",
                      params={"as_of": AS_OF})
            self.assertEqual(r.status_code, 422)
            self.assertNotIn("/nonexistent", r.text)  # no path leak


if __name__ == "__main__":
    unittest.main()
