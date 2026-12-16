import unittest
from datetime import date, timedelta
from copy import deepcopy

from app.failed_breakout import (
    Candle, FailedBreakoutConfig, FailedBreakoutEngine, detect_failed_breakouts,
)


def fixture(closes=(), bearish=False):
    values = [(100,101,99,100)] * 2 + [
        (100,110,99,100), (100,104,99,100),
        (100,103,99,100), (110,112,109,111),
    ] + [(c,c+1,c-1,c) for c in closes]
    if bearish:
        values = [(220-o,220-l,220-h,220-c) for o,h,l,c in values]
    rows = []
    for i,(o,h,l,c) in enumerate(values):
        day = (date(2026,1,1)+timedelta(days=i)).isoformat()
        rows.append(dict(session_date=day,open=o,high=h,low=l,close=c,
                         volume=10000,completed=True,available_at=day+"T12:00:00Z"))
    return rows


def scan(rows, *, calendar=None, cutoff=None, decision=None, config=None, eligible=True):
    day = cutoff or rows[-1]["session_date"]
    return detect_failed_breakouts(
        rows, eligible=eligible,
        verified_sessions=calendar if calendar is not None else sorted({r["session_date"] for r in rows}),
        as_of=day, decision_at=decision or day+"T13:00:00Z",
        config=config or FailedBreakoutConfig(continuation_invalidation_pct=5.0),
    )


