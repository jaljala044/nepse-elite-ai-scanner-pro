"""Independent application tests: private SQLite stores must not leak handles.

Regression coverage for a reproducible defect: ``with sqlite3.connect(...)``
commits but never closes, so every authenticated watchlist or portfolio request
leaked one file descriptor per call.
"""
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.private_store_fixtures import private_temp_directory
from app import portfolio_service
from app.private_accounts import set_watchlist, watchlist

PROC_FDS = "/proc/self/fd"


def open_descriptors():
    return len(os.listdir(PROC_FDS))


@unittest.skipUnless(os.path.isdir(PROC_FDS), "requires a /proc file descriptor table")
class PrivateStoreConnectionLifecycleTests(unittest.TestCase):
    def _assert_no_leak(self, calls, *, tolerance=2):
        calls()
        baseline = open_descriptors()
        calls()
        self.assertLessEqual(open_descriptors(), baseline + tolerance)

    def test_watchlist_reads_and_writes_do_not_leak_descriptors(self):
        with private_temp_directory() as d, patch.dict(os.environ, {
            "NEPSE_PRIVATE_DB": str(Path(d) / "accounts.sqlite3")
        }):
            def cycle():
                for index in range(20):
                    watchlist("owner-a")
                    set_watchlist("owner-a", [f"AAA{index}"])

            self._assert_no_leak(cycle)

    def test_portfolio_reads_and_writes_do_not_leak_descriptors(self):
        with private_temp_directory() as d, patch.dict(os.environ, {
            "NEPSE_PORTFOLIO_DB": str(Path(d) / "portfolios.sqlite3")
        }):
            def cycle():
                for index in range(20):
                    portfolio_service.list_portfolios("owner-a")
                    portfolio_service.create_portfolio("owner-a", f"book-{index}")

            self._assert_no_leak(cycle)

    def test_repeated_writes_still_persist_after_many_calls(self):
        with private_temp_directory() as d, patch.dict(os.environ, {
            "NEPSE_PRIVATE_DB": str(Path(d) / "accounts.sqlite3")
        }):
            for _ in range(30):
                set_watchlist("owner-a", ["NABIL"])
            self.assertEqual(watchlist("owner-a"), ["NABIL"])
            self.assertEqual(watchlist("owner-b"), [])


if __name__ == "__main__":
    unittest.main()
