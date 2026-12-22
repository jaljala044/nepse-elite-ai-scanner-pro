import os
import stat
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

from app.private_accounts import watchlist, set_watchlist


class PrivateAccountsTests(unittest.TestCase):
    def test_isolation(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(
            os.environ, {"NEPSE_PRIVATE_DB": str(Path(directory) / "accounts.db")}
        ):
            self.assertEqual(set_watchlist("a", ["AAA", "AAA"]), ["AAA"])
            self.assertEqual(watchlist("b"), [])
            set_watchlist("b", ["BBB"])
            self.assertEqual(watchlist("a"), ["AAA"])
            self.assertEqual(watchlist("b"), ["BBB"])

    def test_database_and_parent_permissions_are_private(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "private" / "accounts.db"
            with patch.dict(os.environ, {"NEPSE_PRIVATE_DB": str(database)}):
                self.assertEqual(set_watchlist("owner", ["NABIL"]), ["NABIL"])
            self.assertEqual(stat.S_IMODE(database.parent.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(database.stat().st_mode), 0o600)

    @unittest.skipUnless(hasattr(os, "O_NOFOLLOW"), "O_NOFOLLOW is unavailable")
    def test_symlink_database_is_rejected_without_touching_target(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            target = root / "retained.db"
            target.write_bytes(b"preserve-this-file")
            link = root / "accounts.db"
            link.symlink_to(target)
            with patch.dict(os.environ, {"NEPSE_PRIVATE_DB": str(link)}):
                with self.assertRaises(OSError):
                    watchlist("owner")
            self.assertEqual(target.read_bytes(), b"preserve-this-file")


if __name__ == "__main__":
    unittest.main()
