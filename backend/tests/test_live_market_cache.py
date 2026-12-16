"""Cache-integrity tests for the live-market TTL/single-flight layer.

Covers QA-A9-02 T04: single-flight exception recovery, negative-cache
expiry, concurrent readers, bounded memory, refresh consistency and
honest stale labels. No network — subprocess.run is mocked.
"""
import json
from datetime import datetime
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import live_market as lm  # noqa: E402


class _Proc:
    def __init__(self, payload=None, rc=0, stderr=b""):
        self.returncode = rc
        self.stdout = (json.dumps(payload).encode()
                       if payload is not None else b"")
        self.stderr = stderr


def _ok(payload):
    return _Proc(payload)


def _fail(msg="boom"):
    return _Proc(rc=1, stderr=msg.encode())


class CacheIsolation:
    """Reset module-level cache state around each test."""

    def setUp(self):
        lm._cache.clear()
        lm._errors.clear()
        lm._provenance.clear()
        lm._neg_cache.clear()
        lm._fetch_locks.clear()
        lm._freshness_memo.update({"rows": None, "value": None})
        lm._last_refresh_attempt = 0.0

    def tearDown(self):
        self.setUp()


class SingleFlightTests(CacheIsolation, unittest.TestCase):
    PATH = "market/status.json"

    def test_concurrent_cold_callers_share_one_fetch(self):
        calls = []

        def fake_run(cmd, **kw):
            calls.append(cmd)
            time.sleep(0.05)
            return _ok({"is_open": True})

        with mock.patch.object(lm.subprocess, "run",
                               side_effect=fake_run):
            results = []
            threads = [threading.Thread(
                target=lambda: results.append(lm._get(self.PATH, 45.0)))
                for _ in range(16)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual(len(calls), 1)
        self.assertTrue(all(r[1] is None for r in results))
        self.assertEqual(len({id(r[0]) for r in results}), 1)

    def test_exception_recovery_next_caller_succeeds(self):
        seq = [_fail("down"), _ok({"is_open": True})]
        with mock.patch.object(lm.subprocess, "run",
                               side_effect=seq):
            data, err, _ = lm._get(self.PATH, 45.0)
            self.assertIsNone(data)
            self.assertIn("down", err)
            # forced refresh bypasses the negative cache
            data, err, _ = lm._get(self.PATH, 0.0)
            self.assertEqual(data, {"is_open": True})
            self.assertIsNone(err)

    def test_lock_released_after_failure(self):
        # a failed fetch must not wedge the per-path lock
        with mock.patch.object(lm.subprocess, "run",
                               side_effect=[_fail(), _ok({"x": 1})]):
            lm._get(self.PATH, 45.0)
            data, err, _ = lm._get(self.PATH, 0.0)
            self.assertEqual(data, {"x": 1})
            self.assertIsNone(err)


class NegativeCacheTests(CacheIsolation, unittest.TestCase):
    PATH = "market/status.json"

    def test_neg_cache_suppresses_refetch_within_ttl(self):
        calls = []

        def fake_run(cmd, **kw):
            calls.append(cmd)
            return _fail("down")

        with mock.patch.object(lm.subprocess, "run",
                               side_effect=fake_run):
            lm._get(self.PATH, 45.0)
            lm._get(self.PATH, 45.0)
            lm._get(self.PATH, 45.0)
        self.assertEqual(len(calls), 1)

    def test_neg_cache_expires_and_retries(self):
        calls = []

        def fake_run(cmd, **kw):
            calls.append(cmd)
            return _fail("down")

        with mock.patch.object(lm.subprocess, "run",
                               side_effect=fake_run):
            lm._get(self.PATH, 45.0)
            lm._neg_cache[self.PATH] = (
                time.monotonic() - lm.NEG_TTL - 0.1, "old")
            lm._get(self.PATH, 45.0)
        self.assertEqual(len(calls), 2)

    def test_success_clears_negative_marker(self):
        with mock.patch.object(lm.subprocess, "run",
                               side_effect=[_fail(), _ok({"ok": 1})]):
            lm._get(self.PATH, 45.0)
            self.assertIn(self.PATH, lm._neg_cache)
            lm._get(self.PATH, 0.0)
            self.assertNotIn(self.PATH, lm._neg_cache)
            self.assertNotIn(self.PATH, lm._errors)

    def test_forced_refresh_bypasses_neg_cache(self):
        calls = []

        def fake_run(cmd, **kw):
            calls.append(cmd)
            return _ok({"v": len(calls)})

        with mock.patch.object(lm.subprocess, "run",
                               side_effect=fake_run):
            lm._get(self.PATH, 0.0)          # ttl<=0: no neg marker
            lm._neg_cache[self.PATH] = (time.monotonic(), "x")
            lm._get(self.PATH, 0.0)          # forced: bypasses neg
        self.assertEqual(len(calls), 2)


class StaleFallbackTests(CacheIsolation, unittest.TestCase):
    PATH = "market/status.json"

    def _seed_cache(self):
        lm._cache[self.PATH] = (time.monotonic() - 100.0,
                                {"is_open": True})

    def test_failed_refresh_serves_stale_with_error(self):
        self._seed_cache()
        with mock.patch.object(lm.subprocess, "run",
                               return_value=_fail("down")):
            data, err, age = lm._get(self.PATH, 45.0)
        self.assertEqual(data, {"is_open": True})
        self.assertIn("down", err)
        self.assertGreater(age, 0)

    def test_payload_labels_stale_honestly(self):
        self._seed_cache()
        with mock.patch.object(lm.subprocess, "run",
                               return_value=_fail("down")), \
             mock.patch.object(lm, "_get",
                               wraps=lm._get):
            p = lm._payload("status.json")
        self.assertEqual(p["status"], "ok")
        self.assertTrue(p["degraded"])
        self.assertTrue(p["served_stale"])
        self.assertIn("error", p)

    def test_fresh_payload_not_labelled_degraded(self):
        with mock.patch.object(lm.subprocess, "run",
                               return_value=_ok({"is_open": True})):
            p = lm._payload("status.json")
        self.assertEqual(p["status"], "ok")
        self.assertNotIn("degraded", p)
        self.assertNotIn("served_stale", p)

    def test_unavailable_when_no_stale(self):
        with mock.patch.object(lm.subprocess, "run",
                               return_value=_fail("down")):
            p = lm._payload("status.json")
        self.assertEqual(p["status"], "unavailable")
        self.assertIn("down", p["reason"])


class BoundedMemoryTests(CacheIsolation, unittest.TestCase):
    def test_structures_bounded_by_path_set(self):
        # fetch a fixed set of paths; caches must not grow beyond it
        paths = [f"market/f{i}.json" for i in range(20)]
        with mock.patch.object(lm.subprocess, "run",
                               return_value=_ok({"d": 1})):
            for p in paths:
                lm._get(p, 45.0)
                lm._get(p, 0.0)   # forced refresh variant
        self.assertLessEqual(len(lm._cache), len(paths))
        self.assertLessEqual(len(lm._fetch_locks), len(paths))
        self.assertLessEqual(len(lm._neg_cache), len(paths))

    def test_freshness_memo_single_slot(self):
        rows_a = [{"last_updated": "2026-12-04T10:00:00"}]
        rows_b = [{"last_updated": "2026-12-04T10:01:00"}]
        lm._feed_freshness(rows_a)
        lm._feed_freshness(rows_b)
        self.assertIs(lm._freshness_memo["rows"], rows_b)
        # memoized value returned for identical object
        v1 = lm._feed_freshness(rows_b)
        v2 = lm._feed_freshness(rows_b)
        self.assertEqual(v1, v2)
        self.assertIn("observed_at_utc", v1)
        observed = datetime.fromisoformat(v1["observed_at_utc"])
        self.assertIsNotNone(observed.tzinfo)
        self.assertEqual(v1["observed_at_utc"], v2["observed_at_utc"])
        # mutation of returned dict cannot corrupt memo
        v1["status"] = "tampered"
        self.assertEqual(lm._feed_freshness(rows_b)["status"], "computed")


class RefreshConsistencyTests(CacheIsolation, unittest.TestCase):
    def test_refresh_force_bypasses_ttl_and_neg(self):
        calls = []

        def fake_run(cmd, **kw):
            calls.append(cmd[-1])
            return _ok({"d": 1})

        lm._last_refresh_attempt = time.monotonic()
        # rate limit blocks non-forced refresh
        r = lm.refresh(force=False)
        self.assertFalse(r["refreshed"])
        with mock.patch.object(lm.subprocess, "run",
                               side_effect=fake_run):
            r = lm.refresh(force=True)
        self.assertTrue(r["refreshed"])
        self.assertGreater(len(calls), 0)
        # every market file was fetched exactly once despite warm TTLs
        self.assertEqual(len(calls),
                         len(lm.MARKET_FILES) + len(lm.LOOKUP_FILES))


if __name__ == "__main__":
    unittest.main()
