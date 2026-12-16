"""Publication boundary tests; real database checks run in pinned-input CI."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import install_t04_chukul_successor as s


class SuccessorPublicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.parent = Path(self.temp.name)
        self.destination = self.parent / s.RELEASE
        def qualify(evidence, ledger, *, staged_database):
            staged_database.write_bytes(b"synthetic test database")
            return dict(combined_readback=1634, combined_rollback_verified=True,
                        certified=0, admitted=0, production="HOLD", ai_buy="DISABLED")
        for obj, attr, kwargs in [
            (s, "qualify", dict(side_effect=qualify)),
            (s.importer, "integrity_report", dict(return_value={"ok": True})),
            (s.importer, "admitted_candidates", dict(return_value=[])),
        ]:
            p = patch.object(obj, attr, **kwargs)
            p.start()
            self.addCleanup(p.stop)

    def install(self):
        return s.install(self.parent / "evidence", self.parent / "ledger", self.parent)

    def test_complete_pair_and_checksum(self):
        result = self.install()
        self.assertEqual(set(p.name for p in self.destination.iterdir()), {s.DATABASE, s.RECEIPT})
        self.assertEqual(json.loads((self.destination / s.RECEIPT).read_text()), result)
        self.assertEqual(s.importer.sha256_file(self.destination / s.DATABASE), result["database_sha256"])
        self.assertEqual(result["mode"], "RESTRICTED_STAGING_ONLY")

    def test_existing_release_untouched(self):
        self.destination.mkdir()
        marker = self.destination / "keep"
        marker.write_text("original")
        with self.assertRaises(FileExistsError):
            self.install()
        self.assertEqual(marker.read_text(), "original")

    def test_dangling_symlink_rejected(self):
        self.destination.symlink_to(self.parent / "missing")
        with self.assertRaises(FileExistsError):
            self.install()
        self.assertTrue(self.destination.is_symlink())

    def test_reopen_failure_no_publication(self):
        s.importer.integrity_report.return_value = {"ok": False}
        with self.assertRaises(ValueError):
            self.install()
        self.assertFalse(self.destination.exists())

    def test_admission_failure_no_publication(self):
        s.importer.admitted_candidates.return_value = [{"unexpected": True}]
        with self.assertRaises(ValueError):
            self.install()
        self.assertFalse(self.destination.exists())

    def test_prepublication_sync_failure(self):
        with patch.object(s, "sync", side_effect=OSError("sync failed")):
            with self.assertRaises(OSError):
                self.install()
        self.assertFalse(self.destination.exists())

    def test_rename_failure(self):
        with patch.object(s, "publish_directory", side_effect=OSError("rename failed")):
            with self.assertRaises(OSError):
                self.install()
        self.assertFalse(self.destination.exists())

    def test_postpublication_sync_failure_retains_complete_pair(self):
        original = s.sync
        def sync(path):
            if self.destination.exists():
                raise OSError("durability unconfirmed")
            original(path)
        with patch.object(s, "sync", side_effect=sync):
            with self.assertRaises(OSError):
                self.install()
        receipt = json.loads((self.destination / s.RECEIPT).read_text())
        self.assertEqual(s.importer.sha256_file(self.destination / s.DATABASE), receipt["database_sha256"])
        with self.assertRaises(FileExistsError):
            self.install()

    def test_second_install_refuses_overwrite(self):
        result = self.install()
        with self.assertRaises(FileExistsError):
            self.install()
        self.assertEqual(s.importer.sha256_file(self.destination / s.DATABASE), result["database_sha256"])
