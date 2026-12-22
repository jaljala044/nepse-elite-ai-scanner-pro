"""Agent 12 Phase 7 — storage boundary and descriptor attribution.

Phase 6 used a descriptor-table observation with a "the table grew" fallback:
when another request freed a descriptor number during the connect window the
check could accept a connection whose handle was not the verified file. Phase 7
replaces that heuristic with two controls:

* the private directory (service-owned, no group/world access) is the
  enforceable isolation boundary and is re-asserted *after* connect, so it
  holds for the whole window on every POSIX platform;
* descriptor attribution is unconditional: a handle showing the verified
  identity, which did not show it at snapshot time, must exist, and private
  handles are closed under the same lock so numbers cannot be recycled during
  the window.

These tests are deterministic (mocked descriptor tables), not probabilistic.
"""
import os
import sqlite3
import stat
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.private_store_fixtures import private_temp_directory
from app import private_paths
from app.private_accounts import set_watchlist, watchlist
from app.private_paths import (
    ALLOW_SHARED_PARENT_ENV,
    PrivateFileIdentity,
    PrivatePathError,
    assert_private_directory_boundary,
    assert_private_file_identity,
    prepare_private_sqlite,
    private_file_identity,
    verify_private_sqlite,
)


def mode_of(path):
    return stat.S_IMODE(os.lstat(path).st_mode)


def identity_of(path):
    return private_file_identity(Path(path))


class DirectoryBoundaryTests(unittest.TestCase):
    def test_group_writable_directory_is_refused_even_with_private_file(self):
        with private_temp_directory() as base:
            root = Path(base) / "private"
            path = prepare_private_sqlite(root / "store.sqlite3")
            self.assertEqual(mode_of(path), 0o600)
            os.chmod(root, 0o770)
            with self.assertRaises(PrivatePathError) as raised:
                assert_private_directory_boundary(path)
            self.assertIn("writable by other accounts", str(raised.exception))

    def test_world_writable_directory_is_refused(self):
        with private_temp_directory() as base:
            root = Path(base) / "private"
            path = prepare_private_sqlite(root / "store.sqlite3")
            os.chmod(root, 0o707)
            with self.assertRaises(PrivatePathError):
                assert_private_directory_boundary(path)

    def test_directory_widened_during_connect_is_refused_before_use(self):
        """Post-connect revalidation closes the directory-substitution window."""
        with private_temp_directory() as base:
            root = Path(base) / "private"
            path = prepare_private_sqlite(root / "accounts.sqlite3")
            env = patch.dict(os.environ, {
                "NEPSE_PRIVATE_DB": str(path),
                "NEPSE_PRIVATE_DB_ALLOW_SHARED_PARENT": "1",
            })
            real_connect = sqlite3.connect

            def widening_connect(target, *args, **kwargs):
                connection = real_connect(target, *args, **kwargs)
                # Simulate another account making the directory shared (or an
                # operator chmod) after verification but before the check.
                os.chmod(root, 0o770)
                return connection

            try:
                with env:
                    with patch("app.private_accounts.sqlite3.connect",
                               side_effect=widening_connect):
                        with self.assertRaises(PrivatePathError):
                            watchlist("alice")
                self.assertEqual(mode_of(path), 0o600)
            finally:
                os.chmod(root, 0o700)

    def test_sticky_shared_volume_opt_in_is_accepted(self):
        with private_temp_directory() as base:
            volume = Path(base) / "volume"
            volume.mkdir()
            os.chmod(volume, 0o1777)
            with patch.dict(os.environ, {ALLOW_SHARED_PARENT_ENV: "1"}):
                path = prepare_private_sqlite(volume / "private" / "store.sqlite3")
                self.assertEqual(mode_of(path), 0o600)
                assert_private_directory_boundary(path)

    def test_opt_in_still_refuses_writable_directory_without_sticky(self):
        with private_temp_directory() as base:
            volume = Path(base) / "volume"
            volume.mkdir()
            os.chmod(volume, 0o777)
            with patch.dict(os.environ, {ALLOW_SHARED_PARENT_ENV: "1"}):
                with self.assertRaises(PrivatePathError):
                    prepare_private_sqlite(volume / "store.sqlite3")


class DescriptorAttributionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = private_temp_directory()
        self.addCleanup(self.tmp.cleanup)
        self.path = prepare_private_sqlite(
            Path(self.tmp.name) / "private" / "store.sqlite3")
        self.identity = identity_of(self.path)
        self.expected = (self.identity.device, self.identity.inode)

    def _assert_with(self, before, observed):
        with patch.object(private_paths, "_regular_descriptor_identities",
                          return_value=observed):
            assert_private_file_identity(self.path, self.identity,
                                         fds_before=before)

    def test_new_handle_to_verified_file_is_accepted(self):
        self._assert_with({7: (1, 111)}, {7: (1, 111), 9: self.expected})

    def test_reused_descriptor_number_with_new_identity_is_accepted(self):
        # Another request closed a file on fd 9 during the window; SQLite
        # reused the number for the verified database. This is a correct
        # connection and must not be refused.
        self._assert_with({9: (1, 222)}, {9: self.expected})

    def test_growth_without_verified_identity_is_refused(self):
        # The Phase 6 fallback accepted "the table grew". It must not: a
        # substituted connection grows the table while holding B.
        before = {7: self.expected}
        observed = {7: self.expected, 9: (1, 333), 10: (1, 444)}
        with self.assertRaises(PrivatePathError):
            self._assert_with(before, observed)

    def test_verified_identity_only_preexisting_is_not_evidence(self):
        # The verified inode was already open from another request and no new
        # handle appeared: attribution is inconclusive, so the connection is
        # refused (fail closed) rather than accepted.
        with self.assertRaises(PrivatePathError):
            self._assert_with({7: self.expected}, {7: self.expected})

    def test_net_increase_in_verified_handles_is_accepted(self):
        self._assert_with({7: (1, 999)}, {7: (1, 999), 8: self.expected,
                                          9: self.expected})

    def test_unrelated_descriptor_churn_neither_accepts_nor_refuses(self):
        # Other threads open and close ordinary files during the window. Only
        # a handle to the verified file can attribute the connection.
        before = {3: (1, 1), 4: (1, 2), 5: (1, 3)}
        observed = {3: (1, 1), 6: (1, 6), 7: (1, 7), 8: self.expected}
        self._assert_with(before, observed)

    def test_no_descriptor_table_fails_closed_for_attribution(self):
        with patch.object(private_paths, "_regular_descriptor_identities",
                          return_value=None):
            with self.assertRaises(PrivatePathError):
                assert_private_file_identity(self.path, self.identity,
                                             fds_before={})
            # Session pathname-only checks remain supported without a snapshot.
            assert_private_file_identity(self.path, self.identity)
        os.chmod(self.path.parent, 0o777)
        try:
            with self.assertRaises(PrivatePathError):
                assert_private_directory_boundary(self.path)
        finally:
            os.chmod(self.path.parent, 0o700)

    def test_descriptor_table_falls_back_to_dev_fd(self):
        with self.path.open("rb") as store:
            descriptor = store.fileno()
            with patch.object(private_paths.os, "listdir") as listing:
                listing.side_effect = [OSError("no proc"), [str(descriptor)]]
                values = private_paths._regular_descriptor_identities()
        self.assertEqual(values, {descriptor: self.expected})


class PortablePathTests(unittest.TestCase):
    def test_directory_fd_unsupported_fallback_stays_private(self):
        """macOS/POSIX builds without dir_fd must still create a 0600 store."""
        with private_temp_directory() as base:
            root = Path(base) / "private"
            with patch.object(private_paths, "_DIR_FD_SUPPORTED", False):
                path = prepare_private_sqlite(root / "store.sqlite3")
            self.assertEqual(mode_of(path), 0o600)
            with patch.object(private_paths, "_DIR_FD_SUPPORTED", False):
                identity = identity_of(path)
                assert_private_file_identity(path, identity)


class ReplacementAttackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = private_temp_directory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "private"
        self.path = prepare_private_sqlite(self.root / "store.sqlite3")

    def test_symbolic_link_replacement_is_refused(self):
        target = self.base / "other.sqlite3"
        sqlite3.connect(target).close()
        os.unlink(self.path)
        os.symlink(target, self.path)
        with self.assertRaises(PrivatePathError):
            verify_private_sqlite(self.path)
        with self.assertRaises(PrivatePathError):
            private_file_identity(self.path)

    def test_inode_replacement_is_refused(self):
        identity = identity_of(self.path)
        replacement = self.base / "replacement.sqlite3"
        sqlite3.connect(replacement).close()
        os.replace(replacement, self.path)
        with self.assertRaises(PrivatePathError):
            assert_private_file_identity(self.path, identity)

    def test_hard_link_cannot_redirect_the_store_path(self):
        # Pin the original before adding a link. A second name can produce
        # different SQLite journal paths, so both names must fail validation.
        identity = identity_of(self.path)
        alias = self.base / "alias.sqlite3"
        os.link(self.path, alias)
        self.assertEqual(os.stat(alias).st_ino, os.stat(self.path).st_ino)
        for path in (self.path, alias):
            with self.subTest(path=path):
                with self.assertRaisesRegex(PrivatePathError, "exactly one hard link"):
                    identity_of(path)
        with self.assertRaisesRegex(PrivatePathError, "exactly one hard link"):
            assert_private_file_identity(self.path, identity)
        other = self.base / "other.sqlite3"
        sqlite3.connect(other).close()
        os.replace(other, self.path)
        with self.assertRaises(PrivatePathError):
            assert_private_file_identity(self.path, identity)

    def test_parent_replacement_by_ancestor_symlink_is_refused(self):
        identity = identity_of(self.path)
        moved = self.base / "moved"
        os.rename(self.root, moved)
        os.symlink(moved, self.root)
        with self.assertRaises(PrivatePathError):
            assert_private_file_identity(self.path, identity)

    def test_ancestor_mode_is_reported_on_every_level(self):
        with private_temp_directory() as base:
            outer = Path(base) / "outer"
            outer.mkdir()
            os.chmod(outer, 0o777)
            inner = outer / "inner"
            inner.mkdir()
            os.chmod(inner, 0o700)
            with self.assertRaises(PrivatePathError) as raised:
                assert_private_directory_boundary(inner / "store.sqlite3")
            self.assertIn("ancestor", str(raised.exception))
            self.assertIn(str(outer), str(raised.exception))


class SameUidBoundaryTests(unittest.TestCase):
    """Document the threat-model line: same-UID processes are inside it."""

    def test_same_uid_directory_change_is_detected_but_not_prevented(self):
        with private_temp_directory() as base:
            root = Path(base) / "private"
            path = prepare_private_sqlite(root / "store.sqlite3")
            # A same-UID attacker can chmod the directory; the boundary check
            # detects it at the next connect, but cannot prevent the chmod.
            os.chmod(root, 0o755)
            with self.assertRaises(PrivatePathError):
                assert_private_directory_boundary(path)


if __name__ == "__main__":
    unittest.main()
