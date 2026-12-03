"""P03 — financial dashboard provider tests (Agent-2 contract).

Verifies the read-only provider returns actual store values,
research_only/production_eligible flags, unavailable-reason rendering,
quarantine counts and review classification — and never fabricates.
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import financial_dashboard as fd  # noqa: E402


class FinancialDashboardTest(unittest.TestCase):
    def test_store_present_and_symbols(self):
        self.assertTrue(fd._store_available())
        d = fd.financial_symbols()
        self.assertEqual(d["schema"], "nepse-financial-symbols/1")
        self.assertTrue(d["research_only"])
        self.assertFalse(d["production_eligible"])
        self.assertGreater(d["symbol_count"], 200)
        ebl = [s for s in d["symbols"] if s["symbol"] == "EBL"]
        self.assertTrue(ebl)
        self.assertEqual(ebl[0]["review_status"], "review_candidate")

    def test_overview_ebl_real_values(self):
        d = fd.financial_overview("EBL")
        self.assertEqual(d["schema"], "nepse-financial-overview/1")
        self.assertTrue(d["research_only"])
        self.assertFalse(d["production_eligible"])
        self.assertEqual(d["action"], "RESEARCH_REVIEW_ONLY")
        f = d["fundamentals"]
        self.assertEqual(f["status"], "OK")
        self.assertTrue(f["metrics"])
        self.assertIn("published_dates", f)
        self.assertTrue(f["fetch_id"])
        v = d["valuation"]
        self.assertEqual(v["status"], "OK")
        self.assertIn("metrics", v)
        self.assertIn("unavailable", v)
        self.assertIn("metric_kind", v)
        self.assertEqual(v["inputs"]["price_evidence_tier"],
                         "research_lineage_unadmitted")
        # timestamps distinguish published vs acquired
        self.assertIn("published_at", v["timestamps"])
        self.assertIn("acquired_at", v["timestamps"])
        self.assertEqual(d["review"]["status"], "review_candidate")
        self.assertIn("quarantined_metrics", d["quarantine"])

    def test_unavailable_metrics_carry_reasons(self):
        # find a symbol whose valuation has unavailable metrics
        found = False
        for s in ("ACLBSL", "EBL", "NABIL", "ADBL", "CZBIL"):
            d = fd.financial_overview(s)
            un = (d.get("valuation") or {}).get("unavailable") or {}
            if un:
                found = True
                for reason in un.values():
                    self.assertIsInstance(reason, str)
                    self.assertTrue(reason)
                break
        self.assertTrue(found, "expected at least one symbol with "
                        "unavailable-metric reasons in fixture store")

    def test_unknown_symbol_is_unavailable_not_fabricated(self):
        d = fd.financial_overview("ZZZNOSUCH")
        self.assertEqual(d["fundamentals"]["status"], "UNAVAILABLE")
        self.assertEqual(d["valuation"]["status"], "UNAVAILABLE")
        self.assertEqual(d["review"]["status"], "UNAVAILABLE")
        self.assertFalse(d["production_eligible"])

    def test_quarantine_counts_nonneg_and_labeled(self):
        q, c, summary = fd._quarantine_counts()
        self.assertGreaterEqual(summary["quarantined_metrics_total"], 0)
        self.assertGreaterEqual(summary["prior_conflicts_total"], 0)
        self.assertIn("never presented as verified", summary["note"])


if __name__ == "__main__":
    unittest.main()