class FailedBreakoutLifecycleTests(unittest.TestCase):
    def test_pivot_confirmation_and_trigger(self):
        rows = fixture()
        self.assertEqual(scan(rows[:-1])["candidates"], [])
        c = scan(rows)["candidates"][0]
        self.assertEqual(c["state"], "triggered")
        self.assertEqual(c["pivot_confirmed_session"], rows[4]["session_date"])
        self.assertEqual(c["remaining_confirmation_sessions"], 5)

    def test_mirrored_resolution_states(self):
        cases = [
            ([], "triggered"), ([112], "monitoring"),
            ([110], "monitoring"), ([112,109], "failure_confirmed"),
            ([116], "invalidated"),
            ([111,112,111,112,111], "expired"),
            ([111,112,111,112,109], "failure_confirmed"),
        ]
        for bearish in (False,True):
            for closes,state in cases:
                with self.subTest(bearish=bearish,closes=closes):
                    r = scan(fixture(closes,bearish))
                    c = r["candidates"][0]
                    self.assertEqual(c["state"], state)
                    self.assertEqual(c["direction"], "bearish" if bearish else "bullish")
                    self.assertIsNone(r["production_score"])
                    self.assertFalse(r["recommendation_enabled"])
                    self.assertEqual(r["action"], "NO TRADE")

    def test_terminal_state_is_immutable(self):
        for closes in ([109], [116], [111]*5):
            rows = fixture(closes)
            before = scan(rows)["candidates"][0]
            after = scan(fixture([*closes,109,112,108]))["candidates"][0]
            self.assertEqual(before, after)

    def test_prefix_replay_and_future_price_isolation(self):
        rows = fixture([112,109,108])
        prefix = rows[:-2]
        cal = [r["session_date"] for r in rows]
        expected = scan(prefix,calendar=cal)
        rows[-1]["high"] = -1
        self.assertEqual(expected, scan(rows,calendar=cal,cutoff=prefix[-1]["session_date"]))

    def test_missing_completion_and_invalid_prices_rejected(self):
        for key,value in (("completed",False),("close",True),("high",float("nan")),("volume",-1)):
            rows = fixture()
            rows[-1][key] = value
            self.assertEqual(scan(rows)["status"], "unavailable")
        rows = fixture()
        del rows[-1]["completed"]
        self.assertEqual(scan(rows)["status"], "unavailable")

    def test_direct_ingestion_rejects_invalid_candle(self):
        engine = FailedBreakoutEngine()
        with self.assertRaises(ValueError):
            engine.process(Candle("2026-01-01",100,99,98,100,100))
        self.assertEqual(engine.candles, [])

    def test_rejected_derived_candle_does_not_advance_engine(self):
        from unittest.mock import patch

        engine = FailedBreakoutEngine()
        rows = fixture()
        for row in rows[:3]:
            engine.process(Candle(row["session_date"], row["open"], row["high"],
                                  row["low"], row["close"], row["volume"]))
        rejected = rows[3]
        before = engine.snapshot()
        with patch.object(engine, "_confirm_pivots", side_effect=OverflowError("derived overflow")):
            with self.assertRaises(OverflowError):
                engine.process(Candle(rejected["session_date"], rejected["open"],
                                      rejected["high"], rejected["low"],
                                      rejected["close"], rejected["volume"]))
        self.assertEqual(engine.snapshot(), before)
        engine.process(Candle(rejected["session_date"], rejected["open"],
                              rejected["high"], rejected["low"],
                              rejected["close"], rejected["volume"]))
        self.assertEqual(engine.snapshot()["as_of_session"], rejected["session_date"])

    def test_cutoff_after_kathmandu_decision_date_is_rejected(self):
        rows = fixture()
        previous_day = (date.fromisoformat(rows[-1]["session_date"]) - timedelta(days=1)).isoformat()
        result = scan(rows, cutoff=rows[-1]["session_date"],
                      decision=previous_day + "T18:00:00Z")
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["reason"], "invalid_input")
        self.assertIn("Kathmandu decision date", result["detail"])

    def test_calendar_gaps_duplicates_and_cutoff(self):
        rows = fixture([109])
        cal = [r["session_date"] for r in rows]
        self.assertEqual(scan(rows[:3]+rows[4:],calendar=cal)["reason"], "calendar_coverage_mismatch")
        self.assertEqual(scan(rows+[deepcopy(rows[-1])])["status"], "unavailable")
        self.assertEqual(scan(rows,calendar=cal[:-1])["status"], "unavailable")

    def test_availability_and_eligibility_fail_closed(self):
        rows = fixture()
        self.assertEqual(scan(rows,eligible=False)["reason"], "eligibility_unverified")
        self.assertEqual(scan(rows,decision=rows[-1]["session_date"]+"T11:00:00Z")["reason"],
                         "candle_not_available_at_decision")
        self.assertEqual(scan(rows,decision=rows[-1]["session_date"]+"T13:00:00")["status"], "unavailable")
        del rows[-1]["available_at"]
        self.assertEqual(scan(rows)["status"], "unavailable")

    def test_explicit_configuration_guards(self):
        for kwargs in (dict(confirmation_sessions=True),dict(pivot_width=0),
                       dict(minimum_reentry_pct=-1),dict(continuation_invalidation_pct=0)):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                FailedBreakoutConfig(**kwargs)

    def test_exact_percentage_boundaries(self):
        # Use integer pivots so 13%, 7%, and 10% equality is unambiguous.
        for bearish in (False, True):
            def rows(tail):
                values = [(90,91,89,90)] * 2 + [(90,100,89,90),
                    (90,94,89,90),(90,93,89,90)]
                values += [(c,c+1,c-1,c) for c in tail]
                if bearish:
                    values = [(200-o,200-l,200-h,200-c) for o,h,l,c in values]
                return [dict(session_date=(date(2026,1,1)+timedelta(days=i)).isoformat(),
                             open=o,high=h,low=l,close=c,volume=10000,completed=True,
                             available_at=(date(2026,1,1)+timedelta(days=i)).isoformat()+"T12:00:00Z")
                        for i,(o,h,l,c) in enumerate(values)]
            with self.subTest(bearish=bearish):
                cfg = FailedBreakoutConfig(minimum_breakout_pct=13, continuation_invalidation_pct=20)
                self.assertEqual(scan(rows([113]), config=cfg)["candidates"], [])
                self.assertEqual(scan(rows([114]), config=cfg)["candidates"][0]["state"], "triggered")
                cfg = FailedBreakoutConfig(minimum_reentry_pct=7, continuation_invalidation_pct=10)
                self.assertEqual(scan(rows([101,93]), config=cfg)["candidates"][0]["state"], "monitoring")
                self.assertEqual(scan(rows([101,92]), config=cfg)["candidates"][0]["state"], "failure_confirmed")
                self.assertEqual(scan(rows([101,110]), config=cfg)["candidates"][0]["state"], "invalidated")

    def test_overflowing_threshold_returns_unavailable_strict_json(self):
        import json
        rows = fixture()
        # Finite prices, but the confirmed pivot's 5% continuation level overflows.
        for row in rows:
            for key in ("open", "high", "low", "close"):
                row[key] *= 1.59e306
        result = scan(rows)
        self.assertEqual(result["reason"], "invalid_derived_values")
        self.assertEqual(result["candidates"], [])
        self.assertFalse(result["recommendation_enabled"])
        json.dumps(result, allow_nan=False)

    def test_overflowing_excursion_returns_unavailable_strict_json(self):
        import json
        rows = fixture()
        for row in rows:
            for key in ("open", "high", "low", "close"):
                row[key] *= 1e-300
        rows[-1]["high"] = 1e308
        result = scan(rows)
        self.assertEqual(result["reason"], "invalid_derived_values")
        self.assertEqual(result["candidates"], [])
        json.dumps(result, allow_nan=False)
