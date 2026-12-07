"""Live provisional market layer tests — no network, fixture payloads."""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import live_market as lm  # noqa: E402


class LiveMarketCoreTests(unittest.TestCase):
    def test_schedule_closed_on_friday(self):
        from datetime import datetime
        friday = datetime(2026, 12, 4, 12, tzinfo=lm.NPT)
        day = {"trading_day": False, "basis": "fixture",
               "evidence_status": "fixture", "reason": "non-session"}
        with mock.patch.object(lm, "_npt_now", return_value=friday), \
             mock.patch.object(lm, "_session_day", return_value=day) as session_day:
            sched = lm.market_schedule()
        session_day.assert_called_once_with(friday.date())
        self.assertEqual(sched["npt_date"], "2026-12-04")
        self.assertEqual(sched["scheduled_session"], "CLOSED")
        self.assertEqual(sched["phase"], "HOLIDAY_OR_NON_SESSION")
        self.assertIn("continuous", sched["session_hours_npt"])

    def test_schedule_trading_day_phase_boundaries(self):
        from datetime import datetime
        day = {"trading_day": True, "basis": "fixture",
               "evidence_status": "fixture", "reason": "session"}
        for hour, minute, session, phase in (
            (10, 14, "PRE_OPEN", "PRE_OPEN"),
            (10, 15, "OPEN", "CONTINUOUS_TRADING"),
            (14, 59, "OPEN", "CONTINUOUS_TRADING"),
            (15, 0, "CLOSING", "CLOSING_SESSION"),
            (15, 14, "CLOSING", "CLOSING_SESSION"),
            (15, 15, "CLOSED", "AFTER_CLOSE"),
        ):
            with self.subTest(hour=hour, minute=minute):
                now = datetime(2026, 12, 7, hour, minute, tzinfo=lm.NPT)
                with mock.patch.object(lm, "_npt_now", return_value=now), \
                     mock.patch.object(lm, "_session_day", return_value=day):
                    sched = lm.market_schedule()
                self.assertEqual(sched["scheduled_session"], session)
                self.assertEqual(sched["phase"], phase)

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
                                   "amount": 2000.0, "trades": 1}}):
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
