import unittest
from datetime import date, timedelta
from app.trade_target_research import target_candidates, METHODS

def fixture(prices):
    return [{"date":(date(2025,1,1)+timedelta(days=i)).isoformat(),
             "open":p,"high":p+1,"low":p-1,"close":p,"volume":1000}
            for i,p in enumerate(prices)]

class TradeTargetResearchTests(unittest.TestCase):
    def test_fixed_r_and_gate(self):
        r=target_candidates(fixture([100]*10),100,90)
        self.assertEqual(tuple(r["methods"]),METHODS)
        for method,p in zip(METHODS[:4],(115,120,130,140)):
            self.assertEqual(r["methods"][method]["target"],p)
        self.assertFalse(r["methods"]["T01"]["meets_minimum_gross_rr"])
        self.assertTrue(r["methods"]["T02"]["meets_minimum_gross_rr"])
        self.assertFalse(r["production_eligible"])
        self.assertFalse(r["actionable"])
        self.assertIsNone(r["probability"])

    def test_resistance_attribution(self):
        rows=fixture([100]*10)
        self.assertIsNone(target_candidates(rows,100,90)["methods"]["T05"]["target"])
        r=target_candidates(rows,100,90,resistance=125,resistance_date="2025-01-09")
        self.assertEqual(r["methods"]["T05"]["target"],125)
        self.assertEqual(r["methods"]["T05"]["kind"],"caller_supplied_resistance")
        with self.assertRaises(ValueError):
            target_candidates(rows,100,90,resistance=125,resistance_date="2025-01-11")

    def test_confirmed_high_and_later_touch(self):
        rows=fixture([100,105,110,130,110,105,100])
        self.assertIsNone(target_candidates(rows[:6],100,90)["methods"]["T06"]["target"])
        self.assertEqual(target_candidates(rows,100,90)["methods"]["T06"]["target"],131)
        later=fixture([100,105,110,130,110,105,100,130])
        self.assertIsNone(target_candidates(later,100,90)["methods"]["T06"]["target"])

    def test_equal_highs_not_order_book(self):
        rows=fixture([100,105,110,130,110,105,100,105,110,130,110,105,100])
        r=target_candidates(rows,100,90)["methods"]["T07"]
        self.assertEqual(r["target"],131)
        self.assertEqual(r["kind"],"inferred_untouched_equal_highs")

    def test_missing_range_not_fabricated(self):
        self.assertIsNone(target_candidates(fixture([100]*10),100,90)["methods"]["T08"]["target"])

    def test_partial_and_dynamic_policy(self):
        r=target_candidates(fixture([100]*10),100,90)["methods"]
        self.assertEqual([v["price"] for v in r["T09"]["objectives"]],[120,130,140])
        self.assertAlmostEqual(r["T09"]["all_targets_hit_weighted_gross_rr"],2.7)
        self.assertIsNone(r["T09"]["gross_rr"])
        self.assertEqual(r["T10"]["status"],"policy_only")
        self.assertIsNone(r["T10"]["target"])

    def test_invalid_inputs(self):
        rows=fixture([100]*10)
        for entry,stop in ((100,100),(100,110),(100,0),(True,1),(float("nan"),90)):
            with self.assertRaises(ValueError):
                target_candidates(rows,entry,stop)
        for f in ((0.5,0.5),(0.5,0.5,0.5),(0.5,0.5,0),(True,0.1,0.1)):
            with self.assertRaises(ValueError):
                target_candidates(rows,100,90,partial_fractions=f)
        with self.assertRaises(ValueError):
            target_candidates(list(reversed(rows)),100,90)
