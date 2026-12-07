"""Bounded private-store concurrency qualification on synthetic databases."""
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
from app.private_paths import private_store_session_guard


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


    def test_concurrent_account_portfolio_benchmark(self):
        # Synthetic local benchmark: report latency/throughput without flaky
        # wall-clock pass thresholds. Every operation is checked for correctness.
        workers = 8
        iterations = 12
        samples = []
        sample_lock = threading.Lock()

        def worker(index):
            owner = f"bench-{index}"
            local = []
            for n in range(iterations):
                started = time.perf_counter()
                accounts.set_watchlist(owner, ["NABIL", "NICA"])
                accounts.watchlist(owner)
                portfolios.create_portfolio(owner, f"bench-{n}")
                portfolios.list_portfolios(owner)
                local.append((time.perf_counter() - started) * 1000)
            with sample_lock:
                samples.extend(local)
            return len(portfolios.list_portfolios(owner))

        started = time.perf_counter()
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results = list(pool.map(worker, range(workers)))
        elapsed = time.perf_counter() - started
        self.assertEqual(results, [iterations] * workers)
        self.assertEqual(len(samples), workers * iterations)
        ordered = sorted(samples)
        p50 = ordered[len(ordered) // 2]
        p95 = ordered[min(len(ordered) - 1, int(len(ordered) * 0.95))]
        operations = workers * iterations * 4
        print(
            "PRIVATE_STORE_BENCHMARK "
            f"workers={workers} iterations={iterations} "
            f"operations={operations} elapsed_s={elapsed:.4f} "
            f"throughput_ops_s={operations / elapsed:.2f} "
            f"batch_p50_ms={p50:.2f} batch_p95_ms={p95:.2f}"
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
