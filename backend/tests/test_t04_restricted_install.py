"""Exercise the Mac install adapter with a small pinned restricted overlay."""
import csv
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import duckdb

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "install_t04_restricted.py"
SPEC = importlib.util.spec_from_file_location("install_t04_restricted", SCRIPT)
installer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(installer)


class T04RestrictedInstallTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.artifact = self.root / "download"
        self.overlay = self.artifact / "nested"
        self.overlay.mkdir(parents=True)
        self.ledger = self.root / "original-ledger.csv"
        self.ledger.write_text(
            "symbol,security_id,trade_date,eligible,ca_clearance\n"
            "NMB,238,2015-11-16,BLOCKED,UNVERIFIED\n"
            "CYCL,8065,2022-06-22,BLOCKED,UNVERIFIED\n",
            encoding="utf-8",
        )
        self.ledger_before = self.ledger.read_bytes()
        self.approved = self.overlay / installer.CORRECTIONS
        self.approved.write_text(
            "symbol,security_id,trade_date,amount,volume\n"
            "NMB,238,2015-11-16,123.45,1\n",
            encoding="utf-8",
        )
        (self.overlay / installer.MANIFEST).write_text("{}\n")
        (self.overlay / installer.PROVENANCE).write_text(json.dumps({
            "protected_owner_closed_keys": [["CYCL", "8065", "2022-06-22"]],
            "sessions": {"2015-11-16": {"evidence_sha256": "f" * 64}},
            "final_dispositions": {"OWNER_APPROVED_FINAL_TURNOVER": 1},
        }))
        digest = installer.importer.sha256_file
        pins = patch.multiple(
            installer, LEDGER_ROWS=2, CORRECTION_ROWS=1, LEDGER_SHA=digest(self.ledger),
            MANIFEST_SHA=digest(self.overlay / installer.MANIFEST),
            PROVENANCE_SHA=digest(self.overlay / installer.PROVENANCE),
            CORRECTIONS_SHA=digest(self.approved),
        )
        pins.start()
        self.addCleanup(pins.stop)
        self.destination = self.root / installer.RELEASE

    def replace_correction(self, *, security_id, symbol, date):
        with self.approved.open("w", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(("symbol", "security_id", "trade_date", "amount", "volume"))
            writer.writerow((symbol, security_id, date, "123.45", "1"))
        return patch.object(installer, "CORRECTIONS_SHA", installer.importer.sha256_file(self.approved))

    def test_atomic_publish_refuses_existing_empty_destination(self):
        staged = self.root / "staged-release"
        staged.mkdir()
        (staged / "installation-receipt.json").write_text("{}\\n", encoding="utf-8")
        self.destination.mkdir()
        with self.assertRaises(FileExistsError):
            installer.publish_directory(staged, self.destination)
        self.assertTrue(staged.is_dir())
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_restricted_readback_rollback_replay_and_no_overwrite(self):
        installed = installer.install(self.artifact, self.ledger)
        self.assertEqual((installed["read_back"], installed["replay_duplicates"]), (1, 1))
        self.assertTrue(installed["transaction_rollback_verified"])
        self.assertEqual((installed["certified"], installed["admitted"]), (0, 0))
        self.assertEqual(installed["manifest_sha256"], installer.MANIFEST_SHA)
        self.assertTrue(installed["input_snapshots_verified"])
        self.assertEqual((installed["production"], installed["ai_buy"]), ("HOLD", "DISABLED"))
        database = Path(installed["database"])
        with duckdb.connect(str(database), read_only=True) as store:
            actual = store.execute(
                "SELECT security_id, symbol, trade_date, owner_turnover, candidate_volume, "
                "reconstructed_volume, floorsheet_source_sha256, source_consolidated_status, "
                "source_ca_clearance, source_admission_status, admission_status, certified "
                "FROM restricted_candidates"
            ).fetchall()
        self.assertEqual(actual, [(
            "238", "NMB", "2015-11-16", "123.45", None, "1", "f" * 64,
            "OWNER_APPROVED_TURNOVER_ONLY", "UNVERIFIED", "NOT_ADMITTED", "NOT_ADMITTED", False,
        )])
        self.assertEqual(self.ledger.read_bytes(), self.ledger_before)
        self.assertEqual(json.loads((self.destination / "installation-receipt.json").read_bytes()), installed)
        with self.assertRaises(FileExistsError):
            installer.install(self.artifact, self.ledger)
        self.assertEqual(installer.importer.sha256_file(database), installed["database_sha256"])

    def test_inputs_are_parsed_from_verified_private_snapshots(self):
        real_snapshot = installer.snapshot_input

        def snapshot_then_mutate(source, target, digest):
            snapshot = real_snapshot(source, target, digest)
            if Path(source) == self.approved:
                self.approved.write_text(
                    "symbol,security_id,trade_date,amount,volume\\n"
                    "NMB,238,2015-11-16,999.99,1\\n",
                    encoding="utf-8",
                )
            return snapshot

        with patch.object(installer, "snapshot_input", side_effect=snapshot_then_mutate):
            installed = installer.install(self.artifact, self.ledger)

        self.assertEqual(installed["corrections_sha256"], installer.CORRECTIONS_SHA)
        with duckdb.connect(installed["database"], read_only=True) as store:
            amount = store.execute(
                "SELECT owner_turnover FROM restricted_candidates"
            ).fetchone()[0]
        self.assertEqual(amount, "123.45")

    def test_opened_input_rejects_symlink_and_fifo(self):
        link = self.root / "input-link"
        link.symlink_to(self.approved)
        fifo = self.root / "input-pipe"
        os.mkfifo(fifo)
        for source in (link, fifo):
            with self.subTest(source=source):
                with self.assertRaises((OSError, ValueError)):
                    installer.snapshot_input(source, self.root / "snapshot", installer.CORRECTIONS_SHA)
                self.assertFalse((self.root / "snapshot").exists())

    def test_parser_uses_verified_buffer_even_if_snapshot_is_temporarily_changed(self):
        real_index = installer.index
        real_snapshot = installer.snapshot_input
        paths = {}

        def remember(source, target, digest):
            payload = real_snapshot(source, target, digest)
            paths[Path(target).name] = Path(target)
            return payload

        def mutate_during_parse(payload, label):
            snapshot = paths[label]
            original = snapshot.read_bytes()
            snapshot.chmod(0o600)
            try:
                snapshot.write_bytes(original.replace(b"123.45", b"999.99")
                                     .replace(b"UNVERIFIED", b"TAMPERED"))
                return real_index(payload, label)
            finally:
                snapshot.write_bytes(original)
                snapshot.chmod(0o400)

        with patch.object(installer, "snapshot_input", side_effect=remember), \
             patch.object(installer, "index", side_effect=mutate_during_parse):
            installed = installer.install(self.artifact, self.ledger)
        with duckdb.connect(installed["database"], read_only=True) as store:
            row = store.execute(
                "SELECT owner_turnover, source_ca_clearance FROM restricted_candidates"
            ).fetchone()
        self.assertEqual(row, ("123.45", "UNVERIFIED"))

    def test_publication_failure_leaves_no_partial_release_and_retry_is_possible(self):
        with patch.object(
            installer, "publish_directory",
            side_effect=OSError("simulated atomic publication failure"),
        ):
            with self.assertRaisesRegex(OSError, "simulated atomic publication failure"):
                installer.install(self.artifact, self.ledger)

        self.assertFalse(self.destination.exists())
        installed = installer.install(self.artifact, self.ledger)
        self.assertTrue(self.destination.is_dir())
        self.assertEqual(installed["read_back"], 1)
        self.assertTrue((self.destination / "installation-receipt.json").is_file())
        self.assertTrue((self.destination / "restricted_candidates.duckdb").is_file())

    def test_publication_flush_order_and_failure_boundaries(self):
        real_sync = installer.sync_path
        real_publish = installer.publish_directory
        events = []

        def sync(path):
            events.append(("sync", Path(path).name))
            real_sync(path)

        def publish(staged, destination):
            events.append(("publish", Path(destination).name))
            real_publish(staged, destination)

        with patch.object(installer, "sync_path", side_effect=sync), \
             patch.object(installer, "publish_directory", side_effect=publish):
            installer.install(self.artifact, self.ledger)
        self.assertEqual(events, [
            ("sync", "restricted_candidates.duckdb"),
            ("sync", "installation-receipt.json"),
            ("sync", "complete-release"),
            ("sync", self.root.name),
            ("publish", self.destination.name),
            ("sync", self.root.name),
        ])

    def test_prepublication_flush_failure_does_not_create_release(self):
        with patch.object(installer, "sync_path", side_effect=OSError("flush failed")):
            with self.assertRaisesRegex(OSError, "flush failed"):
                installer.install(self.artifact, self.ledger)
        self.assertFalse(self.destination.exists())

    def test_postpublication_flush_failure_preserves_pair(self):
        real_sync = installer.sync_path

        def fail_after_publish(path):
            if self.destination.exists():
                raise OSError("publication durability not confirmed")
            real_sync(path)

        with patch.object(installer, "sync_path", side_effect=fail_after_publish):
            with self.assertRaisesRegex(OSError, "publication durability not confirmed"):
                installer.install(self.artifact, self.ledger)
        receipt = json.loads((self.destination / "installation-receipt.json").read_bytes())
        database = self.destination / "restricted_candidates.duckdb"
        self.assertEqual(installer.importer.sha256_file(database), receipt["database_sha256"])
        with self.assertRaises(FileExistsError):
            installer.install(self.artifact, self.ledger)

    def test_rejects_mismatched_security_id_and_protected_keys(self):
        with self.replace_correction(security_id="239", symbol="NMB", date="2015-11-16"):
            with self.assertRaisesRegex(ValueError, "exact canonical identity"):
                installer.install(self.artifact, self.ledger)
        with self.replace_correction(security_id="8065", symbol="CYCL", date="2022-06-22"):
            with self.assertRaisesRegex(ValueError, "protected owner decision"):
                installer.install(self.artifact, self.ledger)
        self.assertFalse(self.destination.exists())

    def test_altered_package_does_not_publish(self):
        self.approved.write_bytes(self.approved.read_bytes() + b"\n")
        with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
            installer.install(self.artifact, self.ledger)
        self.assertFalse(self.destination.exists())


if __name__ == "__main__":
    unittest.main()
