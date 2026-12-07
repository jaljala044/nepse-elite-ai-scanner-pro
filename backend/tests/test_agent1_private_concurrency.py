"""Bounded private-store concurrency qualification on synthetic databases."""
import math
import os
import sqlite3
import subprocess
import sys
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from tests.private_store_fixtures import private_temp_directory
from app import portfolio_service as portfolios, private_accounts as accounts
from app import private_paths
from app.private_paths import PrivatePathError, private_store_session_guard


class PrivateConcurrencyTests(unittest.TestCase):
    def setUp(self):
        tmp = private_temp_directory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, {
            "NEPSE_PRIVATE_DB": str(self.root / "accounts.sqlite3"),
            "NEPSE_PORTFOLIO_DB": str(self.root / "portfolios.sqlite3"),
            "NEPSE_PRIVATE_DB_ALLOW_SHARED_PARENT": "",
        })
        env.start()
        self.addCleanup(env.stop)

    def test_simultaneous_cold_initialization_and_mixed_operations(self):
        barrier = threading.Barrier(16, timeout=15)
        def worker(i):
            owner = f"synthetic-{i}"
            barrier.wait()
            if i % 2:
                accounts.set_watchlist(owner, ["NABIL"])
                return accounts.watchlist(owner)
            portfolios.create_portfolio(owner, "synthetic")
            return len(portfolios.list_portfolios(owner))
        with ThreadPoolExecutor(max_workers=16) as pool:
            futures = [pool.submit(worker, i) for i in range(16)]
            self.assertEqual([f.result(timeout=30) for f in futures],
                             [1, ["NABIL"]] * 8)
        for i in range(16):
            owner = f"synthetic-{i}"
            self.assertEqual(accounts.watchlist(owner), ["NABIL"] if i % 2 else [])
            self.assertEqual(len(portfolios.list_portfolios(owner)), 0 if i % 2 else 1)

    def test_exception_rolls_back_closes_and_releases_guard(self):
        portfolios.list_portfolios("synthetic")
        closed = []
        original = portfolios.close_connection
        def record_close(con):
            original(con)
            closed.append(con)
        with patch.object(portfolios, "close_connection", record_close):
            with self.assertRaisesRegex(RuntimeError, "synthetic rollback"):
                with portfolios._session() as con:
                    con.execute("INSERT INTO portfolios (id,owner,name,created_at,updated_at) VALUES (?,?,?,?,?)",
                                ("id", "synthetic", "synthetic", "t", "t"))
                    raise RuntimeError("synthetic rollback")
        self.assertEqual(len(closed), 1)
        with self.assertRaises(sqlite3.ProgrammingError):
            closed[0].execute("SELECT 1")
        with ThreadPoolExecutor(max_workers=1) as pool:
            self.assertEqual(pool.submit(portfolios.list_portfolios, "synthetic").result(timeout=15), [])

    def test_independent_private_store_sessions_do_not_share_a_global_lock(self):
        # Two unrelated private-store operations must be able to overlap.
        # A session-wide process lock deadlocks this barrier; descriptor
        # attribution and close remain protected by their narrow guards.
        barrier = threading.Barrier(2, timeout=5)
        def worker():
            with private_store_session_guard(self.root / f"independent-{threading.get_ident()}.sqlite3"):
                barrier.wait()
                return True
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(worker) for _ in range(2)]
            self.assertEqual([future.result(timeout=8) for future in futures],
                             [True, True])

    def test_nested_guard_and_connection_lifecycle(self):
        accounts.set_watchlist("synthetic", ["NABIL"])
        portfolios.create_portfolio("synthetic", "synthetic")
        self.assertEqual(accounts.watchlist("synthetic"), ["NABIL"])
        self.assertEqual(len(portfolios.list_portfolios("synthetic")), 1)


    def test_hard_link_alias_and_original_are_refused(self):
        owner = "synthetic"
        self.assertEqual(accounts.set_watchlist(owner, ["NABIL"]), ["NABIL"])
        store = Path(os.environ["NEPSE_PRIVATE_DB"])
        alias = self.root / "alias.sqlite3"
        os.link(store, alias)
        with self.assertRaisesRegex(PrivatePathError, "exactly one hard link"):
            accounts.set_watchlist(owner, ["NICA"])
        with patch.dict(os.environ, {"NEPSE_PORTFOLIO_DB": str(alias)}):
            with self.assertRaisesRegex(PrivatePathError, "exactly one hard link"):
                portfolios.create_portfolio(owner, "synthetic")
        alias.unlink()
        self.assertEqual(accounts.watchlist(owner), ["NABIL"])

    def test_queued_session_refuses_replacement_and_releases_registry(self):
        store = Path(os.environ["NEPSE_PORTFOLIO_DB"])
        replacement = self.root / "replacement.sqlite3"
        replacement.touch(mode=0o600)
        before = replacement.read_bytes()
        with ThreadPoolExecutor(max_workers=1) as pool:
            with private_store_session_guard(store) as (_, identity):
                key = (identity.device, identity.inode)
                queued = pool.submit(portfolios.list_portfolios, "synthetic")
                deadline = time.monotonic() + 5
                while time.monotonic() < deadline:
                    with private_paths._STORE_SESSION_LOCKS_GUARD:
                        if private_paths._STORE_SESSION_LOCKS[key].users == 2:
                            break
                    time.sleep(0.001)
                else:
                    self.fail("portfolio session did not queue on the pinned inode")
                store.rename(self.root / "original.sqlite3")
                replacement.rename(store)
                with self.assertRaisesRegex(PrivatePathError, "replaced during a session"):
                    portfolios.list_portfolios("synthetic")
            with self.assertRaisesRegex(PrivatePathError, "replaced after verification"):
                queued.result(timeout=10)
        self.assertEqual(store.read_bytes(), before)
        self.assertNotIn(key, private_paths._STORE_SESSION_LOCKS)

    def test_concurrent_ledger_replays_oversells_and_integrity(self):
        owner = "synthetic"
        portfolio = portfolios.create_portfolio(owner, "synthetic")["id"]

        def parallel(operation):
            barrier = threading.Barrier(8, timeout=10)

            def worker(index):
                barrier.wait()
                return operation(index)

            with ThreadPoolExecutor(max_workers=8) as pool:
                return list(pool.map(worker, range(8)))

        def buy(_):
            return portfolios.add_transaction(
                owner, portfolio, symbol="NABIL", side="BUY", quantity=8,
                price=100, trade_date="2026-01-01", idempotency_key="one-buy",
            )["id"]

        def sell(index):
            try:
                portfolios.add_transaction(
                    owner, portfolio, symbol="NABIL", side="SELL", quantity=2,
                    price=125, fees=1, trade_date="2026-01-02",
                    idempotency_key=f"sell-{index}",
                )
            except ValueError as error:
                self.assertIn("sell quantity exceeds available shares", str(error))
                return False
            return True

        self.assertEqual(len(set(parallel(buy))), 1)
        self.assertEqual(sum(parallel(sell)), 4)
        self.assertIsNone(portfolios.portfolio_transactions("another-owner", portfolio))
        positions = portfolios.portfolio_positions(owner, portfolio)
        self.assertEqual(len(positions), 1)
        self.assertEqual(positions[0]["quantity"], "0")
        self.assertEqual(positions[0]["cost_basis"], "0")
        self.assertEqual(positions[0]["realized_pnl"], "196")
        with portfolios._session() as con:
            sequences = con.execute(
                "SELECT ledger_sequence FROM portfolio_transactions ORDER BY ledger_sequence"
            ).fetchall()
            self.assertEqual([row[0] for row in sequences], [1, 2, 3, 4, 5])
            self.assertEqual(con.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(con.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_concurrent_account_portfolio_benchmark(self):
        # One sample per service call. A fresh fixture per workload keeps
        # histories comparable. There are no wall-clock success thresholds.
        workers = 8
        iterations = 24
        for workload in ("read", "write", "mixed"):
            with self.subTest(workload=workload), patch.dict(os.environ, {
                "NEPSE_PRIVATE_DB": str(self.root / f"{workload}-accounts.sqlite3"),
                "NEPSE_PORTFOLIO_DB": str(self.root / f"{workload}-portfolios.sqlite3"),
            }):
                self._benchmark(workload, workers, iterations)

    def _benchmark(self, workload, workers, iterations):
        accounts.set_watchlist("bootstrap", ["NABIL"])
        portfolios.create_portfolio("bootstrap", "synthetic")
        barrier = threading.Barrier(workers, timeout=15)

        def worker(index):
            owner = f"bench-{index}"
            if index % 2:
                read = lambda: accounts.watchlist(owner)
                write = lambda: accounts.set_watchlist(owner, ["NABIL"])
                expected_read = [] if workload == "read" else ["NABIL"]
            else:
                read = lambda: portfolios.list_portfolios(owner)
                write = lambda: portfolios.create_portfolio(owner, "synthetic")
            if workload == "mixed":
                write()
            barrier.wait()
            samples = []
            for iteration in range(iterations):
                reading = workload == "read" or (workload == "mixed" and iteration % 2 == 0)
                started = time.perf_counter()
                result = read() if reading else write()
                samples.append((time.perf_counter() - started) * 1000)
                if index % 2:
                    self.assertEqual(result, expected_read if reading else ["NABIL"])
                elif reading:
                    expected = 0 if workload == "read" else 1 + iteration // 2
                    self.assertEqual(len(result), expected)
                else:
                    self.assertTrue(result["id"])
            return samples

        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            ordered = sorted(sample for result in pool.map(worker, range(workers)) for sample in result)
        elapsed = time.perf_counter() - started
        operations = workers * iterations
        self.assertEqual(len(ordered), operations)
        p50 = ordered[math.ceil(operations * 0.50) - 1]
        p95 = ordered[math.ceil(operations * 0.95) - 1]
        print(
            "PRIVATE_STORE_BENCHMARK "
            f"workload={workload} workers={workers} operations={operations} "
            f"throughput_ops_s={operations / elapsed:.2f} p50_ms={p50:.2f} p95_ms={p95:.2f}"
        )

    def test_cross_process_shared_store(self):
        portfolios.list_portfolios("bootstrap")
        accounts.watchlist("bootstrap")
        script = """
import sys
from app import portfolio_service as p, private_accounts as a
owner = sys.argv[1]
for i in range(8):
    p.create_portfolio(owner, "synthetic")
    a.set_watchlist(owner, ["NABIL"])
assert len(p.list_portfolios(owner)) == 8
assert a.watchlist(owner) == ["NABIL"]
"""
        workers = [subprocess.Popen([sys.executable, "-c", script, f"worker-{i}"],
                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                   for i in range(4)]
        try:
            for worker in workers:
                out, err = worker.communicate(timeout=45)
                self.assertEqual(worker.returncode, 0, err[-2000:])
        finally:
            for worker in workers:
                if worker.poll() is None:
                    worker.kill()
                worker.communicate()
        for i in range(4):
            self.assertEqual(len(portfolios.list_portfolios(f"worker-{i}")), 8)
            self.assertEqual(accounts.watchlist(f"worker-{i}"), ["NABIL"])


if __name__ == "__main__":
    unittest.main()
