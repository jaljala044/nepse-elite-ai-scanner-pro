"""P0-02/03 — runtime cache: cold/warm/expired, failure, coalescing,
and tamper-miss behaviour for the pinned research runtimes."""
import os
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import runtime_cache as rc  # noqa: E402
from app import p346_broker_runtime as br  # noqa: E402


class TestGetOrCompute(unittest.TestCase):

    def setUp(self):
        rc._store.clear()
        rc._store_order.clear()
        rc._inflight.clear()
        self.addCleanup(rc._store.clear)
        self.addCleanup(rc._store_order.clear)
        self.addCleanup(rc._inflight.clear)

    def test_cold_then_warm_single_compute(self):
        calls = []
        fn = lambda: calls.append(1) or {"v": len(calls)}
        self.assertEqual(rc.get_or_compute("k1", fn, ttl=60)["v"], 1)
        self.assertEqual(rc.get_or_compute("k1", fn, ttl=60)["v"], 1)
        self.assertEqual(len(calls), 1)

    def test_expired_cache_recomputes(self):
        calls = []
        fn = lambda: calls.append(1) or len(calls)
        rc.get_or_compute("k2", fn, ttl=0.05)
        time.sleep(0.08)
        self.assertEqual(rc.get_or_compute("k2", fn, ttl=0.05), 2)
        self.assertEqual(len(calls), 2)

    def test_upstream_failure_coalesced_then_retried(self):
        state = {"fail": True, "calls": 0}

        def fn():
            state["calls"] += 1
            if state["fail"]:
                raise OSError("upstream down")
            return "ok"

        with self.assertRaises(OSError):
            rc.get_or_compute("k3", fn, ttl=60)
        # failure is negative-cached briefly: immediate retry does not
        # stampede the upstream again
        with self.assertRaises(OSError):
            rc.get_or_compute("k3", fn, ttl=60)
        self.assertEqual(state["calls"], 1)
        time.sleep(rc.NEGATIVE_TTL + 0.1)
        state["fail"] = False
        self.assertEqual(rc.get_or_compute("k3", fn, ttl=60), "ok")
        self.assertEqual(rc.get_or_compute("k3", fn, ttl=60), "ok")
        self.assertEqual(state["calls"], 2)

    def test_concurrent_identical_calls_coalesce(self):
        calls = []
        gate = threading.Event()

        def fn():
            calls.append(1)
            gate.wait(5)
            return "done"

        results = []

        def worker():
            results.append(rc.get_or_compute("k4", fn, ttl=60))

        threads = [threading.Thread(target=worker) for _ in range(16)]
        for t in threads:
            t.start()
        time.sleep(0.2)
        gate.set()
        for t in threads:
            t.join(10)
        self.assertEqual(results, ["done"] * 16)
        self.assertEqual(len(calls), 1)

    def test_concurrent_failure_releases_all_waiters(self):
        calls = []
        gate = threading.Event()

        def fn():
            calls.append(1)
            gate.wait(5)
            raise RuntimeError("boom")

        errors = []

        def worker():
            try:
                rc.get_or_compute("k5", fn, ttl=60)
            except RuntimeError:
                errors.append(1)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        time.sleep(0.2)
        gate.set()
        for t in threads:
            t.join(10)
        self.assertEqual(len(errors), 8)
        # single-flight: one computation served all waiters; the brief
        # negative cache prevents a retry storm
        self.assertEqual(len(calls), 1)


class TestPinnedRuntimeCacheIntegration(unittest.TestCase):
    """Warm cache must still miss on artifact change (tamper)."""

    def setUp(self):
        rc._store.clear()
        rc._store_order.clear()
        rc._inflight.clear()

    def test_p346_tamper_misses_warm_cache(self):
        first = br.window_report("1M")
        self.assertEqual(first["status"], "RESEARCH_ONLY")
        target = br.ROOT / "p346_broker_window_exact_2026-12-04.csv"
        raw = target.read_bytes()
        # same-length in-place mutation keeps size; mtime still moves
        mutated = raw[:-1] + bytes([raw[-1] ^ 0xFF])
        target.write_bytes(mutated)
        try:
            second = br.window_report("1M")
            self.assertNotEqual(second["status"], "RESEARCH_ONLY")
            self.assertIn("broker_artifact_rejected", second["reason"])
        finally:
            target.write_bytes(raw)
        # restored bytes verify again on the next miss
        third = br.window_report("1M")
        self.assertEqual(third["status"], "RESEARCH_ONLY")

    def test_p346_warm_repeat_is_cached(self):
        a = br.window_report("1W")
        b = br.window_report("1W")
        self.assertIs(a, b)  # same cached object, no recompute


if __name__ == "__main__":
    unittest.main()
