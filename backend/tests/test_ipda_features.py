import unittest
from datetime import date, timedelta
from app.ipda_features import ipda_ranges

class IPDARangeTests(unittest.TestCase):
    def rows(self, n):
        return [dict(date=(date(2025,1,1)+timedelta(days=i)).isoformat(),
                     open=100+i, high=102+i, low=99+i, close=101+i, volume=100)
                for i in range(n)]
    def test_gate(self):
        self.assertEqual(ipda_ranges(self.rows(60))["status"], "unavailable")
    def test_windows(self):
        r=ipda_ranges(self.rows(60),eligible=True)
        self.assertEqual(r["windows"]["20"]["low"],139)
        self.assertEqual(r["windows"]["60"]["high"],161)
        self.assertEqual(r["windows"]["40"]["location"],"premium")
        self.assertIsNone(r["production_score"])
        self.assertEqual(r["action"],"NO TRADE")
    def test_short_history(self):
        r=ipda_ranges(self.rows(20),eligible=True)
        self.assertEqual(r["windows"]["40"]["status"],"insufficient_history")
        self.assertEqual(r["windows"]["60"]["status"],"insufficient_history")
    def test_duplicate(self):
        rows=self.rows(60)
        rows.append(dict(rows[-1]))
        self.assertEqual(ipda_ranges(rows,eligible=True)["status"],"unavailable")
    def test_prefix(self):
        rows=self.rows(61)
        r=ipda_ranges(rows[:-1],eligible=True)
        self.assertEqual(r["windows"]["60"]["end"],rows[59]["date"])
        self.assertTrue(all(z["date"] <= rows[59]["date"] for z in r["windows"]["60"]["zones"]))


    def test_shared_zone_lifecycle_states_and_invalidation(self):
        from app.zone_lifecycle import zone_lifecycle
        rows = [dict(date=(date(2025,1,1)+timedelta(days=i)).isoformat(),
                     open=9, high=10, low=8, close=9, volume=100)
                for i in range(20)]
        for o,h,l,c in [(10,13,9,12),(14,15,12,14),(13,14,12,13),
                        (12,13,11,12),(11,12,10,11),(10,11,9,9.5)]:
            rows.append(dict(date=(date(2025,1,1)+timedelta(days=len(rows))).isoformat(),
                             open=o,high=h,low=l,close=c,volume=100))
        identity = "fvg:bullish:" + rows[21]["date"]
        for n, expected in [(22,"untested"),(23,"touched"),(24,"partially_mitigated"),
                            (25,"fully_mitigated"),(26,"invalidated")]:
            with self.subTest(state=expected):
                prefix = rows[:n]
                result = ipda_ranges(prefix, eligible=True)
                shared = next(z for z in zone_lifecycle(prefix, eligible=True)["zones"]
                              if z["zone_id"] == identity)
                zones = [z for z in result["windows"]["20"]["zones"] if z["zone_id"] == identity]
                self.assertEqual(shared["state"], expected)
                if expected == "invalidated":
                    self.assertEqual(zones, [])
                else:
                    self.assertEqual(len(zones), 1)
                    self.assertEqual(zones[0]["lifecycle"], expected)
                    for key in ("max_penetration", "touch_count", "first_touch_date", "last_touch_date"):
                        self.assertEqual(zones[0][key], shared[key])
                self.assertIsNone(result["production_score"])
                self.assertEqual(result["action"], "NO TRADE")


    def test_active_liquidity_pivot_retirement_and_reconfirmation(self):
        for side in ("high", "low"):
            with self.subTest(side=side):
                rows = [dict(date=(date(2025,1,1)+timedelta(days=i)).isoformat(),
                             open=100, high=101, low=99, close=100, volume=100)
                        for i in range(32)]
                level = 110 if side == "high" else 90
                rows[22][side] = level
                rows[26][side] = 111 if side == "high" else 89
                rows[27].update(close=level, high=level if side=="high" else 101,
                                low=99 if side=="high" else level)
                rows[28].update(close=112 if side=="high" else 88,
                                high=113 if side=="high" else 101,
                                low=99 if side=="high" else 87)
                kind = "swing_" + side
                def view(n):
                    return ipda_ranges(rows[:n], eligible=True)["windows"]["20"]
                def pivots(window, key):
                    return [e for e in window[key] if e["type"] == kind]
                self.assertEqual(pivots(view(24), "active_liquidity_levels"), [])
                self.assertEqual([e["level"] for e in pivots(view(25), "active_liquidity_levels")], [level])
                self.assertEqual([e["level"] for e in pivots(view(28), "active_liquidity_levels")], [level])
                self.assertEqual(pivots(view(29), "active_liquidity_levels"), [])
                self.assertIn(level, [e["level"] for e in pivots(view(29), "liquidity_candidates")])
                self.assertEqual(pivots(view(30), "active_liquidity_levels"), [])
                self.assertEqual([e["level"] for e in pivots(view(31), "active_liquidity_levels")],
                                 [113 if side=="high" else 87])
