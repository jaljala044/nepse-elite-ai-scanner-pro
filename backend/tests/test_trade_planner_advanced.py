import unittest
from datetime import date,timedelta
from app.trade_planner_advanced import allocate,simulate_advanced

def replay(values, **options):
    rows=[{"date":(date(2025,1,1)+timedelta(days=i)).isoformat(),
           "open":o,"high":h,"low":l,"close":c,"volume":1000}
          for i,(o,h,l,c) in enumerate(values)]
    p={r["date"]:{"buy":True,"sell":True,"capacity":100,
                  "evidence_ref":"synthetic"} for r in rows}
    for day,change in options.pop("overrides",{}).items():
        p[day].update(change)
    config=dict(decision_date=rows[0]["date"],entry=100,stop=90,quantity=10,
                permissions=p,pending_sessions=3,max_holding_sessions=10,
                targets=[120,130,140],fractions=[.5,.3,.2])
    config.update(options)
    return simulate_advanced(rows,**config)

class AdvancedReplayTests(unittest.TestCase):
    def test_allocation(self):
        self.assertEqual(allocate(11,[.5,.3,.2]),[6,3,2])
        self.assertEqual(sum(allocate(101,[.5,.3,.2])),101)
        with self.assertRaises(ValueError):
            allocate(2,[.5,.3,.2])
    def test_partial_targets_and_cost_withholding(self):
        r=replay([(95,98,94,96),(100,105,96,102),(115,135,110,130),(135,145,134,143)])
        self.assertEqual([x["quantity"] for x in r["exits"]],[5,3,2])
        self.assertEqual(r["remaining_quantity"],0)
        self.assertEqual(r["gross_pnl"],270)
        self.assertIsNone(r["net_pnl"])
    def test_capacity_consumed_once(self):
        r=replay([(95,98,94,96),(100,105,96,102),(115,145,110,140)],
                 overrides={"2025-01-03":{"capacity":6}})
        self.assertEqual(r["remaining_quantity"],5)
        self.assertEqual(len(r["exits"]),1)
    def test_stop_before_targets(self):
        r=replay([(95,98,94,96),(100,105,96,102),(95,145,89,130)])
        self.assertEqual(r["exits"][0]["reason"],"stop")
        self.assertEqual(r["gross_pnl"],-100)
    def test_blocked_partial_sale(self):
        r=replay([(95,98,94,96),(100,105,96,102),(115,125,110,120)],
                 overrides={"2025-01-03":{"sell":False}})
        self.assertEqual(r["remaining_quantity"],10)
        self.assertEqual(r["exits"],[])
    def test_break_even_next_bar(self):
        r=replay([(95,98,94,96),(100,105,96,102),(105,125,95,121),(98,105,95,100)],
                 break_even_after_first=True)
        self.assertEqual([x["price"] for x in r["exits"]],[120,98])
        self.assertEqual(r["gross_pnl"],90)
    def test_trailing_next_observation(self):
        r=replay([(95,98,94,96),(100,105,96,102),(110,121,109,120),(100,110,99,106)],
                 targets=[],fractions=None,trailing="atr_close",atr_period=1,atr_multiple=1)
        self.assertEqual(r["exits"][0]["price"],100)
        self.assertEqual(r["exits"][0]["reason"],"stop")
    def test_time_exit_at_open(self):
        r=replay([(95,98,94,96),(100,105,96,102),(105,130,80,90)],
                 max_holding_sessions=1)
        self.assertEqual(r["exits"][0]["price"],105)
        self.assertEqual(r["exit_reason"],"holding_limit")
    def test_blocked_stop_persists_after_recovery(self):
        r=replay([(95,98,94,96),(100,105,96,102),(92,99,88,95),(110,125,109,120)],
                 overrides={"2025-01-03":{"sell":False}})
        self.assertEqual(r["exits"][0]["price"],110)
        self.assertEqual(r["exit_reason"],"stop")

    def test_chandelier_next_observation(self):
        r=replay([(95,98,94,96),(100,105,96,102),(110,121,109,120),(100,110,99,106)],
                 targets=[],fractions=None,trailing="chandelier",atr_period=1,
                 atr_multiple=1,chandelier_window=2)
        self.assertEqual(r["exit_date"],"2025-01-04")
        self.assertEqual(r["exits"][0]["price"],100)
        self.assertEqual(r["exits"][0]["reason"],"stop")
