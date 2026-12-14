"""Synthetic regressions pin existing Wyckoff/Minervini rules, not returns."""
import unittest
from datetime import date, timedelta

from app.point_in_time import build_as_of_snapshot
from app.trend_features import minervini_trend_template
from app.wyckoff_features import wyckoff_event_features


def bars(n, price=lambda i: 100):
    start = date(2025, 1, 1)
    return [dict(session_date=(start + timedelta(days=i)).isoformat(),
                 available_at=(start + timedelta(days=i)).isoformat() + "T12:00:00Z",
                 open=price(i), high=price(i)+1, low=price(i)-1,
                 close=price(i), volume=1000) for i in range(n)]


class WyckoffQualification(unittest.TestCase):
    def test_sweep_volume_boundary(self):
        for volume, expected in [(1199, False), (1200, True)]:
            with self.subTest(volume=volume):
                rows = bars(41)
                rows[-1].update(open=100, low=95, high=105, close=101, volume=volume)
                events = wyckoff_event_features(rows)["events"]
                self.assertEqual("spring" in [e["event"] for e in events], expected)

    def test_breakout_volume_and_clv_boundary(self):
        for volume, close, expected in [(1499, 107, False), (1500, 106.99, False),
                                        (1500, 107, True)]:
            with self.subTest(volume=volume, close=close):
                rows = bars(41)
                rows[-1].update(open=102, low=100, high=110, close=close, volume=volume)
                result = wyckoff_event_features(rows)
                self.assertEqual("sos" in [e["event"] for e in result["events"]], expected)

    def test_related_labels_currently_count_twice(self):
        rows = bars(41)
        rows[-1].update(open=102, low=100, high=110, close=108, volume=1500)
        result = wyckoff_event_features(rows)
        self.assertEqual([e["event"] for e in result["events"]], ["sos", "jump_across_creek"])
        self.assertEqual(result["bullish_event_count"], 2)
        self.assertEqual(result["score"], 70)
        # Documents current amplification; not endorsement of calibration.

    def test_sideways_and_zero_volume(self):
        for volume in (0, 1000):
            rows = bars(41)
            for row in rows:
                row["volume"] = volume
            result = wyckoff_event_features(rows)
            self.assertEqual(result["score"], 50)
            self.assertEqual(result["events"], [])

    def test_missing_and_nonfinite_input(self):
        rows = bars(41)
        del rows[-1]["volume"]
        self.assertIsNone(wyckoff_event_features(rows)["score"])
        rows[-1]["volume"] = float("inf")
        with self.assertRaises(ValueError):
            wyckoff_event_features(rows)

    def test_boolean_ohlcv_values_are_rejected(self):
        for field in ("open", "high", "low", "close", "volume"):
            with self.subTest(field=field):
                rows = bars(41)
                rows[-1][field] = True
                with self.assertRaisesRegex(ValueError, "boolean OHLCV"):
                    wyckoff_event_features(rows)


class MinerviniQualification(unittest.TestCase):
    def test_flat_and_declining(self):
        flat = minervini_trend_template(bars(252))
        self.assertEqual(flat["checks_passed"], 1)
        self.assertEqual(flat["score"], 14.29)
        declining = minervini_trend_template(bars(252, lambda i: 400-i))
        self.assertEqual(declining["checks_passed"], 0)
        self.assertEqual(declining["score"], 0)

    def test_52_week_high_boundary(self):
        for close, expected in [(75, True), (74.99, False)]:
            rows = bars(252, lambda i: 80)
            rows[0]["high"] = 100
            rows[-1].update(open=close, close=close, high=close+1, low=close-1)
            self.assertEqual(minervini_trend_template(rows)["checks"]["within_25pct_of_52_week_high"], expected)

    def test_missing_field(self):
        rows = bars(252)
        del rows[-1]["high"]
        with self.assertRaises(ValueError):
            minervini_trend_template(rows)

    def test_boolean_ohlc_values_are_rejected(self):
        for field in ("close", "high", "low"):
            with self.subTest(field=field):
                rows = bars(252)
                rows[-1][field] = True
                with self.assertRaisesRegex(ValueError, "boolean OHLC"):
                    minervini_trend_template(rows)


class AsOfQualification(unittest.TestCase):
    def test_future_append_invariance(self):
        original = bars(260, lambda i: 100+i)
        extended = bars(270, lambda i: 100+i if i < 260 else 900)
        for count in (41, 252, 260):
            cutoff = original[count-1]["available_at"]
            selected = build_as_of_snapshot(extended, cutoff)["records"]
            self.assertEqual(selected, original[:count])
            for feature in (wyckoff_event_features, minervini_trend_template):
                with self.subTest(count=count, feature=feature.__name__):
                    self.assertEqual(feature(selected), feature(original[:count]))

    def test_late_revision_excluded(self):
        original = bars(252)
        cutoff = original[-1]["available_at"]
        revision = dict(original[-1], available_at="2027-01-01T12:00:00Z", close=999)
        selected = build_as_of_snapshot(original + [revision], cutoff)["records"]
        self.assertEqual(selected, original)
        self.assertEqual(minervini_trend_template(selected), minervini_trend_template(original))


if __name__ == "__main__":
    unittest.main()
