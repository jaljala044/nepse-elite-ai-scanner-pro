"""Live provisional market layer tests — no network, fixture payloads."""
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import live_market as lm  # noqa: E402

NPT = timezone(timedelta(hours=5, minutes=45))


def npt(year, month, day, hour, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=NPT)


def schedule_at(moment):
    """Schedule at an explicit timestamp with no calendar evidence loaded."""
    with mock.patch.object(lm, "_calendar", return_value={}):
        return lm.market_schedule(moment)


class LiveMarketCoreTests(unittest.TestCase):
    def test_schedule_closed_on_friday(self):
        # 2026-12-04 is a Friday; the post-2026-04-06 regime trades Mon-Fri,
        # so the session is open during the day and closed after 15:15 NPT.
        sched = schedule_at(npt(2026, 12, 4, 12, 0))
        self.assertIn("npt_date", sched)
        self.assertEqual(sched["weekday"], "Friday")
        self.assertTrue(sched["trading_day"])
        self.assertEqual(sched["scheduled_session"], "OPEN")
        self.assertIn("continuous", sched["session_hours_npt"])
        self.assertEqual(sched["phase"], "CONTINUOUS_TRADING")

        after_close = schedule_at(npt(2026, 12, 4, 15, 30))
        self.assertEqual(after_close["scheduled_session"], "CLOSED")
        self.assertEqual(after_close["phase"], "AFTER_CLOSE")

    def test_pre_open_boundary_is_exact(self):
        cases = (
            (npt(2026, 12, 4, 10, 14), "PRE_OPEN", "PRE_OPEN"),
            (npt(2026, 12, 4, 10, 15), "CONTINUOUS_TRADING", "OPEN"),
            (npt(2026, 12, 4, 14, 59), "CONTINUOUS_TRADING", "OPEN"),
            (npt(2026, 12, 4, 15, 0), "CLOSING_SESSION", "CLOSING"),
            (npt(2026, 12, 4, 15, 14), "CLOSING_SESSION", "CLOSING"),
            (npt(2026, 12, 4, 15, 15), "AFTER_CLOSE", "CLOSED"),
        )
        for moment, phase, session in cases:
            with self.subTest(moment=moment.isoformat()):
                sched = schedule_at(moment)
                self.assertEqual(sched["phase"], phase)
                self.assertEqual(sched["scheduled_session"], session)

    def test_saturday_and_sunday_are_closed(self):
        for moment in (npt(2026, 12, 5, 12, 0), npt(2026, 12, 6, 12, 0)):
            with self.subTest(moment=moment.isoformat()):
                sched = schedule_at(moment)
                self.assertFalse(sched["trading_day"])
                self.assertEqual(sched["phase"], "HOLIDAY_OR_NON_SESSION")
                self.assertEqual(sched["scheduled_session"], "CLOSED")

    def test_calendar_holiday_closes_a_weekday(self):
        holiday = {date(2026, 12, 4): {
            "status": "verified_closed",
            "notes": "exchange holiday",
        }}
        with mock.patch.object(lm, "_calendar", return_value=holiday):
            sched = lm.market_schedule(npt(2026, 12, 4, 12, 0))
        self.assertFalse(sched["trading_day"])
        self.assertEqual(sched["session_basis"], "calendar_evidence")
        self.assertEqual(sched["calendar_reason"], "exchange holiday")
        self.assertEqual(sched["scheduled_session"], "CLOSED")

    def test_calendar_evidence_can_open_an_off_regime_day(self):
        exceptional = {date(2026, 12, 5): {
            "status": "verified_exceptional_open",
            "notes": "special Saturday session",
        }}
        with mock.patch.object(lm, "_calendar", return_value=exceptional):
            sched = lm.market_schedule(npt(2026, 12, 5, 11, 0))
        self.assertTrue(sched["trading_day"])
        self.assertEqual(sched["session_basis"], "calendar_evidence")
        self.assertEqual(sched["scheduled_session"], "OPEN")

    def test_naive_timestamp_is_interpreted_as_npt(self):
        sched = lm.market_schedule(datetime(2026, 12, 4, 10, 15))
        self.assertEqual(sched["npt_datetime"], "2026-12-04T10:15:00+05:45")
        self.assertEqual(sched["scheduled_session"], "OPEN")

    def test_utc_timestamp_is_converted_to_npt(self):
        # 04:30 UTC is 10:15 NPT on the same date.
        sched = lm.market_schedule(
            datetime(2026, 12, 4, 4, 30, tzinfo=timezone.utc)
        )
        self.assertEqual(sched["npt_date"], "2026-12-04")
        self.assertEqual(sched["scheduled_session"], "OPEN")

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



    def test_live_market_exposes_source_state_without_quote_rows(self):
        live_payload = {
            "status": "ok", "data": [{"symbol": "NABIL", "last_updated": "2026-12-16T10:00:00"}],
            "degraded": True, "served_stale": True, "error": "sensitive upstream detail",
        }
        payloads = {
            "summary.json": {"status": "unavailable", "reason": "missing"},
            "indices.json": {"status": "unavailable", "reason": "missing"},
            "sector_indices.json": {"status": "unavailable", "reason": "missing"},
            "top_stocks.json": {"status": "unavailable", "reason": "missing"},
            "live.json": live_payload,
            "supply_demand.json": {"status": "unavailable", "reason": "missing"},
        }
        with mock.patch.object(lm, "_payload", side_effect=lambda name: payloads[name]), \
             mock.patch.object(lm, "_monthly_indices", return_value=None), \
             mock.patch.object(lm, "_assembly_key", return_value=("test",)):
            lm._live_assembly.update({"key": None, "payload": None, "body": None})
            result = lm.live_market()
        self.assertEqual(result["live"], {
            "status": "ok", "degraded": True, "served_stale": True,
            "reason": "stale_fallback",
        })
        self.assertNotIn("data", result["live"])
        self.assertNotIn("error", result["live"])
        self.assertIn("observed_at_utc", result["freshness"])

    def test_unavailable_live_source_is_explicit(self):
        payloads = {
            "summary.json": {"status": "unavailable", "reason": "missing"},
            "indices.json": {"status": "unavailable", "reason": "missing"},
            "sector_indices.json": {"status": "unavailable", "reason": "missing"},
            "top_stocks.json": {"status": "unavailable", "reason": "missing"},
            "live.json": {"status": "unavailable", "reason": "timeout"},
            "supply_demand.json": {"status": "unavailable", "reason": "missing"},
        }
        with mock.patch.object(lm, "_payload", side_effect=lambda name: payloads[name]), \
             mock.patch.object(lm, "_monthly_indices", return_value=None), \
             mock.patch.object(lm, "_assembly_key", return_value=("unavailable",)):
            lm._live_assembly.update({"key": None, "payload": None, "body": None})
            result = lm.live_market()
        self.assertEqual(result["live"]["status"], "unavailable")
        self.assertEqual(result["live"]["reason"], "upstream_unavailable")
        self.assertFalse(result["live"]["served_stale"])

    def test_refresh_during_assembly_is_not_cached_as_new_generation(self):
        live_payload = {
            "status": "ok",
            "data": [{"symbol": "NABIL", "last_updated": "2026-12-16T10:00:00"}],
            "degraded": True,
            "served_stale": True,
            "error": "stale upstream snapshot",
        }
        unavailable = {"status": "unavailable", "reason": "missing"}
        payloads = {
            "summary.json": unavailable,
            "indices.json": unavailable,
            "sector_indices.json": unavailable,
            "top_stocks.json": unavailable,
            "live.json": live_payload,
            "supply_demand.json": unavailable,
        }
        lm._live_assembly.update({"key": None, "payload": None, "body": None})
        with mock.patch.object(lm, "_payload",
                               side_effect=lambda name: payloads[name]), \
             mock.patch.object(lm, "_monthly_indices", return_value=None), \
             mock.patch.object(lm, "_assembly_key",
                               side_effect=[("before-refresh",), ("after-refresh",)]):
            result = lm.live_market()
        self.assertTrue(result["live"]["served_stale"])
        self.assertIsNone(lm._live_assembly["key"])
        self.assertIsNone(lm._live_assembly["payload"])

if __name__ == "__main__":
    unittest.main()
