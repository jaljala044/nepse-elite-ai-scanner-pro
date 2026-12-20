"""Synthetic-only migration and rollback qualification for private watchlists.

No production paths are accepted. Every database is inside a temporary directory.
The rollback model preserves the new database binding while changing application
code; it never restores a stale snapshot over newer writes.
"""
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from app.private_accounts import set_watchlist, watchlist
from app import portfolio_service


def snapshot(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("database integrity check failed")
        return db.execute(
            "SELECT owner, symbol FROM watchlists ORDER BY owner, symbol"
        ).fetchall()


def synthetic_backup(source, destination):
    """Exercise SQLite backup semantics in a private temporary directory."""
    if not source.is_file():
        raise ValueError("source missing")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("destination already exists")
    expected = snapshot(source)
    fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
        with closing(sqlite3.connect(destination)) as dst:
            src.backup(dst)
    if snapshot(destination) != expected or snapshot(source) != expected:
        raise AssertionError("snapshot mismatch")
    return expected


def backup_database(source, destination):
    """Back up any SQLite store without replacing an existing destination."""
    if not source.is_file():
        raise ValueError("source missing")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError("destination already exists")
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
        if src.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("source database integrity check failed")
        fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        with closing(sqlite3.connect(destination)) as dst:
            src.backup(dst)
    with closing(sqlite3.connect(destination.as_uri() + "?mode=ro", uri=True)) as restored:
        if restored.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("restored database integrity check failed")
    return destination


class SQLiteMigrationDrillTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.source = root / "legacy.sqlite3"
        self.destination = root / "volume.sqlite3"
        with patch.dict(os.environ, {"NEPSE_PRIVATE_DB": str(self.source)}):
            set_watchlist("owner-a", ["NABIL", "SHIVM"])
            set_watchlist("owner-b", ["NABIL", "API"])

    def test_migration_preserves_original_and_owner_isolation(self):
        before = self.source.read_bytes()
        expected = snapshot(self.source)
        self.assertEqual(synthetic_backup(self.source, self.destination), expected)
        self.assertEqual(snapshot(self.destination), expected)
        self.assertEqual(self.source.read_bytes(), before)
        with patch.dict(os.environ, {"NEPSE_PRIVATE_DB": str(self.destination)}):
            self.assertEqual(watchlist("owner-a"), ["NABIL", "SHIVM"])
            self.assertEqual(watchlist("owner-b"), ["API", "NABIL"])
            self.assertEqual(watchlist("other-owner"), [])

    def test_existing_destination_is_never_overwritten(self):
        self.destination.write_bytes(b"retained")
        with self.assertRaises(FileExistsError):
            synthetic_backup(self.source, self.destination)
        self.assertEqual(self.destination.read_bytes(), b"retained")

    def test_missing_or_corrupt_source_does_not_create_destination(self):
        for source in (self.source.with_name("missing.db"),
                       self.source.with_name("corrupt.db")):
            if source.name == "corrupt.db":
                source.write_bytes(b"not a database")
            with self.subTest(source=source.name):
                with self.assertRaises((ValueError, sqlite3.DatabaseError)):
                    synthetic_backup(source, self.destination)
                self.assertFalse(self.destination.exists())

    def test_rollback_binding_retains_post_migration_writes(self):
        synthetic_backup(self.source, self.destination)
        original = snapshot(self.source)
        with patch.dict(os.environ, {"NEPSE_PRIVATE_DB": str(self.destination)}):
            set_watchlist("owner-a", ["UPPER"])
        # Simulate rollback retaining the new configuration, not the old data.
        with patch.dict(os.environ, {"NEPSE_PRIVATE_DB": str(self.destination)}):
            self.assertEqual(watchlist("owner-a"), ["UPPER"])
            self.assertEqual(watchlist("owner-b"), ["API", "NABIL"])
        self.assertEqual(snapshot(self.source), original)

    def test_backup_includes_committed_wal_records(self):
        with closing(sqlite3.connect(self.source)) as writer:
            writer.execute("PRAGMA journal_mode=WAL")
            writer.execute("INSERT INTO watchlists VALUES (?, ?)", ("owner-c", "NBL"))
            writer.commit()
            expected = synthetic_backup(self.source, self.destination)
            self.assertIn(("owner-c", "NBL"), expected)
            self.assertEqual(snapshot(self.destination), expected)


    def test_portfolio_ledger_backup_restore_preserves_transactions_and_retry_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "portfolio.sqlite3"
            destination = root / "restored-portfolio.sqlite3"
            env = {"NEPSE_PORTFOLIO_DB": str(source)}
            with patch.dict(os.environ, env):
                # Exercise the committed WAL path before backup.
                with closing(sqlite3.connect(source)) as writer:
                    writer.execute("PRAGMA journal_mode=WAL")
                portfolio = portfolio_service.create_portfolio("owner-a", "Backup fixture")
                transaction = portfolio_service.add_transaction(
                    "owner-a", portfolio["id"], symbol="NABIL", side="BUY",
                    quantity="25", price="500", fees="12.50",
                    trade_date="2026-12-18", idempotency_key="backup-retry-1",
                )
                expected_transactions = portfolio_service.portfolio_transactions(
                    "owner-a", portfolio["id"]
                )
                expected_positions = portfolio_service.portfolio_positions(
                    "owner-a", portfolio["id"]
                )
                backup_database(source, destination)

            with patch.dict(os.environ, {"NEPSE_PORTFOLIO_DB": str(destination)}):
                self.assertEqual(
                    portfolio_service.portfolio_transactions("owner-a", portfolio["id"]),
                    expected_transactions,
                )
                self.assertEqual(
                    portfolio_service.portfolio_positions("owner-a", portfolio["id"]),
                    expected_positions,
                )
                recovered = portfolio_service.transaction_by_idempotency_key(
                    "owner-a", "backup-retry-1"
                )
                self.assertEqual(recovered["id"], transaction["id"])
                self.assertEqual(
                    portfolio_service.portfolio_transactions("owner-b", portfolio["id"]),
                    None,
                )
            self.assertTrue(source.is_file())
            self.assertTrue(destination.is_file())


if __name__ == "__main__":
    unittest.main()
