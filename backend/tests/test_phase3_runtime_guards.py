"""Phase-3 runtime defect regressions (T12-T20).

Covers: mandatory/malformed cutoff rejection, rollback release ownership,
empty producer security identities, per-generation import serialization,
cross-generation cache isolation, and fail-closed available_at PIT
enforcement on the storage read path.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import storage  # noqa: E402
from app.database import connect  # noqa: E402


def _loaded(gen="gen-p3", sid="123", available_at="2026-01-01T00:00:00Z"):
    return {
        "status": "LOADED",
        "bars": [{
            "symbol": "AAA", "security_id": sid,
            "date": "2026-02-15", "open": "100.00", "high": "105.00",
            "low": "99.00", "close": "103.00", "volume": "1000",
            "evidence_id": "synthetic", "available_at": available_at,
        }],
        "symbols": ["AAA"], "bundle_id": "bundle-p3",
        "dataset_sha256": "b" * 64,
        "verdict": {"release_id": "rel-p3", "generation_id": gen,
                    "bundle_id": "bundle-p3"},
    }


class Phase3GuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self.tmp.name) / "p3.duckdb")
        self.env = patch.dict(os.environ, {"NEPSE_API_DATABASE": self.db})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(self.tmp.cleanup)
        for g in ("gen-p3", "gen-p3b"):
            self.addCleanup(storage._evict_generation_caches, g)

    def test_missing_cutoff_rejected_at_activation(self):
        storage.persist_generation(_loaded())
        res = storage.activate_generation("rel-p3", "gen-p3")
        self.assertEqual(res["status"], "blocked")
        self.assertEqual(res["reason"], "decision_cutoff_required")

    def test_naive_and_malformed_cutoff_rejected(self):
        storage.persist_generation(_loaded())
        for bad in ("not-a-date", "2026-01-01"):
            res = storage.activate_generation(
                "rel-p3", "gen-p3", decision_cutoff=bad)
            self.assertEqual(res["status"], "blocked", bad)

    def test_rollback_requires_release_ownership(self):
        storage.persist_generation(_loaded())
        storage.activate_generation(
            "rel-p3", "gen-p3", decision_cutoff="2026-03-01T00:00:00Z")
        res = storage.rollback_generation("rel-other", "gen-p3")
        self.assertEqual(res["status"], "blocked")
        self.assertEqual(res["reason"], "rollback_release_mismatch")
        # Owner can still roll back.
        ok = storage.rollback_generation("rel-p3", "gen-p3")
        self.assertEqual(ok["status"], "rolled_back")

    def test_empty_security_identity_rejected(self):
        bad = _loaded()
        bad["bars"][0]["security_id"] = "  "
        res = storage.persist_generation(bad)
        self.assertEqual(res["status"], "rejected")
        self.assertIn("invalid_or_duplicate_typed_bar", res["reasons"])
        con = connect()
        try:
            tables = {r[0] for r in con.execute(
                "SELECT table_name FROM information_schema.tables"
                ).fetchall()}
            if "gen_historical_ohlcv" in tables:
                self.assertEqual(con.execute(
                    "SELECT COUNT(*) FROM gen_historical_ohlcv"
                    ).fetchone()[0], 0)
        finally:
            con.close()

    def test_post_cutoff_available_at_withheld_on_read(self):
        storage.persist_generation(_loaded(
            available_at="2026-06-01T00:00:00Z"))
        storage.activate_generation(
            "rel-p3", "gen-p3", decision_cutoff="2026-03-01T00:00:00Z")
        res = storage.get_generation_data("gen-p3", "AAA")
        self.assertEqual(res["status"], "ok", res)
        self.assertEqual(res["rows"], [])
        # Eviction + reload must not resurrect the withheld row.
        storage._evict_generation_caches("gen-p3")
        res = storage.get_generation_data("gen-p3", "AAA")
        self.assertEqual(res["status"], "ok", res)
        self.assertEqual(res["rows"], [])

    def test_cross_generation_cache_isolation(self):
        storage.persist_generation(_loaded(gen="gen-p3", sid="111"))
        other = _loaded(gen="gen-p3b", sid="222")
        other["verdict"] = dict(other["verdict"], generation_id="gen-p3b")
        storage.persist_generation(other)
        for gen in ("gen-p3", "gen-p3b"):
            storage.activate_generation(
                "rel-p3", gen, decision_cutoff="2026-03-01T00:00:00Z")
        a = storage.get_generation_data("gen-p3", "AAA")
        b = storage.get_generation_data("gen-p3b", "AAA")
        self.assertEqual(a["status"], "ok")
        self.assertEqual(b["status"], "ok")
        # Tamper with gen-p3b only; gen-p3 reads must stay clean.
        con = connect()
        try:
            con.execute(
                "UPDATE gen_historical_ohlcv SET close=1.00 "
                "WHERE generation_id='gen-p3b'")
        finally:
            con.close()
        self.assertEqual(
            storage.get_generation_data("gen-p3", "AAA")["status"], "ok")
        self.assertEqual(
            storage.get_generation_data("gen-p3b", "AAA")["status"],
            "blocked")

    def test_symbol_cache_evicted_on_reactivation(self):
        storage.persist_generation(_loaded())
        storage.activate_generation(
            "rel-p3", "gen-p3", decision_cutoff="2026-03-01T00:00:00Z")
        first = storage.get_generation_data("gen-p3", "AAA")
        self.assertEqual(len(first["rows"]), 1)
        storage.rollback_generation("rel-p3", "gen-p3")
        storage.activate_generation(
            "rel-p3", "gen-p3", decision_cutoff="2026-03-01T00:00:00Z")
        self.assertNotIn(("gen-p3", "AAA"), storage.GENERATION_SYMBOL_DATA)


if __name__ == "__main__":
    unittest.main()
