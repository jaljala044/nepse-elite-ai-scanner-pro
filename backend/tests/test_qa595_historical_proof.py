"""QA-595 historical route must never bypass generation typed-read proof.

Tests use a disposable DuckDB and synthetic, explicitly research-only bars.
No canonical source admission or production authorization is asserted.
"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import historical_reader, storage
from app.database import connect
from app.main import app


class HistoricalResearchProofTests(unittest.TestCase):
    GEN = "qa595-history-proof"
    REL = "rel-2026-12-04a"
    CUT = "2026-12-05T00:00:00Z"
    HIST = "/v1/research/historical/NABIL"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        db = str(Path(self.tmp.name) / "history.duckdb")
        self.env = patch.dict(os.environ, {
            "NEPSE_API_DATABASE": db,
            "NEPSE_PROXY_SECRET": "s" * 40,
        })
        self.env.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(storage._evict_generation_caches, self.GEN)
        self.client = TestClient(app)
        self.auth = {"x-nepse-proxy-secret": "s" * 40,
                     "x-nepse-subject": "qa595-reviewer"}
        loaded = {
            "status": "LOADED",
            "bars": [{
                "symbol": "NABIL", "security_id": "131",
                "date": "2024-01-02",
                "open": "100.00", "high": "110.00", "low": "90.00",
                "close": "105.00", "volume": "1000",
                "evidence_id": "synthetic-proof",
                "available_at": "2024-01-03T00:00:00Z",
            }],
            "symbols": ["NABIL"], "bundle_id": "qa595-proof",
            "dataset_sha256": "a" * 64,
            "verdict": {"release_id": self.REL,
                        "generation_id": self.GEN,
                        "bundle_id": "qa595-proof"},
        }
        persisted = storage.persist_generation(loaded)
        self.assertEqual(persisted["status"], "imported", persisted)

    def activate(self):
        result = storage.activate_generation(
            self.REL, self.GEN, decision_cutoff=self.CUT)
        self.assertEqual(result["status"], "activated", result)

    def read(self, cutoff="2024-12-31", release=None):
        return self.client.get(
            self.HIST,
            params={"decision_cutoff": cutoff, "generation_id": self.GEN,
                    "release_id": release or self.REL},
            headers=self.auth)

    def test_verified_active_generation_retrievable_with_pit(self):
        self.activate()
        rows, err, _cutoff = historical_reader._generation_rows(
            "NABIL", "131", self.GEN, self.REL, "2024-12-31")
        self.assertIsNone(err, err)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["security_id"], "131")
        self.assertEqual(rows[0]["available_at"], "2024-01-03T00:00:00Z")
        self.assertEqual(rows[0]["close"], "105.00")
        response = self.read()
        self.assertEqual(response.status_code, 200, response.text)
        result = response.json()
        self.assertTrue(result["generation_scoped"])
        self.assertEqual(result["row_count"], 1)
        self.assertEqual(result["rows"][0]["close"], "105.00")
        self.assertFalse(result["certified"])
        self.assertEqual(result["admitted_records"], 0)

    def test_generation_requires_identity_from_verified_master(self):
        self.activate()
        calendar, _master = historical_reader._verified_calendar_master()
        with patch.object(historical_reader, "_verified_calendar_master",
                          return_value=(calendar, {})):
            for supplied_id in (None, "131"):
                with self.subTest(supplied_id=supplied_id):
                    out = historical_reader.read_daily(
                        "NABIL", security_id=supplied_id, generation_id=self.GEN,
                        release_id=self.REL, decision_cutoff="2024-12-31")
                    self.assertEqual(out["status"], "UNAVAILABLE")
                    self.assertEqual(out["reasons"], ["security_identity_unverified"])
                    self.assertEqual(out["rows"], [])

    def test_typed_generation_lookup_rejects_blank_identity(self):
        rows, reason, cutoff = historical_reader._generation_rows(
            "NABIL", "", self.GEN, self.REL, "2024-12-31")
        self.assertEqual((rows, reason, cutoff),
                         ([], "security_identity_unverified", None))

    def test_missing_or_tampered_receipt_refuses_history(self):
        self.activate()
        with connect() as con:
            con.execute("DELETE FROM gen_import_verification "
                        "WHERE generation_id = ?", [self.GEN])
        out = self.read()
        self.assertEqual(out.status_code, 404, out.text)
        self.assertEqual(out.json()["rows"], [])
        self.assertIn("unverified_import_requires_reconciliation",
                      out.json()["reasons"])

    def test_tampered_typed_row_refuses_history(self):
        self.activate()
        with connect() as con:
            con.execute("UPDATE gen_historical_ohlcv SET close = 104.00 "
                        "WHERE generation_id = ?", [self.GEN])
        out = self.read()
        self.assertEqual(out.status_code, 404, out.text)
        self.assertEqual(out.json()["rows"], [])
        self.assertIn("typed_verification_receipt_mismatch",
                      out.json()["reasons"])

    def test_imported_but_not_active_generation_refused(self):
        out = self.read()
        self.assertEqual(out.status_code, 404, out.text)
        self.assertEqual(out.json()["rows"], [])
        self.assertIn("generation_not_activated", out.json()["reasons"])

    def test_cutoff_cannot_exceed_persisted_activation(self):
        self.activate()
        out = self.read("2026-12-06T00:00:00Z")
        self.assertEqual(out.status_code, 404, out.text)
        self.assertIn("decision_cutoff_exceeds_activation",
                      out.json()["reasons"])
        self.assertEqual(out.json()["rows"], [])

    def test_rollback_revokes_historical_read(self):
        self.activate()
        rollback = storage.rollback_generation(self.REL, self.GEN)
        self.assertEqual(rollback["status"], "rolled_back")
        out = self.read()
        self.assertEqual(out.status_code, 404)
        self.assertIn("generation_not_activated",
                      out.json()["reasons"])

    def test_wrong_release_remains_blocked(self):
        self.activate()
        out = self.read(release="wrong-release")
        self.assertEqual(out.status_code, 404)
        self.assertEqual(out.json()["rows"], [])
        self.assertIn("release_generation_mismatch",
                      out.json()["reasons"])

    def test_no_proxy_principal_returns_401(self):
        self.activate()
        out = self.client.get(
            self.HIST, params={"decision_cutoff": "2024-12-31",
                               "generation_id": self.GEN,
                               "release_id": self.REL})
        self.assertEqual(out.status_code, 401)


if __name__ == "__main__":
    unittest.main()
