"""Independent application tests: private SQLite filesystem hardening.

Covers the reproducible failure where a database placed in a directory the
service does not own raised PermissionError from chmod, and
asserts that both private stores create 0600 files inside 0700 directories and
harden SQLite sidecar files.
"""
import os
import stat
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.private_store_fixtures import private_temp_directory
from app import portfolio_service, private_paths
from app.private_accounts import set_watchlist, watchlist
from app.private_paths import (
    ALLOW_SHARED_PARENT_ENV,
    PrivatePathError,
    secure_sidecars,
)


def mode_of(path):
    return stat.S_IMODE(os.stat(path).st_mode)


class PrivateDatabasePermissionTests(unittest.TestCase):
    def _portfolio_write(self, path):
        with patch.dict(os.environ, {"NEPSE_PORTFOLIO_DB": str(path)}):
            return portfolio_service.create_portfolio("owner-a", "book")

    def _watchlist_write(self, path):
        with patch.dict(os.environ, {"NEPSE_PRIVATE_DB": str(path)}):
            return set_watchlist("owner-a", ["NABIL"])

    def test_owned_directory_and_file_are_tightened(self):
        with private_temp_directory() as base:
            root = Path(base) / "private"
            for name, write in (
                ("portfolios.sqlite3", self._portfolio_write),
                ("accounts.sqlite3", self._watchlist_write),
            ):
                with self.subTest(database=name):
                    path = root / name
                    write(path)
                    self.assertEqual(mode_of(path), 0o600)
                    self.assertEqual(mode_of(path.parent), 0o700)

    def test_unowned_shared_parent_requires_explicit_opt_in(self):
        with private_temp_directory() as base:
            shared_parent = Path(base) / "shared"
            shared_parent.mkdir()
            shared_parent.chmod(0o1777)
            require_directory = private_paths._require_directory

            def directory_with_foreign_owner(path):
                info = require_directory(path)
                if path != shared_parent:
                    return info
                # Simulate only the parent owner. SQLite, directory modes,
                # ancestor checks and the database's ownership remain real.
                fields = list(info)
                fields[stat.ST_UID] = os.geteuid() + 1
                return os.stat_result(fields)

            with patch.object(private_paths, "_require_directory",
                              side_effect=directory_with_foreign_owner):
                for name, write in (
                    ("portfolios.sqlite3", self._portfolio_write),
                    ("accounts.sqlite3", self._watchlist_write),
                ):
                    with self.subTest(database=name):
                        path = shared_parent / name
                        with patch.dict(os.environ, {ALLOW_SHARED_PARENT_ENV: "0"}):
                            with self.assertRaisesRegex(PrivatePathError, "not owned"):
                                write(path)
                        self.assertFalse(path.exists())
                        with patch.dict(os.environ, {ALLOW_SHARED_PARENT_ENV: "1"}):
                            write(path)
                        self.assertEqual(mode_of(path), 0o600)
                        self.assertEqual(mode_of(shared_parent), 0o1777)

    def test_sqlite_sidecar_files_are_hardened(self):
        with private_temp_directory() as base:
            path = Path(base) / "accounts.sqlite3"
            for suffix in ("-journal", "-wal", "-shm"):
                sidecar = path.with_name(path.name + suffix)
                sidecar.write_bytes(b"sidecar")
                os.chmod(sidecar, 0o644)
            secure_sidecars(path)
            for suffix in ("-journal", "-wal", "-shm"):
                self.assertEqual(
                    mode_of(path.with_name(path.name + suffix)), 0o600, suffix
                )

    def test_watchlist_connection_hardens_sidecars_created_by_sqlite(self):
        with private_temp_directory() as base:
            path = Path(base) / "accounts.sqlite3"
            with patch.dict(os.environ, {"NEPSE_PRIVATE_DB": str(path)}):
                set_watchlist("owner-a", ["NABIL"])
                for suffix in ("-journal", "-wal", "-shm"):
                    sidecar = path.with_name(path.name + suffix)
                    if sidecar.exists():
                        self.assertEqual(mode_of(sidecar), 0o600, suffix)
                self.assertEqual(watchlist("owner-a"), ["NABIL"])

    def test_store_replaced_between_prepare_and_connect_is_refused(self):
        from app import private_accounts, portfolio_service

        for label, module, env_key, write in (
            ("accounts", private_accounts, "NEPSE_PRIVATE_DB", self._watchlist_write),
            ("portfolios", portfolio_service, "NEPSE_PORTFOLIO_DB", self._portfolio_write),
        ):
            with self.subTest(database=label):
                with private_temp_directory() as base:
                    private = Path(base) / "private"
                    private.mkdir(mode=0o700)
                    path = private / "store.sqlite3"
                    victim = Path(base) / "victim.sqlite3"
                    original = module.prepare_private_sqlite

                    def prepare_then_swap(target, *args, _original=original, _path=path, _victim=victim, **kwargs):
                        prepared = _original(target, *args, **kwargs)
                        if prepared.name == _path.name and prepared.parent == _path.parent:
                            prepared.unlink()
                            prepared.symlink_to(_victim)
                        return prepared

                    with patch.object(module, "prepare_private_sqlite",
                                      side_effect=prepare_then_swap):
                        with self.assertRaises(PrivatePathError):
                            write(path)
                    self.assertFalse(victim.exists(),
                                     "sqlite3.connect followed the swapped symlink")

    def test_store_replaced_between_identity_capture_and_connect_is_refused(self):
        from app import private_accounts

        with private_temp_directory() as base:
            private = Path(base) / "private"
            private.mkdir(mode=0o700)
            path = private / "store.sqlite3"
            victim = Path(base) / "victim.sqlite3"
            original = private_accounts.private_file_identity

            def identity_then_swap(target, _original=original, _path=path, _victim=victim):
                identity = _original(target)
                if Path(target) == _path:
                    _path.unlink()
                    _path.symlink_to(_victim)
                return identity

            with patch.object(private_accounts, "private_file_identity",
                              side_effect=identity_then_swap):
                with self.assertRaises(PrivatePathError):
                    self._watchlist_write(path)
            # SQLite may create the substituted target empty before the
            # identity check aborts; it must never receive private rows.
            self.assertEqual(victim.stat().st_size if victim.exists() else 0, 0)

    def test_symlinked_database_path_is_rejected(self):
        with private_temp_directory() as base:
            target = Path(base) / "real.sqlite3"
            target.write_bytes(b"")
            # Pin the mode: the service umask is 077, and this assertion is
            # about the target not being touched, not about creation mode.
            os.chmod(target, 0o644)
            link = Path(base) / "linked.sqlite3"
            link.symlink_to(target)
            # A symlinked store is a path-contract violation, so both stores
            # raise PrivatePathError instead of leaking the raw ELOOP OSError.
            with self.assertRaises(PrivatePathError):
                self._watchlist_write(link)
            with self.assertRaises(PrivatePathError):
                self._portfolio_write(link)
            self.assertEqual(mode_of(target), 0o644,
                             "a symlinked database must not chmod its target")


if __name__ == "__main__":
    unittest.main()
