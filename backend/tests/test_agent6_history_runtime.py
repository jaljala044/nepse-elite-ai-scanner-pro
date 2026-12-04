import os
import unittest
from unittest.mock import patch
from app import agent6_history_runtime as h
from app import canonical_runtime as cr


class Agent6HistoryTest(unittest.TestCase):
    def setUp(self):
        # report() is cached on artifact stat signatures; monkeypatched
        # readers bypass file stats, so each test starts cold.
        from app import runtime_cache as rc
        rc._store.clear(); rc._store_order.clear(); rc._inflight.clear()

    def test_pinned_population(self):
        a=h.audit()
        self.assertEqual(a["source_rows"],159442)
        self.assertEqual(a["source_symbols"],77)
        self.assertEqual(a["displayable_symbols"],77)
        self.assertEqual(a["displayable_rows"]+sum(a["withheld_by_reason"].values()),159442)
        self.assertEqual(a["displayable_rows"],151560)
        self.assertEqual(a["admitted_records"],0)

    def test_chart_uses_long_history_without_promoting(self):
        env={k:v for k,v in os.environ.items() if not k.startswith("NEPSE_CANONICAL_BUNDLE_")}
        with patch.dict(os.environ,env,clear=True):
            for sym,sid,count in [("NABIL","131",1672),("ADBL","397",2629)]:
                r=cr.research_history(sym,sid)
                self.assertEqual(r["status"],"RESEARCH_ONLY",r.get("reasons"))
                self.assertEqual(len(r["rows"]),count)
                self.assertEqual(r["rows"][-1]["date"],"2026-11-27")
                self.assertFalse(r["certified"])
                self.assertEqual(r["admitted_records"],0)
                self.assertNotIn("2021-03-08",{v["date"] for v in r["rows"]})
            self.assertEqual(cr.research_history("NABIL","999999")["rows"],[])
            self.assertEqual(cr.run_backtest()["reasons"],["no_eligible_records"])

    def test_integrity_failure_does_not_fall_back(self):
        env={k:v for k,v in os.environ.items() if not k.startswith("NEPSE_CANONICAL_BUNDLE_")}
        with patch.dict(os.environ,env,clear=True), patch.object(h,"_read_parts",return_value=b"corrupt"):
            r=cr.research_history("NABIL","131")
            self.assertEqual(r["rows"],[])
            self.assertEqual(r["status"],"UNAVAILABLE")
