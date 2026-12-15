import unittest
from datetime import date, timedelta
from app.trade_stop_research import atr, stop_candidates, ratchet, METHODS

def fixture(n=30):
    return [{"date": (date(2025,1,1)+timedelta(days=i)).isoformat(),
             "open": 100+i, "high": 102+i, "low": 99+i,
             "close":101+i, "volume":1000} for i in range(n)]

class TradeStopResearchTests(unittest.TestCase):
    def test_atr_warmup_and_gap(self):
        self.assertIsNone(atr(fixture(13)))
        self.assertEqual(atr(fixture()),3)
        rows=fixture(2)
        rows[1].update(open=110,high=111,low=109,close=110)
        self.assertEqual(atr(rows,2),6.5)

    def test_all_ten_methods_and_flags(self):
        r=stop_candidates(fixture(),150)
        self.assertEqual(tuple(r["methods"]), METHODS)
        self.assertFalse(r["production_eligible"])
        self.assertFalse(r["actionable"])
        self.assertIsNone(r["probability"])
        self.assertEqual(r["methods"]["S06"]["stop"],144)
        self.assertEqual(r["methods"]["S06"]["distance_atr"],2)
        self.assertEqual(r["methods"]["S09"]["stop"],142.5)
        self.assertEqual(r["methods"]["S10"]["stop"],122)
        self.assertIsNone(r["methods"]["S02"]["stop"])

    def test_support_requires_dated_input(self):
        with self.assertRaises(ValueError):
            stop_candidates(fixture(),150,support_lower=120)
        with self.assertRaises(ValueError):
            stop_candidates(fixture(),150,support_lower=120,support_date="2026-01-01")
        r=stop_candidates(fixture(),150,support_lower=120,support_date="2025-01-20")
        self.assertEqual(r["methods"]["S02"]["stop"],120)
        self.assertEqual(r["methods"]["S02"]["source"],"caller_supplied_support_lower")

    def test_swing_confirmation_delay(self):
        rows=fixture(7)
        rows[3].update(open=90,high=92,low=89,close=91)
        self.assertIsNone(stop_candidates(rows[:6],120)["methods"]["S01"]["stop"])
        self.assertEqual(stop_candidates(rows,120)["methods"]["S01"]["stop"],89)

    def test_invalid_stop_above_entry_withheld(self):
        r=stop_candidates(fixture(),100,support_lower=120,support_date="2025-01-20")
        self.assertIsNone(r["methods"]["S02"]["stop"])
        self.assertIsNone(r["methods"]["S10"]["stop"])

    def test_warmup_missing_not_zero(self):
        r=stop_candidates(fixture(3),150)
        for method in ("S03","S04","S05","S06","S07","S08","S10"):
            self.assertIsNone(r["methods"][method]["stop"])

    def test_invalid_inputs(self):
        for rows in ([],list(reversed(fixture())),fixture()+fixture(1)):
            with self.assertRaises(ValueError):
                stop_candidates(rows,150)
        for entry in (True,0,-1,float("nan"),float("inf")):
            with self.assertRaises(ValueError):
                stop_candidates(fixture(),entry)

    def test_trailing_stop_never_moves_down(self):
        self.assertEqual(ratchet(100,90),100)
        self.assertEqual(ratchet(100,110),110)
        with self.assertRaises(ValueError):
            ratchet(100,float("nan"))
