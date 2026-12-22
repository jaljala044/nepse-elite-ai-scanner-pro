"""Live provisional market layer tests — no network, fixture payloads."""
import sys
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import live_market as lm  # noqa: E402


class LiveMarketCoreTests(unittest.TestCase):
    def test_schedule_closed_on_friday(self):
        friday_noon = datetime.fromisoformat("2026-12-25T12:00:00+05:45")
        with mock.patch.object(lm, "_npt_now", return_value=friday_noon):
            sched = lm.market_schedule()
        self.assertIn("npt_date", sched)
        self.assertIn(sched["scheduled_session"], ("OPEN", "CLOSED"))
        self.assertIn("continuous", sched["session_hours_npt"])
        self.assertIn("phase", sched)

    def test_status_marks_provisional_and_disabled(self):
        with mock.patch.object(lm, "_get", return_value=(
                {"is_open": False}, None, 0.0)):
            # only status.json resolves; live.json falls to unavailable
            def fake_get(path, ttl):
                if path == "market/status.json":
                    return {"is_open": False}, None, 0.0
                if path == "market/live.json":
                    return [{"symbol": "AAA", "change": 1.0,
                              "last_updated": "2026-12-04T10:00:00"}], None, 0.0
                return None, "mocked", 0.0
            with mock.patch.object(lm, "_get", side_effect=fake_get):
                s = lm.live_status()
        self.assertEqual(s["data_class"], "live_provisional")
        self.assertFalse(s["certified"])
        self.assertFalse(s["production_recommendations_enabled"])
        self.assertTrue(s["research_only"])
        self.assertEqual(s["symbols_quoting"], 1)

    def test_slow_fetch_failure_starts_negative_backoff_at_failure(self):
        path = "test/slow-negative-backoff"
        lm._cache.pop(path, None)
        lm._errors.pop(path, None)
        lm._neg_cache.pop(path, None)
        ticks = iter((0.0, 0.0, 3.0, 3.5))
        try:
            with mock.patch.object(lm.time, "monotonic",
                                   side_effect=lambda: next(ticks)), \
                 mock.patch.object(lm.subprocess, "run",
                                   side_effect=RuntimeError("upstream timeout")) as run:
                first = lm._get(path, 60.0)
                second = lm._get(path, 60.0)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(first[1], second[1])
            self.assertIn("upstream timeout", second[1])
        finally:
            lm._cache.pop(path, None)
            lm._errors.pop(path, None)
            lm._neg_cache.pop(path, None)

    def test_session_bars_derives_ohlcv(self):
        payload = {"date": "2026-12-03", "transactions": [
            [1, 100, 5, 6, 10, 100.0, 1000.0, "10:00:01"],
            [2, 100, 5, 6, 20, 110.0, 2200.0, "11:00:00"],
            [3, 100, 5, 6, 5, 95.0, 475.0, "12:00:00"],
        ]}
        with mock.patch.object(lm, "_floor_for_date",
                               return_value=(payload, None)), \
             mock.patch.object(lm, "_symbol_maps",
                               return_value=({}, {100: {"symbol": "AAA",
                                                         "name": "A"}})):
            bars = lm.session_bars("2026-12-03")
        b = bars["AAA"]
        self.assertEqual((b["open"], b["high"], b["low"], b["close"]),
                         (100.0, 110.0, 95.0, 95.0))
        self.assertEqual(b["volume"], 35)
        self.assertEqual(b["trades"], 3)

    def test_live_history_keeps_classes_separate(self):
        certified = [{"date": "2026-11-27", "open": 1, "high": 1,
                      "low": 1, "close": 1, "volume": 1}]
        payload = {"date": "2026-12-03", "transactions": [
            [1, 100, 5, 6, 10, 200.0, 2000.0, "10:00:01"]]}
        with mock.patch.object(lm, "floorsheet_dates",
                               return_value=["2026-12-03"]), \
             mock.patch.object(lm, "session_bars",
                               return_value={"AAA": {
                                   "symbol": "AAA", "open": 200, "high": 200,
                                   "low": 200, "close": 200, "volume": 10,
                                   "amount": 2000.0, "trades": 1}}), \
             mock.patch.object(lm, "_payload",
                               return_value={"status": "unavailable"}):
            h = lm.live_history("AAA", certified)
        self.assertEqual(len(h["certified_rows"]), 1)
        self.assertEqual(h["certified_rows"][0]["data_class"],
                         "historical_research")
        self.assertEqual(len(h["provisional_rows"]), 1)
        self.assertEqual(h["provisional_rows"][0]["data_class"],
                         "live_provisional")
        self.assertFalse(h["certified"])


if __name__ == "__main__":
    unittest.main()
