import unittest
from unittest.mock import patch
from app.native_independent_scanners import momentum, native_reviews

class NativeMomentumTests(unittest.TestCase):
    def test_warmup(self):
        self.assertIsNone(momentum([100]*10)["rsi14"])
        self.assertIsNone(momentum([100]*26)["histogram"])
    def test_flat(self):
        r=momentum([100]*40)
        self.assertEqual(r["rsi14"],50)
        self.assertEqual(r["histogram"],0)
    def test_compact_session_dates_join_canonical_events(self):
        sessions=["20250105","20250106","20250107","20250108","20250109"]
        rows=[dict(date=d,close=100,open=100,high=101,low=99,volume=100) for d in sessions]
        with patch("app.native_independent_scanners.derive_chart_evidence",
                   return_value={"structure":{"events":[]}}), \
             patch("app.native_independent_scanners.wyckoff_event_features",
                   return_value={"events":[{"session":"2025-01-05"}]}), \
             patch("app.native_independent_scanners.review_events",
                   return_value={"events":[{"session":"2025-01-05","direction":"BULLISH","invalidated":False}]}), \
             patch("app.native_independent_scanners.minervini_trend_template",
                   return_value={"checks_passed":0}):
            result=native_reviews(symbol="AAA",horizon="T+2",rows=rows,benchmark_rows=[],
                sessions=sessions,assessment_time="2025-01-10T17:00:00+05:45",broker_records=[])
        self.assertEqual(result["WYCKOFF"]["direction"],"BULLISH")

    def test_rising(self):
        self.assertEqual(momentum(list(range(1,41)))["rsi14"],100)
