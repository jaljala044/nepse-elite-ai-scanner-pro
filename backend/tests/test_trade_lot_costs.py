import unittest
from app.trade_lot_costs import lot_costs

def schedule():
    base={"status":"verified","schedule_id":"synthetic","source_id":"fixture",
          "source_sha256":"a"*64,"effective_from":"2025-01-01","side":"both"}
    return {"slippage_bps":0,
            "brokerage_slabs":[dict(base,amount_min=0,rate=0)],
            "tax_schedules":[dict(base,rate="0.1")],
            "regulatory_schedules":[dict(base,rate=0)],
            "dp_schedules":[dict(base,amount=2)],
            "minimum_brokerage_schedules":[dict(base,amount=10)]}

class LotCostTests(unittest.TestCase):
    def test_acquisition_once_and_tax_per_leg(self):
        r=lot_costs(100,10,"2025-01-01",[
            {"date":"2025-01-03","quantity":5,"price":120},
            {"date":"2025-01-04","quantity":5,"price":90}],schedule())
        self.assertEqual(r["buy_cash"],1010)
        self.assertEqual([x["allocated_buy_cash"] for x in r["legs"]],[505,505])
        self.assertEqual([x["sell_fees"] for x in r["legs"]],[12,12])
        self.assertAlmostEqual(r["legs"][0]["tax"],8.3)
        self.assertEqual(r["legs"][1]["tax"],0)
        self.assertAlmostEqual(r["net_pnl"],7.7)
    def test_missing_schedule_and_incomplete_liquidation(self):
        leg={"date":"2025-01-03","quantity":5,"price":120}
        for s in ({},schedule()):
            with self.assertRaises(ValueError):
                lot_costs(100,10,"2025-01-01",[leg],s)
    def test_overallocation(self):
        with self.assertRaises(ValueError):
            lot_costs(100,10,"2025-01-01",[
                {"date":"2025-01-03","quantity":11,"price":120}],schedule())
