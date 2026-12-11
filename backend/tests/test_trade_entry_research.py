import unittest
from datetime import date,timedelta
from app.trade_entry_research import entry_candidates,ema,METHODS

def bars(prices):
    return [{"date":(date(2025,1,1)+timedelta(days=i)).isoformat(),
             "open":p,"high":p+1,"low":p-1,"close":p,"volume":1000}
            for i,p in enumerate(prices)]

class TradeEntryResearchTests(unittest.TestCase):
    def test_method_registry(self):
        r=entry_candidates(bars([100]*60))
        self.assertEqual(tuple(r["methods"]),METHODS)
        self.assertFalse(r["actionable"])
        self.assertFalse(r["production_eligible"])
        self.assertIsNone(r["probability"])
        self.assertEqual(r["methods"]["E05"]["reason"],"independent_strategy_integration_required")
        self.assertTrue(all(m["entry_reference"] is None for m in r["methods"].values()))

    def test_ema_seed_and_warmup(self):
        self.assertEqual(ema([1,2,3,4],3),[None,None,2,3])

    def test_donchian_prior_window(self):
        rows=bars([100]*55+[105])
        self.assertIsNone(entry_candidates(rows[:-1])["methods"]["E09"]["entry_reference"])
        self.assertEqual(entry_candidates(rows)["methods"]["E09"]["entry_reference"],105)

    def test_breakout_then_retest(self):
        rows=bars([100,105,110,120,110,105,100,125])
        self.assertEqual(entry_candidates(rows)["methods"]["E01"]["entry_reference"],125)
        rows.append(dict(rows[-1],date="2025-01-09",open=122,high=126,low=120,close=124))
        self.assertEqual(entry_candidates(rows)["methods"]["E02"]["entry_reference"],124)

    def test_unconfirmed_pivot_not_used(self):
        rows=bars([100,105,110,120,110,125])
        self.assertIsNone(entry_candidates(rows)["methods"]["E01"]["entry_reference"])

    def test_short_history(self):
        r=entry_candidates(bars([100]))["methods"]
        self.assertTrue(all(x["entry_reference"] is None for x in r.values()))

    def test_dates_never_future(self):
        rows=bars([100,105,110,120,110,105,100,125])
        for n in range(1,len(rows)+1):
            r=entry_candidates(rows[:n])
            self.assertTrue(all(d<=r["as_of"] for m in r["methods"].values() for d in m["evidence_dates"]))

    def test_invalid_order_and_duplicates(self):
        rows=bars([100,105])
        for invalid in ([],rows[::-1],rows+rows):
            with self.assertRaises(ValueError):
                entry_candidates(invalid)
