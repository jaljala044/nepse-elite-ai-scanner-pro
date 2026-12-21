"""Synthetic release fixtures only; no real data or admission is created."""
import hashlib
import importlib.util
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock

SCRIPT = Path(__file__).resolve().parents[2] / "scripts/staging_release_refresh.py"
spec = importlib.util.spec_from_file_location("staging_refresh", SCRIPT)
refresh = importlib.util.module_from_spec(spec)
spec.loader.exec_module(refresh)


class RefreshTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "release.json"
        self.payload = self.root / "bars.csv"
        self.payload.write_text("symbol,date,open,high,low,close,volume\nTEST,2020-01-02,10,12,9,11,100\n")
        self.manifest = {"schema":"nepse-release-manifest/2","version":"test-only",
                         "generated_at":"2020-01-03T00:00:00Z","admission_state":"admitted",
                         "dataset_path":"bars.csv","dataset_sha256":refresh.digest(self.payload.read_bytes()),
                         "rows":[{"symbol":"TEST","date":"2020-01-02","admission_state":"admitted"}]}
        self.reviewed = {("TEST","2020-01-02"):{"canonical_promotion_allowed":True,
                         "open":10,"high":12,"low":9,"close":11,"volume":100}}
        self.assess = Mock(return_value=[])
        self.quarantine = Mock(return_value=False)
        self.now = datetime(2020,1,4,tzinfo=timezone.utc)

    def validate(self):
        self.path.write_text(json.dumps(self.manifest))
        sha = refresh.digest(self.path.read_bytes())
        return refresh.validate(self.path, sha, self.reviewed, self.assess, self.quarantine, self.now)

    def test_healthcheck_requires_independent_manifest_digest(self):
        healthcheck = SCRIPT.parents[1] / "scripts" / "staging_healthcheck.sh"
        source = healthcheck.read_text(encoding="utf-8")
        self.assertIn("RELEASE_MANIFEST_SHA256 is required", source)
        self.assertIn("--expected-manifest-sha256", source)
        self.assertIn('"$RELEASE_MANIFEST_SHA256"', source)
        self.assertIn('--dry-run --require-quarantine', source)

    def test_restore_preserves_forward_release_identity_sidecar(self):
        backup = SCRIPT.parents[1] / "scripts" / "staging_backup.sh"
        source = backup.read_text(encoding="utf-8")
        self.assertIn('/current/market.duckdb.release-receipts', source)
        self.assertIn('/recovery/market.duckdb.release-receipts', source)
        self.assertIn('cmp -s "$item" "$dst/$name"', source)
        self.assertIn('cp -a "$item" "$dst/"', source)

    def test_importer_is_packaged_in_research_image(self):
        dockerfile = SCRIPT.parents[1] / "Dockerfile.research"
        self.assertIn("COPY scripts/staging_release_refresh.py ./scripts/staging_release_refresh.py",
                      dockerfile.read_text(encoding="utf-8"))

    def test_different_release_versions_share_database_refresh_lock(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        entered, attempted = Event(), Event()
        with ThreadPoolExecutor(max_workers=1) as executor:
            def other_release():
                attempted.set()
                with refresh._database_refresh_lock(self.root):
                    entered.set()
            with refresh._database_refresh_lock(self.root):
                future = executor.submit(other_release)
                self.assertTrue(attempted.wait(2))
                self.assertFalse(entered.wait(0.1))
            future.result(timeout=2)
            self.assertTrue(entered.is_set())

    def test_valid_reviewed_payload(self):
        _, parsed = self.validate()
        self.assertEqual(parsed["TEST"][0]["volume"],100)

    def test_missing_dataset(self):
        del self.manifest["dataset_path"]
        with self.assertRaises(ValueError): self.validate()

    def test_tampered_dataset(self):
        self.payload.write_text("altered")
        with self.assertRaises(ValueError): self.validate()

    def test_missing_canonical_approval(self):
        self.reviewed.clear()
        with self.assertRaises(ValueError): self.validate()

    def test_incomplete_eligibility(self):
        self.assess.return_value = ["missing evidence"]
        with self.assertRaises(ValueError): self.validate()

    def test_quarantine(self):
        self.quarantine.return_value = True
        with self.assertRaises(ValueError): self.validate()

    def test_duplicate_manifest_key(self):
        self.manifest["rows"].append(dict(self.manifest["rows"][0]))
        with self.assertRaises(ValueError): self.validate()

    def test_value_mismatch_even_with_new_digest(self):
        self.payload.write_text(self.payload.read_text().replace(",100",",101"))
        self.manifest["dataset_sha256"] = refresh.digest(self.payload.read_bytes())
        with self.assertRaises(ValueError): self.validate()

    def test_manifest_digest_mismatch(self):
        self.validate()
        with self.assertRaises(ValueError):
            refresh.validate(self.path, "0"*64, self.reviewed, self.assess, self.quarantine, self.now)

    def test_no_marker_if_readback_fails(self):
        from unittest.mock import patch
        manifest, parsed = self.validate()
        con = Mock()
        con.execute.return_value.fetchone.return_value = None
        db_path = self.root / "no-marker.duckdb"
        with patch.dict("os.environ", {"NEPSE_API_DATABASE":str(db_path)}):
            with self.assertRaises(ValueError):
                refresh.apply_release(self.path, "a"*64, manifest, parsed,
                                      Mock(return_value={"batch_id":"release:" + "a"*64, "rows_accepted":1}), lambda:con, Mock())
        receipt = db_path.parent / (db_path.name + ".release-receipts") / (".last-applied-test-only-" + "a"*64 + ".json")
        self.assertFalse(receipt.exists())

    def test_real_duckdb_round_trip(self):
        from unittest.mock import patch
        from app import database
        manifest, parsed = self.validate()
        with patch.dict("os.environ", {"NEPSE_API_DATABASE":str(self.root / "test.duckdb")}), patch.object(database,"runtime_quarantine_keys",return_value=set()):
            report = refresh.apply_release(self.path, refresh.digest(self.path.read_bytes()), manifest, parsed,
                                            database.persist_reviewed_release, database.connect, database.load_state)
        self.assertEqual(report["status"],"readback_verified")
        self.assertEqual(report["rows"],1)
        self.assertEqual(report["sha256"], refresh.digest(self.path.read_bytes()))
        self.assertTrue(((self.root / "test.duckdb.release-receipts") / (".last-applied-test-only-" + report["sha256"] + ".json")).is_file())

    def test_committed_readback_failure_can_resume_without_duplicate_batch(self):
        from unittest.mock import patch
        from app import database
        manifest, parsed = self.validate()
        sha = refresh.digest(self.path.read_bytes())
        db_path = self.root / "retry.duckdb"
        with patch.dict("os.environ", {"NEPSE_API_DATABASE":str(db_path)}), patch.object(database,"runtime_quarantine_keys",return_value=set()):
            with self.assertRaises(ValueError):
                refresh.apply_release(self.path, sha, manifest, parsed,
                                      database.persist_reviewed_release, database.connect,
                                      lambda: ({}, []))
            self.assertFalse(((db_path.parent / (db_path.name + ".release-receipts")) / (".last-applied-test-only-" + sha + ".json")).exists())
            report = refresh.apply_release(self.path, sha, manifest, parsed,
                                           database.persist_reviewed_release, database.connect, database.load_state)
            self.assertEqual(report["batch_id"], "release:" + sha)
            con = database.connect()
            try:
                self.assertEqual(con.execute("SELECT count(*) FROM ingestion_batches").fetchone(), (1,))
                self.assertEqual(con.execute("SELECT count(*) FROM daily_ohlcv").fetchone(), (1,))
            finally:
                con.close()

    def test_existing_legacy_marker_does_not_block_import(self):
        from unittest.mock import patch
        from app import database
        manifest, parsed = self.validate()
        legacy = self.root / ".last-applied-test-only"
        legacy.write_text(json.dumps({"version":"test-only","sha256":refresh.digest(self.path.read_bytes()),"rows":1}))
        with patch.dict("os.environ", {"NEPSE_API_DATABASE":str(self.root / "restored.duckdb")}), patch.object(database,"runtime_quarantine_keys",return_value=set()):
            report = refresh.apply_release(self.path, refresh.digest(self.path.read_bytes()), manifest, parsed,
                                           database.persist_reviewed_release, database.connect, database.load_state)
        self.assertEqual(report["status"], "readback_verified")
        self.assertTrue(legacy.is_file())
        self.assertTrue(((self.root / "restored.duckdb.release-receipts") / (".last-applied-test-only-" + report["sha256"] + ".json")).is_file())

    def test_existing_receipt_does_not_block_reimport_after_database_restore(self):
        from unittest.mock import patch
        from app import database
        manifest, parsed = self.validate()
        sha = refresh.digest(self.path.read_bytes())
        db_path = self.root / "restore.duckdb"
        with patch.dict("os.environ", {"NEPSE_API_DATABASE":str(db_path)}), patch.object(database,"runtime_quarantine_keys",return_value=set()):
            first = refresh.apply_release(self.path, sha, manifest, parsed,
                                          database.persist_reviewed_release, database.connect, database.load_state)
            self.assertTrue(((db_path.parent / (db_path.name + ".release-receipts")) / (".last-applied-test-only-" + sha + ".json")).is_file())
            # Simulate restoring a pre-release backup while the target-scoped
            # receipt remains outside the database file.
            db_path.unlink()
            Path(str(db_path) + ".write.lock").unlink(missing_ok=True)
            second = refresh.apply_release(self.path, sha, manifest, parsed,
                                           database.persist_reviewed_release, database.connect, database.load_state)
            self.assertEqual(first["batch_id"], second["batch_id"])
            con = database.connect()
            try:
                self.assertEqual(con.execute("SELECT count(*) FROM ingestion_batches").fetchone(), (1,))
                self.assertEqual(con.execute("SELECT count(*) FROM daily_ohlcv").fetchone(), (1,))
            finally:
                con.close()

    def test_concurrent_same_release_has_one_idempotent_batch(self):
        from concurrent.futures import ThreadPoolExecutor
        from unittest.mock import patch
        from app import database
        manifest, parsed = self.validate()
        sha = refresh.digest(self.path.read_bytes())
        with patch.dict("os.environ", {"NEPSE_API_DATABASE":str(self.root / "concurrent.duckdb")}), patch.object(database,"runtime_quarantine_keys",return_value=set()):
            def apply():
                return refresh.apply_release(self.path, sha, manifest, parsed,
                                             database.persist_reviewed_release, database.connect, database.load_state)
            with ThreadPoolExecutor(max_workers=2) as pool:
                reports = list(pool.map(lambda _: apply(), range(2)))
            self.assertEqual(reports[0], reports[1])
            con = database.connect()
            try:
                self.assertEqual(con.execute("SELECT count(*) FROM ingestion_batches").fetchone(), (1,))
                self.assertEqual(con.execute("SELECT count(*) FROM daily_ohlcv").fetchone(), (1,))
            finally:
                con.close()

    def test_version_binding_survives_readback_failure_and_blocks_rebinding(self):
        from unittest.mock import patch
        manifest, parsed = self.validate()
        sha = refresh.digest(self.path.read_bytes())
        db_path = self.root / "binding.duckdb"
        with patch.dict("os.environ", {"NEPSE_API_DATABASE":str(db_path)}):
            with self.assertRaisesRegex(ValueError, "database readback mismatch"):
                refresh.apply_release(self.path, sha, manifest, parsed,
                                      Mock(return_value={"batch_id":"release:" + sha, "rows_accepted":1}),
                                      lambda:Mock(execute=Mock(return_value=Mock(fetchone=Mock(return_value=None)))),
                                      lambda: ({}, []))
            receipt_dir = self.root / "binding.duckdb.release-receipts"
            pins = list(receipt_dir.glob(".version-binding-test-only-*.json"))
            self.assertEqual(len(pins), 1)
            self.assertEqual(json.loads(pins[0].read_text())["sha256"], sha)
            self.path.write_text(self.path.read_text().replace('"test-only"', '"test-only"'))
            with self.assertRaisesRegex(ValueError, "different manifest digest"):
                refresh._check_prior_release_receipts(receipt_dir, "test-only", "f" * 64)

    def test_version_cannot_be_rebound_to_different_manifest_digest(self):
        from unittest.mock import patch
        from app import database
        manifest, parsed = self.validate()
        sha = refresh.digest(self.path.read_bytes())
        receipt_dir = self.root / "version.duckdb.release-receipts"
        receipt_dir.mkdir(mode=0o700)
        receipt = receipt_dir / (".last-applied-test-only-" + "f"*64 + ".json")
        receipt.write_text(json.dumps({"version":"test-only","sha256":"f"*64,
                                       "dataset_sha256":self.manifest["dataset_sha256"],
                                       "rows":1,"batch_id":"release:"+"f"*64,
                                       "status":"readback_verified"}))
        with patch.dict("os.environ", {"NEPSE_API_DATABASE":str(self.root / "version.duckdb")}), patch.object(database,"runtime_quarantine_keys",return_value=set()):
            with self.assertRaisesRegex(ValueError, "different manifest digest"):
                refresh.apply_release(self.path, sha, manifest, parsed,
                                      database.persist_reviewed_release, database.connect, database.load_state)
        self.assertFalse((self.root / "version.duckdb").exists())

    def test_reviewed_quarantine_metadata_rejected(self):
        self.reviewed[("TEST", "2020-01-02")]["quarantined"] = True
        with self.assertRaisesRegex(ValueError, "quarantined reviewed record"):
            self.validate()

    def test_reserved_source_label_rejected(self):
        from app import database
        with self.assertRaisesRegex(ValueError, "Reserved release"):
            database.persist_import("reviewed-release:" + "a"*64, {})

    def test_quarantine_span_rejected_before_commit(self):
        from unittest.mock import patch
        from app import database
        from datetime import date
        _, parsed = self.validate()
        later = {"TEST": [dict(parsed["TEST"][0], date=date(2020, 1, 6))]}
        with patch.dict("os.environ", {"NEPSE_API_DATABASE":str(self.root / "span.duckdb")}), patch.object(database,"runtime_quarantine_keys",return_value={("TEST","2020-01-05")}):
            database.persist_import("fixture", parsed)
            with self.assertRaisesRegex(ValueError, "quarantined history span"):
                database.persist_reviewed_release("reviewed-release:" + "c"*64, later)
            con = database.connect()
            try:
                self.assertEqual(con.execute("SELECT count(*) FROM daily_ohlcv").fetchone(), (1,))
                self.assertEqual(con.execute("SELECT count(*) FROM ingestion_batches").fetchone(), (1,))
            finally:
                con.close()
