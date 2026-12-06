"""Generation readback receipts are proven against real disposable DuckDB bytes.

These tests are synthetic and research-only; no source admission or live data.
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import storage
from app.database import connect


class TypedPersistenceReceiptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = str(Path(self.tmp.name) / "receipt.duckdb")
        self.env = patch.dict(os.environ, {"NEPSE_API_DATABASE": self.db})
        self.env.start()
        self.addCleanup(self.env.stop)

    def loaded(self, **overrides):
        result = {
            "status": "LOADED",
            "bars": [{
                "symbol": "AAA", "security_id": "123",
                "date": "2026-12-04", "open": "100.00",
                "high": "105.00", "low": "99.00",
                "close": "103.00", "volume": "1000",
                "evidence_id": "synthetic", "available_at": "2026-12-04T11:00:00Z",
            }],
            "symbols": ["AAA"], "bundle_id": "bundle-test",
            "dataset_sha256": "a" * 64,
            "verdict": {"release_id": "rel-test",
                        "generation_id": "gen-test",
                        "bundle_id": "bundle-test"},
        }
        result.update(overrides)
        return result

    def assert_receipt(self, output, status):
        self.assertEqual(output["status"], status)
        self.assertIs(output["typed_readback_verified"], True)
        self.assertEqual(output["readback_release_id"], "rel-test")
        self.assertEqual(output["readback_generation_id"], "gen-test")
        self.assertEqual(output["readback_bundle_id"], "bundle-test")
        self.assertIs(type(output["readback_count"]), int)
        self.assertEqual(output["readback_count"], 1)
        self.assertEqual(output["readback_payload_sha256"], "a" * 64)
        self.assertEqual(output["readback_source_dataset_sha256"], "a" * 64)

    def test_new_import_receipt_and_idempotent_replay(self):
        first = storage.persist_generation(self.loaded())
        self.assert_receipt(first, "imported")
        self.assertEqual(first["admitted_records"], 0)
        self.assertFalse(first["production_promotion_allowed"])
        second = storage.persist_generation(self.loaded())
        self.assert_receipt(second, "already_imported")
        self.assertTrue(second["idempotent"])
        with connect() as con:
            self.assertEqual(con.execute(
                "SELECT COUNT(*) FROM gen_historical_ohlcv").fetchone()[0], 1)
            self.assertEqual(con.execute(
                "SELECT COUNT(*) FROM generation_imports").fetchone()[0], 1)

    def test_changed_payload_replay_rejected_without_new_rows(self):
        self.assert_receipt(storage.persist_generation(self.loaded()), "imported")
        other = self.loaded()
        other["bars"][0]["close"] = "104.00"
        rejected = storage.persist_generation(other)
        self.assertEqual(rejected["status"], "rejected")
        self.assertIn("generation_payload_conflict", rejected["reasons"])
        with connect() as con:
            self.assertEqual(con.execute(
                "SELECT close FROM gen_historical_ohlcv").fetchone()[0], 103)

    def test_tampered_existing_row_rejects_retry(self):
        self.assert_receipt(storage.persist_generation(self.loaded()), "imported")
        with connect() as con:
            con.execute("UPDATE gen_historical_ohlcv SET close=104 "
                        "WHERE generation_id='gen-test'")
        replay = storage.persist_generation(self.loaded())
        self.assertEqual(replay["status"], "rejected")
        self.assertIn("typed_readback_mismatch", replay["reasons"])

    def test_research_activation_requires_still_valid_proof(self):
        self.assert_receipt(storage.persist_generation(self.loaded()), "imported")
        good = storage.activate_generation(
            "rel-test", "gen-test", decision_cutoff="2026-12-05T00:00:00Z")
        self.assertEqual(good["status"], "activated", good)
        self.assertEqual(storage.get_generation_data("gen-test")["status"], "ok")

        # Tampering after activation must not be served from the cache.
        with connect() as con:
            con.execute("UPDATE gen_historical_ohlcv SET close = 104 "
                        "WHERE generation_id = 'gen-test'")
        blocked = storage.get_generation_data("gen-test")
        self.assertEqual(blocked["status"], "blocked")
        self.assertEqual(blocked["reason"],
                         "typed_verification_receipt_mismatch")
        self.assertNotIn("gen-test", storage.GENERATION_DATA)
        retry = storage.activate_generation(
            "rel-test", "gen-test", decision_cutoff="2026-12-05T00:00:00Z")
        self.assertEqual(retry["status"], "blocked")

    def test_legacy_generation_without_proof_remains_auditable_but_blocked(self):
        self.assert_receipt(storage.persist_generation(self.loaded()), "imported")
        with connect() as con:
            con.execute("DELETE FROM gen_import_verification "
                        "WHERE generation_id = 'gen-test'")
        old = storage.persist_generation(self.loaded())
        self.assertEqual(old["status"], "rejected")
        self.assertIn("legacy_generation_requires_reconciliation",
                      old["reasons"])
        blocked = storage.activate_generation(
            "rel-test", "gen-test", decision_cutoff="2026-12-05T00:00:00Z")
        self.assertEqual(blocked["status"], "blocked")
        self.assertEqual(blocked["reason"],
                         "unverified_import_requires_reconciliation")
        with connect() as con:
            self.assertEqual(con.execute(
                "SELECT COUNT(*) FROM gen_historical_ohlcv").fetchone()[0], 1)
            self.assertEqual(con.execute(
                "SELECT COUNT(*) FROM generation_imports").fetchone()[0], 1)

    def test_wrong_release_cannot_activate_verified_generation(self):
        self.assert_receipt(storage.persist_generation(self.loaded()), "imported")
        res = storage.activate_generation(
            "different-release", "gen-test",
            decision_cutoff="2026-12-05T00:00:00Z")
        self.assertEqual(res["status"], "blocked")

    def test_missing_or_non_dict_verdict_fails_without_writes(self):
        for bad in ([], "bad", {"unexpected": "identity"}):
            with self.subTest(verdict=bad):
                self.assertEqual(storage.persist_generation(
                    self.loaded(verdict=bad))["status"], "rejected")
        with connect() as con:
            self.assertEqual(con.execute(
                "SELECT COUNT(*) FROM generation_state").fetchone()[0], 0)

    def test_subcent_price_and_duplicate_key_rejected(self):
        altered = self.loaded()
        altered["bars"][0]["close"] = "103.001"
        self.assertEqual(storage.persist_generation(altered)["status"], "rejected")
        duplicated = self.loaded()
        duplicated["bars"].append(dict(duplicated["bars"][0]))
        self.assertEqual(storage.persist_generation(duplicated)["status"], "rejected")

    def test_non_loaded_data_never_opens_typed_schema(self):
        rejected = storage.persist_generation({"status": "BLOCKED", "bars": []})
        self.assertEqual(rejected["status"], "rejected")
        with connect() as con:
            tables = {r[0] for r in con.execute(
                "SELECT table_name FROM information_schema.tables").fetchall()}
        self.assertNotIn("gen_historical_ohlcv", tables)


if __name__ == "__main__":
    unittest.main()
