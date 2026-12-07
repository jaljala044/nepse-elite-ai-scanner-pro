"""Agent 12 Phase 6 — storage residual closure.

Deterministic (not probabilistic) regressions for the swap-and-restore window:

* A->B->A: the attacker swaps the verified store out, lets ``sqlite3.connect``
  open the substituted database, then restores the original name before the
  post-connect check. Device/inode look unchanged, so an inode-only assertion
  passes while the connection holds the attacker's file. The richer identity
  (ctime + link count) refuses it.
* ancestor directories that another account can rename are refused;
* a leaf directory owned by another account is refused (simulated ownership);
* WAL/SHM sidecars and journal symlinks are hardened without following links;
* concurrent initialization and backup keep the private mode and data.
"""
import os
import sqlite3
import stat
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.private_store_fixtures import private_temp_directory
from app import portfolio_service
from app.private_accounts import set_watchlist, watchlist
from app.private_paths import (
    ALLOW_SHARED_PARENT_ENV,
    PrivatePathError,
    prepare_private_sqlite,
    secure_sidecars,
)


def mode_of(path):
    return stat.S_IMODE(os.lstat(path).st_mode)


class SwapAndRestoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = private_temp_directory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "private"
        self.root.mkdir(mode=0o700)
        self.path = self.root / "accounts.sqlite3"
        env = patch.dict(os.environ, {
            "NEPSE_PRIVATE_DB": str(self.path),
            "NEPSE_PORTFOLIO_DB": str(self.root / "portfolios.sqlite3"),
            "NEPSE_PRIVATE_DB_ALLOW_SHARED_PARENT": "1",
        })
        env.start()
        self.addCleanup(env.stop)

    def test_a_to_b_to_a_substitution_is_refused_after_connect(self):
        with self.tmp:
            path = self.path
            victim = self.base / "attacker.sqlite3"

            set_watchlist("alice", ["NABIL"])

            attacker = sqlite3.connect(victim)
            attacker.execute(
                "CREATE TABLE watchlists (owner TEXT NOT NULL, symbol TEXT NOT NULL,"
                " PRIMARY KEY(owner,symbol))")
            attacker.execute("INSERT INTO watchlists VALUES ('alice','EVIL')")
            attacker.commit()
            attacker.close()
            victim_size = victim.stat().st_size

            real_connect = sqlite3.connect
            hidden = self.root / "accounts.hidden"
            inode_before = os.stat(path)
            swapped = {"done": False}

            def swapping_connect(target, *args, **kwargs):
                if Path(target) != path:
                    return real_connect(target, *args, **kwargs)
                os.rename(path, hidden)          # A out of the way
                os.rename(victim, path)          # B in place of A
                connection = real_connect(target, *args, **kwargs)
                os.rename(path, victim)          # B back where it came from
                os.rename(hidden, path)          # A restored under its name
                swapped["done"] = True
                return connection

            with patch("app.private_accounts.sqlite3.connect",
                       side_effect=swapping_connect):
                with self.assertRaises(PrivatePathError):
                    watchlist("alice")
            self.assertTrue(swapped["done"])

            # The finding behind the correction: after the restore the
            # original device/inode are back, so a pathname-only inode check
            # cannot distinguish this from "nothing happened". The descriptor
            # target check refuses because the connection opened B, not A.
            inode_after = os.stat(path)
            self.assertEqual(
                (inode_before.st_dev, inode_before.st_ino),
                (inode_after.st_dev, inode_after.st_ino),
                "restore did not reproduce the original inode")
            # The attacker database received no private rows and was not
            # rewritten (SQLite may have opened it, but no statement ran).
            with sqlite3.connect(victim) as check:
                rows = [r[0] for r in check.execute(
                    "SELECT symbol FROM watchlists WHERE owner='alice'")]
            self.assertEqual(rows, ["EVIL"])
            self.assertEqual(victim.stat().st_size, victim_size)
            # The real store still holds its own row.
            set_watchlist("alice", ["NABIL"])
            self.assertEqual(watchlist("alice"), ["NABIL"])

    def test_swap_visible_only_after_connect_without_restore_is_refused(self):
        with self.tmp:
            path = self.root / "portfolios.sqlite3"
            victim = self.base / "attacker.sqlite3"
            portfolio_service.create_portfolio("alice", "REAL")
            real_connect = sqlite3.connect
            hidden = self.root / "portfolios.hidden"

            def swapping_connect(target, *args, **kwargs):
                if Path(target) != path:
                    return real_connect(target, *args, **kwargs)
                os.rename(path, hidden)
                victim.write_bytes(b"SQLite format 3\x00")
                os.rename(victim, path)
                return real_connect(target, *args, **kwargs)

            with patch("app.portfolio_service.sqlite3.connect",
                       side_effect=swapping_connect):
                with self.assertRaises(Exception):
                    portfolio_service.list_portfolios("alice")


