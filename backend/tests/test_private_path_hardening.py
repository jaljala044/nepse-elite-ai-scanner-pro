"""P0 regression tests: private SQLite paths fail closed.

Each case covers a defect confirmed by independent probing on the completed
Agent 12 series:

* a symlinked ``-wal``/``-journal``/``-shm`` beside the database was followed by
  ``os.chmod``, so an unrelated 0644 file was silently changed to 0600;
* a symlinked parent directory was accepted, the hardening was skipped and the
  database was created inside a directory left at 0755;
* a service-owned 0755 directory was silently tightened to 0700, breaking group
  access for other workflows using the same directory.
"""
import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.private_paths import (
    ALLOW_SHARED_PARENT_ENV,
    PrivatePathError,
    prepare_private_sqlite,
    secure_sidecars,
    verify_private_sqlite,
)


def mode_of(path):
    return stat.S_IMODE(os.stat(path).st_mode)


class PrivatePathHardeningTests(unittest.TestCase):
    def test_shared_owned_directory_is_not_silently_tightened(self):
        with tempfile.TemporaryDirectory() as base:
            shared = Path(base) / "shared"
            shared.mkdir()
            os.chmod(shared, 0o755)
            with self.assertRaises(PrivatePathError) as raised:
                prepare_private_sqlite(shared / "accounts.sqlite3")
            self.assertIn(ALLOW_SHARED_PARENT_ENV, str(raised.exception))
            self.assertEqual(mode_of(shared), 0o755, "shared directory was modified")
            self.assertFalse((shared / "accounts.sqlite3").exists())

    def test_explicit_opt_in_accepts_a_shared_directory_unchanged(self):
        with tempfile.TemporaryDirectory() as base:
            shared = Path(base) / "shared"
            shared.mkdir()
            os.chmod(shared, 0o755)
            with patch.dict(os.environ, {ALLOW_SHARED_PARENT_ENV: "1"}):
                path = prepare_private_sqlite(shared / "accounts.sqlite3")
            self.assertEqual(mode_of(shared), 0o755, "opt-in must not rewrite the mode")
            self.assertEqual(mode_of(path), 0o600)

    def test_writable_shared_parent_without_sticky_bit_is_rejected(self):
        for mode in (0o777, 0o775, 0o772):
            with self.subTest(mode=oct(mode)):
                with tempfile.TemporaryDirectory() as base:
                    shared = Path(base) / "shared"
                    shared.mkdir()
                    os.chmod(shared, mode)
                    with patch.dict(os.environ, {ALLOW_SHARED_PARENT_ENV: "1"}):
                        with self.assertRaises(PrivatePathError) as raised:
                            prepare_private_sqlite(shared / "accounts.sqlite3")
                    self.assertIn("sticky", str(raised.exception))
                    self.assertFalse((shared / "accounts.sqlite3").exists())

    def test_writable_shared_parent_with_sticky_bit_is_accepted(self):
        with tempfile.TemporaryDirectory() as base:
            shared = Path(base) / "shared"
            shared.mkdir()
            os.chmod(shared, 0o1777)
            with patch.dict(os.environ, {ALLOW_SHARED_PARENT_ENV: "1"}):
                path = prepare_private_sqlite(shared / "accounts.sqlite3")
            self.assertEqual(mode_of(shared), 0o1777)
            self.assertEqual(mode_of(path), 0o600)

    def test_non_writable_shared_parent_stays_accepted(self):
        with tempfile.TemporaryDirectory() as base:
            shared = Path(base) / "shared"
            shared.mkdir()
            os.chmod(shared, 0o755)
            with patch.dict(os.environ, {ALLOW_SHARED_PARENT_ENV: "1"}):
                path = prepare_private_sqlite(shared / "accounts.sqlite3")
            self.assertEqual(mode_of(path), 0o600)

    def test_symlinked_parent_directory_is_rejected(self):
        with tempfile.TemporaryDirectory() as base:
            real = Path(base) / "real"
            real.mkdir()
            os.chmod(real, 0o755)
            link = Path(base) / "link"
            link.symlink_to(real, target_is_directory=True)
            with self.assertRaises(PrivatePathError):
                prepare_private_sqlite(link / "accounts.sqlite3")
            self.assertFalse((real / "accounts.sqlite3").exists())
            self.assertEqual(mode_of(real), 0o755, "symlink target was modified")

    def test_symlinked_ancestor_above_the_store_directory_is_rejected(self):
        with tempfile.TemporaryDirectory() as base:
            target = Path(base) / "target"
            target.mkdir()
            link = Path(base) / "link"
            link.symlink_to(target, target_is_directory=True)
            with self.assertRaises(PrivatePathError):
                prepare_private_sqlite(link / "nested" / "accounts.sqlite3")
            self.assertFalse((target / "nested").exists())

    def test_symlinked_sidecar_is_rejected_without_following(self):
        with tempfile.TemporaryDirectory() as base:
            path = Path(base) / "accounts.sqlite3"
            decoy = Path(base) / "unrelated.txt"
            decoy.write_bytes(b"unrelated content")
            os.chmod(decoy, 0o644)
            sidecar = path.with_name(path.name + "-wal")
            sidecar.symlink_to(decoy)
            with self.assertRaises(PrivatePathError):
                secure_sidecars(path)
            self.assertEqual(mode_of(decoy), 0o644,
                             "a symlinked sidecar must not chmod its target")

    def test_symlinked_database_file_itself_is_rejected(self):
        with tempfile.TemporaryDirectory() as base:
            private = Path(base) / "private"
            private.mkdir(mode=0o700)
            target = Path(base) / "unrelated.sqlite3"
            target.write_bytes(b"")
            os.chmod(target, 0o644)
            link = private / "accounts.sqlite3"
            link.symlink_to(target)
            with self.assertRaises(PrivatePathError):
                prepare_private_sqlite(link)
            self.assertEqual(mode_of(target), 0o644,
                             "a symlinked database must not chmod its target")

    def test_verify_accepts_a_prepared_store(self):
        with tempfile.TemporaryDirectory() as base:
            path = prepare_private_sqlite(Path(base) / "private" / "accounts.sqlite3")
            self.assertEqual(verify_private_sqlite(path), path)

    def test_verify_rejects_a_store_replaced_after_preparation(self):
        with tempfile.TemporaryDirectory() as base:
            path = prepare_private_sqlite(Path(base) / "private" / "accounts.sqlite3")
            target = Path(base) / "victim.sqlite3"
            path.unlink()
            path.symlink_to(target)
            with self.assertRaises(PrivatePathError):
                verify_private_sqlite(path)
            self.assertFalse(target.exists(),
                             "revalidation must not follow the replacement")

    def test_verify_rejects_a_missing_store(self):
        with tempfile.TemporaryDirectory() as base:
            with self.assertRaises(OSError):
                verify_private_sqlite(Path(base) / "private" / "absent.sqlite3")

    def test_created_directory_levels_are_private(self):
        with tempfile.TemporaryDirectory() as base:
            root = Path(base) / "a" / "b" / "c"
            path = prepare_private_sqlite(root / "accounts.sqlite3")
            for level in (Path(base) / "a", Path(base) / "a" / "b", root):
                self.assertEqual(mode_of(level), 0o700, str(level))
            self.assertEqual(mode_of(path), 0o600)

    def test_private_directory_that_is_a_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as base:
            blocker = Path(base) / "not-a-directory"
            blocker.write_bytes(b"")
            with self.assertRaises(PrivatePathError):
                prepare_private_sqlite(blocker / "accounts.sqlite3")

    def test_already_private_directory_is_accepted(self):
        with tempfile.TemporaryDirectory() as base:
            private = Path(base) / "private"
            private.mkdir(mode=0o700)
            path = prepare_private_sqlite(private / "accounts.sqlite3")
            self.assertEqual(mode_of(private), 0o700)
            self.assertEqual(mode_of(path), 0o600)


if __name__ == "__main__":
    unittest.main()
