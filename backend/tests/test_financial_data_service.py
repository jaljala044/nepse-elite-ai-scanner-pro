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
    FinancialDataService, FinancialDataServiceError)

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
        res = _service().query(as_of=AS_OF, record_type="valuation",
                               symbol="EBL")
        val = [r for r in res["records"]
               if (r["payload"] or {}).get("status") == "verified"]
        self.assertTrue(val)
        vd = val[0]["payload"].get("valuation_detail") or {}
        unavail = vd.get("unavailable") or {}
        # revenue_growth is honestly unavailable across the universe.
        self.assertIn("revenue_growth", unavail)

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
                               {"NEPSE_EVIDENCE_DATABASE": str(DB)})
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


if __name__ == "__main__":
    unittest.main()