class AncestorAndOwnerTests(unittest.TestCase):
    def test_writable_ancestor_without_sticky_bit_is_refused(self):
        with private_temp_directory() as base:
            open_dir = Path(base) / "shared"
            open_dir.mkdir()
            os.chmod(open_dir, 0o777)
            with self.assertRaises(PrivatePathError) as raised:
                prepare_private_sqlite(open_dir / "private" / "store.sqlite3")
            self.assertIn("ancestor", str(raised.exception))
            self.assertFalse((open_dir / "private").exists())

    def test_sticky_writable_ancestor_is_accepted(self):
        with private_temp_directory() as base:
            sticky = Path(base) / "tmp-like"
            sticky.mkdir()
            os.chmod(sticky, 0o1777)
            path = prepare_private_sqlite(sticky / "private" / "store.sqlite3")
            self.assertEqual(mode_of(path), 0o600)

    def test_symlinked_ancestor_is_refused(self):
        with private_temp_directory() as base:
            real = Path(base) / "real"
            real.mkdir(mode=0o700)
            link = Path(base) / "link"
            link.symlink_to(real, target_is_directory=True)
            with self.assertRaises(PrivatePathError):
                prepare_private_sqlite(link / "private" / "store.sqlite3")

    def test_directory_owned_by_another_account_is_refused(self):
        # Ownership cannot be transferred to a foreign uid in this sandbox
        # (no CAP_CHOWN), so the check is exercised with a simulated euid. This
        # case is simulated ownership, not a genuine foreign-owner test.
        with private_temp_directory() as base:
            leaf = Path(base) / "leaf"
            leaf.mkdir(mode=0o700)
            with patch("app.private_paths.os.geteuid",
                       return_value=os.geteuid() + 4242):
                with self.assertRaises(PrivatePathError):
                    prepare_private_sqlite(leaf / "store.sqlite3")

    def test_shared_opt_in_still_requires_a_safe_volume(self):
        with private_temp_directory() as base:
            leaf = Path(base) / "volume"
            leaf.mkdir()
            os.chmod(leaf, 0o777)
            with patch.dict(os.environ, {ALLOW_SHARED_PARENT_ENV: "1"}):
                with self.assertRaises(PrivatePathError):
                    prepare_private_sqlite(leaf / "store.sqlite3")


class SidecarAndConcurrencyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = private_temp_directory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / "private"
        self.root.mkdir(mode=0o700)
        env = patch.dict(os.environ, {
            "NEPSE_PRIVATE_DB": str(self.root / "accounts.sqlite3"),
            "NEPSE_PORTFOLIO_DB": str(self.root / "portfolios.sqlite3"),
            "NEPSE_PRIVATE_DB_ALLOW_SHARED_PARENT": "1",
        })
        env.start()
        self.addCleanup(env.stop)

    def test_wal_and_shm_files_are_forced_private(self):
        with private_temp_directory() as base:
            root = Path(base) / "private"
            root.mkdir(mode=0o700)
            path = prepare_private_sqlite(root / "store.sqlite3")
            con = sqlite3.connect(path)
            try:
                self.assertEqual(con.execute("PRAGMA journal_mode=WAL").fetchone()[0],
                                 "wal")
                con.execute("CREATE TABLE t (v TEXT)")
                con.execute("INSERT INTO t VALUES ('private-row')")
                con.commit()
                # WAL/SHM exist only while a connection is open; the last
                # close checkpoints and removes them.
                for suffix in ("-wal", "-shm"):
                    sidecar = Path(str(path) + suffix)
                    self.assertTrue(sidecar.exists(), suffix)
                    os.chmod(sidecar, 0o666)
                    secure_sidecars(path)
                    self.assertEqual(mode_of(sidecar), 0o600, suffix)
            finally:
                con.close()

    def test_journal_symlink_is_refused_and_target_untouched(self):
        with private_temp_directory() as base:
            root = Path(base) / "private"
            root.mkdir(mode=0o700)
            path = prepare_private_sqlite(root / "store.sqlite3")
            target = Path(base) / "unrelated.txt"
            target.write_text("keep")
            os.chmod(target, 0o644)
            os.symlink(target, Path(str(path) + "-journal"))
            with self.assertRaises(PrivatePathError):
                secure_sidecars(path)
            self.assertEqual(mode_of(target), 0o644)

    def test_concurrent_initialization_of_one_new_store(self):
        with self.tmp:
            path = self.root / "accounts.sqlite3"
            errors = []

            def worker(index):
                try:
                    for attempt in range(3):
                        try:
                            set_watchlist("owner", [f"S{index}"])
                            watchlist("owner")
                            return
                        except Exception:
                            if attempt == 2:
                                raise
                except Exception as exc:  # pragma: no cover - reported below
                    errors.append(exc)

            threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
            self.assertEqual(errors, [])
            self.assertEqual(mode_of(path), 0o600)
            # A watchlist replacement is last-writer-wins by contract, so any
            # one worker symbol may remain; the store must stay usable.
            remaining = watchlist("owner")
            self.assertEqual(len(remaining), 1)
            self.assertRegex(remaining[0], r"^S[0-7]$")

    def test_backup_of_a_live_private_store_keeps_rows_and_mode(self):
        with self.tmp:
            path = self.root / "portfolios.sqlite3"
            portfolio_service.create_portfolio("alice", "LIVE")
            writes = []

            def writer():
                for index in range(10):
                    writes.append(portfolio_service.create_portfolio(
                        "alice", f"book-{index}")["id"])

            ready = threading.Event()
            release = threading.Event()

            def coordinated_writer():
                for index in range(10):
                    writes.append(portfolio_service.create_portfolio(
                        "alice", f"book-{index}")["id"])
                    if index == 0:
                        ready.set()
                        release.wait(5)

            thread = threading.Thread(target=coordinated_writer)
            thread.start()
            self.assertTrue(ready.wait(10))
            source = sqlite3.connect(path)
            backup_path = self.root / "backup.sqlite3"
            target = sqlite3.connect(backup_path)
            try:
                source.backup(target)
            finally:
                target.close()
                source.close()
            release.set()
            thread.join()
            self.assertEqual(len(writes), 10)
            os.chmod(backup_path, 0o644)
            prepared = prepare_private_sqlite(backup_path)
            self.assertEqual(mode_of(prepared), 0o600)
            with sqlite3.connect(prepared) as check:
                names = {r[0] for r in check.execute(
                    "SELECT name FROM portfolios WHERE owner='alice'")}
            self.assertIn("LIVE", names)
            self.assertTrue(names <= {"LIVE"} | {f"book-{i}" for i in range(10)})


if __name__ == "__main__":
    unittest.main()
