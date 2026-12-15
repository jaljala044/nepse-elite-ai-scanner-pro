import unittest
from unittest.mock import patch
from datetime import date, timedelta
from app.trade_planner_replay import combine_candidates, simulate, summarize

def bars(values):
    return [{"date":(date(2025,1,1)+timedelta(days=i)).isoformat(),
             "open":o,"high":h,"low":l,"close":c,"volume":1000}
            for i,(o,h,l,c) in enumerate(values)]

def run(values, overrides=None, **kwargs):
    rows=bars(values)
    permissions={r["date"]:{"buy":True,"sell":True,"capacity":100,
                            "evidence_ref":"synthetic_fixture"} for r in rows[1:]}
    for day,change in (overrides or {}).items():
        permissions[day].update(change)
    return simulate(rows,decision_date=rows[0]["date"],entry=100,stop=90,
                    target=120,quantity=10,pending_sessions=3,
                    permissions=permissions,**kwargs)

class TradePlannerReplayTests(unittest.TestCase):
    def test_combine_frozen_geometry(self):
        rows=bars([(100,102,99,101)]*15)
        p=combine_candidates(rows,100,"S06","T02")
        self.assertEqual((p["stop"],p["target"]),(94,112))
        self.assertFalse(p["actionable"])

    def test_pre_entry_ambiguity(self):
        r=run([(95,97,94,96),(96,101,89,95)])
        self.assertEqual(r["status"],"withheld")
        self.assertIsNone(r["entry_price"])

    def test_pre_entry_invalidation(self):
        r=run([(95,97,94,96),(96,98,89,95)])
        self.assertEqual(r["status"],"invalidated")

    def test_entry_candle_never_exits(self):
        r=run([(95,97,94,96),(101,125,99,121)])
        self.assertEqual(r["status"],"open")
        self.assertEqual(r["entry_price"],101)
        self.assertIsNone(r["exit_price"])

    def test_stop_precedes_target_and_gap(self):
        r=run([(95,97,94,96),(100,105,96,102),(85,125,84,100)])
        self.assertEqual((r["exit_reason"],r["exit_price"]),("stop",85))
        self.assertEqual(r["gross_pnl"],-150)
        self.assertIsNone(r["net_pnl"])

    def test_blocked_stop_persists(self):
        r=run([(95,97,94,96),(100,105,96,102),(92,99,89,95),(105,125,104,120)],
              {"2025-01-03":{"sell":False}})
        self.assertEqual((r["exit_reason"],r["exit_price"]),("stop",105))

    def test_capacity_blocks_entry(self):
        r=run([(95,97,94,96),(100,105,96,102)],
              {"2025-01-02":{"capacity":5}})
        self.assertIsNone(r["entry_date"])

    def test_missing_permission_withholds(self):
        r=run([(95,97,94,96),(100,105,96,102)],
              {"2025-01-02":{"evidence_ref":""}})
        self.assertEqual(r["status"],"withheld")

    def test_cost_engine_called_once_and_excursions(self):
        with patch("app.trade_planner_replay.scheduled_round_trip",
                   return_value={"net_pnl":180,"net_return_pct":18}) as cost:
            r=run([(95,97,94,96),(100,105,96,102),(105,110,95,108),(115,125,110,121)],
                  cost_schedule={"fixture":True})
        cost.assert_called_once()
        self.assertEqual(r["net_r"],1.8)
        self.assertEqual(r["mae_r"],0.5)
        self.assertEqual(r["mfe_r"],1)
        self.assertEqual(r["exit_price"],120)

    def test_summary_excludes_unresolved(self):
        trades=[{"status":"closed_scenario","entry_date":"2025-01-01",
                 "exit_date":"2025-01-03","net_pnl":100,"net_r":1},
                {"status":"closed_scenario","entry_date":"2025-01-04",
                 "exit_date":"2025-01-06","net_pnl":-50,"net_r":-0.5},
                {"status":"open"}]
        r=summarize(trades)
        self.assertEqual(r["sample_size"],2)
        self.assertEqual(r["excluded_count"],1)
        self.assertEqual(r["profit_factor"],2)
        self.assertEqual(r["net_expectancy_r"],0.25)
        self.assertEqual(r["max_realized_drawdown_currency"],50)
        with self.assertRaises(ValueError):
            summarize([trades[0],trades[0]])
        self.assertIsNone(summarize([])["win_rate"])
