"""Verify real frozen producer bytes without promoting them."""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import canonical_runtime as cr
from app import p346_broker_runtime as br


class P346ResearchTest(unittest.TestCase):
    def setUp(self):
        from app import runtime_cache as rc
        rc._store.clear(); rc._store_order.clear(); rc._inflight.clear()

    def test_exact_market_window_contract(self):
        for window in br.WINDOWS:
            d=br.window_report(window)
            self.assertEqual(d["status"], "RESEARCH_ONLY", d)
            self.assertEqual(d["broker_count"], 93)
            self.assertTrue(d["net_turnover_reconciled"])
            self.assertIsNone(d["footprint_score"])
            self.assertFalse(d["production_eligible"])
            self.assertEqual(d["anchor_date"], "2026-11-27")
            self.assertTrue(all(r["footprint_score"] is None for r in d["rows"]))
        d=br.window_report("2Y")
        self.assertEqual(d["window_restrictions"]["unresolved_missing_dates_in_window"],
                         ["2025-02-11","2025-06-24"])
        self.assertTrue(all(r["missing_source_dates"]==["2025-02-11","2025-06-24"] for r in d["rows"]))
        self.assertEqual(d["participation_total_pct"], "99.850200")

    def test_tamper_withholds_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in br.PINS:
                (root/name).write_bytes((br.ROOT/name).read_bytes())
            name="p346_broker_window_exact_2026-12-04.csv"
            with (root/name).open("ab") as out: out.write(b"tamper")
            with patch.object(br,"ROOT",root):
                self.assertEqual(br.window_report()["rows"],[])
                self.assertEqual(br.window_report()["status"],"UNAVAILABLE")

    def test_packaged_d04_real_subset(self):
        env={k:v for k,v in os.environ.items() if not k.startswith("NEPSE_CANONICAL_BUNDLE_")}
        env.update({
            "NEPSE_CANONICAL_BUNDLE_ROOT":str(Path(cr.__file__).resolve().parents[2] / "data/reference/canonical-research-04a"),
            "NEPSE_CANONICAL_BUNDLE_MANIFEST":"evidence/staging_bundle_rel-2026-12-04a_2026-12-04a.json",
            "NEPSE_CANONICAL_BUNDLE_SHA256":"c8d998740163b2c9e49d9c0cab474576f56572440e5eec3418b1fb4e8d97e327"})
        with patch.dict(os.environ,env,clear=True):
            for sym,sid in [("NABIL","131"),("ADBL","397")]:
                out=cr.research_history(sym,sid)
                self.assertEqual(out["status"],"RESEARCH_ONLY",out)
                self.assertEqual(len(out["rows"]),112)
                self.assertEqual(out["rows"][0]["date"],"2024-03-07")
                self.assertEqual(out["rows"][-1]["date"],"2025-11-27")
                self.assertFalse(out["certified"])
                self.assertEqual(out["admitted_records"],0)
            self.assertEqual(cr.run_backtest()["reasons"],["no_eligible_records"])


if __name__=="__main__":
    unittest.main()
