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
        self.addCleanup(storage._evict_generation_caches, "gen-test")
        self.addCleanup(storage._evict_generation_caches, "gen-other")

    def loaded(self, **overrides):
        result = {
            "status": "LOADED",
            "bars": [{
                "symbol": "AAA", "security_id": "123",
                "date": "2026-12-04", "open": "100.00",
                "high": "105.00", "low": "99.00",
                "close": "103.00", "volume": "1000",
                "evidence_id": "synthetic", "available_at": "2026-12-04T12:30:00Z",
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

    def test_rollback_before_first_activation_does_not_poison_import(self):
        self.assertEqual(storage.persist_generation(self.loaded())["status"],
                         "imported")
        result = storage.rollback_generation("rel-test", "gen-test")
        self.assertEqual(result["status"], "blocked", result)
        self.assertEqual(result["reason"], "generation_not_activated")
        with connect() as con:
            row = con.execute(
                "SELECT status FROM generation_state "
                "WHERE generation_id='gen-test'").fetchone()
        self.assertEqual(row, ("imported",))
        first = storage.activate_generation(
            "rel-test", "gen-test", decision_cutoff="2026-12-05T00:00:00Z")
        self.assertEqual(first["status"], "activated", first)
        self.assertEqual(storage.get_generation_data("gen-test")["status"], "ok")

    def test_cold_reload_cutoff_uses_utc_on_non_utc_db_connections(self):
        from app import database
        loaded = self.loaded()
        loaded["bars"] = [
            dict(loaded["bars"][0], date="2026-03-01", available_at="2026-03-01T12:30:00Z"),
            dict(loaded["bars"][0], date="2026-03-02", available_at="2026-03-02T12:30:00Z"),
        ]
        self.assertEqual(storage.persist_generation(loaded)["status"],
                         "imported")
        activated = storage.activate_generation(
            "rel-test", "gen-test",
            decision_cutoff="2026-03-01T23:30:00Z")
        self.assertEqual(activated["status"], "activated", activated)
        storage.GENERATION_DATA.pop("gen-test", None)

        original_connect = database.connect
        def non_utc_connect():
            con = original_connect()
            con.execute("SET TimeZone='Asia/Kathmandu'")
            return con

        with patch.object(database, "connect", side_effect=non_utc_connect):
            result = storage.get_generation_data("gen-test", "AAA")
        self.assertEqual(result["status"], "ok", result)
        self.assertEqual([str(x["date"]) for x in result["rows"]],
                         ["2026-03-01"])

    def test_cutoff_survives_eviction_restart_and_reactivation(self):
        loaded = self.loaded()
        earlier = dict(loaded["bars"][0], date="2026-02-15", available_at="2026-02-15T12:30:00Z")
        later = dict(loaded["bars"][0], date="2026-06-01", available_at="2026-06-01T12:30:00Z")
        loaded["bars"] = [earlier, later]
        self.assertEqual(storage.persist_generation(loaded)["status"], "imported")
        first = storage.activate_generation(
            "rel-test", "gen-test", decision_cutoff="2026-03-01T00:00:00Z")
        self.assertEqual(first["status"], "activated", first)
        self.assertEqual(first["pit_withheld_rows"], 1)
        expected = ["2026-02-15"]

        def visible():
            result = storage.get_generation_data("gen-test", "AAA")
            self.assertEqual(result["status"], "ok", result)
            return [str(x["date"]) for x in result["rows"]]

        self.assertEqual(visible(), expected)
        storage.GENERATION_DATA.pop("gen-test", None)
        self.assertEqual(visible(), expected)
        with connect() as con:
            cutoff = con.execute(
                "SELECT decision_cutoff_utc FROM gen_activation_cutoff "
                "WHERE generation_id = 'gen-test'").fetchone()
            self.assertIsNotNone(cutoff)
            self.assertEqual(cutoff[0].date().isoformat(), "2026-03-01")

        # A new interpreter (with an empty in-memory cache) must also obey
        # the persisted boundary, not reconstruct an unbounded cache.
        import subprocess
        import sys
        command = (
            "from app import storage; "
            "r=storage.get_generation_data('gen-test','AAA'); "
            "assert r['status']=='ok', r; "
            "assert [str(x['date']) for x in r['rows']]==['2026-02-15'], r"
        )
        process = subprocess.run(
            [sys.executable, "-c", command], cwd=str(Path(__file__).resolve().parents[1]),
            env={**os.environ, "NEPSE_API_DATABASE": self.db},
            capture_output=True, text=True, check=False)
        self.assertEqual(process.returncode, 0, process.stderr)

        same = storage.activate_generation(
            "rel-test", "gen-test", decision_cutoff="2026-03-01T00:00:00+00:00")
        self.assertEqual(same["status"], "already_activated", same)
        widening = storage.activate_generation(
            "rel-test", "gen-test", decision_cutoff="2026-07-01T00:00:00Z")
        self.assertEqual(widening["status"], "blocked", widening)
        self.assertEqual(widening["reason"], "decision_cutoff_conflict")
        self.assertEqual(visible(), expected)

        rolled = storage.rollback_generation("rel-test", "gen-test")
        self.assertEqual(rolled["status"], "rolled_back", rolled)
        self.assertEqual(storage.get_generation_data("gen-test")["status"],
                         "not_activated")
        replay = storage.activate_generation(
            "rel-test", "gen-test", decision_cutoff="2026-03-01T00:00:00Z")
        self.assertEqual(replay["status"], "activated", replay)
        self.assertEqual(visible(), expected)

    def test_proof_refusal_and_recovery_cannot_widen_cutoff(self):
        loaded = self.loaded()
        loaded["bars"] = [
            dict(loaded["bars"][0], date="2026-02-15", available_at="2026-02-15T12:30:00Z"),
            dict(loaded["bars"][0], date="2026-06-01", available_at="2026-06-01T12:30:00Z"),
        ]
        self.assertEqual(storage.persist_generation(loaded)["status"], "imported")
        self.assertEqual(storage.activate_generation(
            "rel-test", "gen-test", decision_cutoff="2026-03-01T00:00:00Z"
        )["status"], "activated")

        with connect() as con:
            con.execute("UPDATE gen_historical_ohlcv SET close=104.00 "
                        "WHERE generation_id='gen-test' AND trading_date='2026-06-01'")
        blocked = storage.get_generation_data("gen-test", "AAA")
        self.assertEqual(blocked["status"], "blocked", blocked)
        self.assertNotIn("gen-test", storage.GENERATION_DATA)

        # Restoring original typed bytes must not restore unfiltered rows.
        with connect() as con:
            con.execute("UPDATE gen_historical_ohlcv SET close=103.00 "
                        "WHERE generation_id='gen-test' AND trading_date='2026-06-01'")
        recovered = storage.get_generation_data("gen-test", "AAA")
        self.assertEqual(recovered["status"], "ok", recovered)
        self.assertEqual([str(x["date"]) for x in recovered["rows"]],
                         ["2026-02-15"])
        with connect() as con:
            proof = con.execute(
                "SELECT decision_cutoff_utc FROM gen_activation_cutoff "
                "WHERE generation_id='gen-test'").fetchone()
        self.assertEqual(proof[0].date().isoformat(), "2026-03-01")


    def test_late_publication_excluded_across_restart_and_rollback(self):
        import subprocess
        import sys
        loaded = self.loaded()
        base = loaded["bars"][0]
        loaded["bars"] = [
            dict(base, date="2026-02-15", available_at="2026-02-15T12:30:00Z"),
            dict(base, date="2026-02-16", available_at="2026-03-01T00:00:01Z"),
            dict(base, date="2026-02-17", available_at="2026-03-01T05:45:00+05:45"),
        ]
        self.assertEqual(storage.persist_generation(loaded)["status"], "imported")
        cutoff = "2026-03-01T00:00:00Z"
        expected = ["2026-02-15", "2026-02-17"]
        def assert_visible():
            result = storage.get_generation_data("gen-test", "AAA")
            self.assertEqual(result["status"], "ok", result)
            self.assertEqual([str(row["date"]) for row in result["rows"]], expected)
        result = storage.activate_generation("rel-test", "gen-test", decision_cutoff=cutoff)
        self.assertEqual(result["status"], "activated", result)
        self.assertEqual(result["pit_withheld_rows"], 1)
        assert_visible()
        storage._evict_generation_caches("gen-test")
        assert_visible()
        command = (
            "from app import storage; "
            "r=storage.get_generation_data('gen-test','AAA'); "
            "assert r['status']=='ok', r; "
            "assert [str(x['date']) for x in r['rows']]==['2026-02-15','2026-02-17'], r"
        )
        process = subprocess.run(
            [sys.executable, "-c", command],
            cwd=str(Path(__file__).resolve().parents[1]),
            env={**os.environ, "NEPSE_API_DATABASE": self.db},
            capture_output=True, text=True, timeout=120)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(storage.rollback_generation("rel-test", "gen-test")["status"],
                         "rolled_back")
        self.assertEqual(storage.get_generation_data("gen-test")["status"], "not_activated")
        result = storage.activate_generation("rel-test", "gen-test",
                                             decision_cutoff="2026-03-02T00:00:00Z")
        self.assertEqual(result["status"], "blocked", result)
        result = storage.activate_generation("rel-test", "gen-test", decision_cutoff=cutoff)
        self.assertEqual(result["status"], "activated", result)
        assert_visible()


    def test_other_generation_reads_continue_during_typed_scan(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event

        original = self.loaded()
        other = self.loaded()
        other["verdict"] = dict(other["verdict"], generation_id="gen-other")
        self.assertEqual(storage.persist_generation(original)["status"], "imported")
        self.assertEqual(storage.persist_generation(other)["status"], "imported")
        for gen_id in ("gen-test", "gen-other"):
            result = storage.activate_generation(
                "rel-test", gen_id, decision_cutoff="2026-12-05T00:00:00Z")
            self.assertEqual(result["status"], "activated", result)

        entered = Event()
        resume = Event()
        original_guard = storage._research_activation_guard

        def slow_guard(con, release_id, generation_id):
            if generation_id == "gen-test":
                entered.set()
                if not resume.wait(8):
                    raise AssertionError("synthetic guard was not released")
            return original_guard(con, release_id, generation_id)

        with patch.object(storage, "_research_activation_guard",
                          side_effect=slow_guard):
            # Force both generations onto the slow verification path so the
            # patched guard is actually entered (activation seeds the
            # fingerprint cache; reads with a matching fingerprint skip it).
            storage.GENERATION_VERIFIED.pop("gen-test", None)
            storage.GENERATION_VERIFIED.pop("gen-other", None)
            with ThreadPoolExecutor(max_workers=2) as pool:
                slow = pool.submit(storage.get_generation_data, "gen-test", "AAA")
                try:
                    self.assertTrue(entered.wait(4), "first scan not entered")
                    independent = pool.submit(
                        storage.get_generation_data, "gen-other", "AAA")
                    # Must complete while gen-test's scan is still suspended.
                    b = independent.result(timeout=3)
                    self.assertEqual(b["status"], "ok", b)
                    self.assertFalse(resume.is_set())
                finally:
                    resume.set()
                a = slow.result(timeout=12)
                self.assertEqual(a["status"], "ok", a)

    def test_legacy_activation_without_cutoff_receipt_fails_closed(self):
        self.assertEqual(storage.persist_generation(self.loaded())["status"], "imported")
        with connect() as con:
            con.execute("UPDATE generation_state SET status='activated' "
                        "WHERE generation_id='gen-test'")
        blocked = storage.get_generation_data("gen-test", "AAA")
        self.assertEqual(blocked["status"], "blocked")
        self.assertEqual(blocked["reason"], "legacy_activation_cutoff_unverified")
        retry = storage.activate_generation(
            "rel-test", "gen-test", decision_cutoff="2026-12-05T00:00:00Z")
        self.assertEqual(retry["status"], "blocked")
        self.assertEqual(retry["reason"], "legacy_activation_cutoff_unverified")
        with connect() as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM gen_historical_ohlcv")
                             .fetchone()[0], 1)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM gen_import_verification")
                             .fetchone()[0], 1)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM gen_activation_cutoff")
                             .fetchone()[0], 0)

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
