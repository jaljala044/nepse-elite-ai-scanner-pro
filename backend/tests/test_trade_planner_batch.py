import unittest
from datetime import date,timedelta
from app.trade_planner_batch import registry,run_batch,walk_forward_windows
from app.trade_planner_replay import simulate

def rows(prices):
    return [{"date":(date(2025,1,1)+timedelta(days=i)).isoformat(),
             "open":p,"high":p+1,"low":p-1,"close":p,"volume":1000}
            for i,p in enumerate(prices)]

class BatchTests(unittest.TestCase):
    def test_registry(self):
        r=registry()
        self.assertEqual(len(r),1000)
        self.assertEqual(len({x["id"] for x in r}),1000)
        self.assertEqual(sum(x["supported"] for x in r),900)

    def test_batch_no_signal_and_unsupported(self):
        bars=rows([100]*60)
        keys=[x["id"] for x in registry() if x["stop"]=="S06" and x["target"]=="T02" and x["entry"] in ("E05","E09")]
        r=run_batch(bars,combinations=keys,decision_dates=[bars[-1]["date"]],
                    permissions_by_decision={},quantity=10,pending_sessions=3,max_holding_sessions=5)
        self.assertIsNone(r["winner"])
        self.assertFalse(r["production_eligible"])
        self.assertEqual(r["reports"][0]["counts"],{"unsupported_policy":1})
        self.assertEqual(r["reports"][1]["counts"],{"entry_unavailable":1})

    def test_window_separation(self):
        dates=[r["date"] for r in rows([100]*20)]
        windows=walk_forward_windows(dates,train=5,test=3,embargo=2)
        self.assertEqual(len(windows),4)
        self.assertLess(windows[0]["train"][-1],windows[0]["test"][0])
        self.assertEqual(len(windows[0]["embargo"]),2)
        self.assertLess(windows[0]["test"][-1],windows[1]["test"][0])

    def test_holding_limit(self):
        bars=rows([95,101,105,106,107])
        p={r["date"]:{"buy":True,"sell":True,"capacity":100,"evidence_ref":"fixture"} for r in bars}
        result=simulate(bars,decision_date=bars[0]["date"],entry=100,stop=90,target=120,
                        permissions=p,quantity=10,pending_sessions=3,max_holding_sessions=2)
        self.assertEqual(result["exit_date"],bars[3]["date"])
        self.assertEqual(result["exit_reason"],"holding_limit")
        self.assertEqual(result["exit_price"],106)
        p[bars[3]["date"]]["sell"]=False
        result=simulate(bars,decision_date=bars[0]["date"],entry=100,stop=90,target=120,
                        permissions=p,quantity=10,pending_sessions=3,max_holding_sessions=2)
        self.assertEqual(result["exit_date"],bars[4]["date"])

    def test_advanced_batch_paths(self):
        bars=rows([100]*55+[105,106,109,115,116,117,118])
        day=bars[55]["date"]
        p={r["date"]:{"buy":True,"sell":True,"capacity":100,"evidence_ref":"synthetic"}
           for r in bars[56:]}
        keys=[x["id"] for x in registry() if x["entry"]=="E09" and x["stop"]=="S09"
              and x["target"] in ("T09","T10")]
        r=run_batch(bars,combinations=keys,decision_dates=[day],permissions_by_decision={day:p},
                    quantity=10,pending_sessions=3,max_holding_sessions=4)
        self.assertEqual(len(r["reports"]),2)
        for report in r["reports"]:
            self.assertEqual(len(report["trades"]),1)
            trade=report["trades"][0]
            self.assertEqual(trade["status"],"closed_scenario")
            self.assertIsNone(trade["net_pnl"])
            self.assertFalse(trade["production_eligible"])
            self.assertEqual(trade["remaining_quantity"],0)
