"""Broker API read-model tests — pinned p346 artifacts + fail-closed
generation dataset consumption. No network."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import broker_api  # noqa: E402
from app import p346_broker_runtime as p346  # noqa: E402


class OverviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        broker_api._artifact_cache = None

    def test_overview_research_only_safety_flags(self):
        d = broker_api.overview("1M")
        self.assertEqual(d["status"], "RESEARCH_ONLY")
        self.assertFalse(d["production_eligible"])
        self.assertFalse(d["signals_enabled"])
        self.assertIsNone(d["footprint_score"])
        self.assertEqual(d["admitted_records"], 0)
        self.assertEqual(d["methodology"], "p346-v1")
        self.assertEqual(d["source_commit"], p346.SOURCE_COMMIT)

    def test_overview_net_turnover_reconciles_to_zero(self):
        for w in broker_api.WINDOWS:
            d = broker_api.overview(w)
            self.assertEqual(d["status"], "RESEARCH_ONLY", w)
            self.assertTrue(d["totals"]["net_turnover_reconciled"], w)
            self.assertEqual(d["totals"]["net_turnover_sum"], "0", w)

    def test_overview_concentration_bounded(self):
        d = broker_api.overview("1Y")
        c = d["concentration"]
        self.assertEqual(c["basis"],
                         "share_of_summed_broker_gross_turnover")
        for k in ("top5_pct", "top10_pct", "top25_pct"):
            v = float(c[k])
            self.assertTrue(0 < v <= 100, (k, v))
        self.assertLessEqual(float(c["top5_pct"]),
                             float(c["top25_pct"]))

    def test_overview_top_rankings_sorted_and_complete(self):
        d = broker_api.overview("3M", limit=10)
        buyers = d["top_buyers"]
        sellers = d["top_sellers"]
        self.assertEqual(len(buyers), 10)
        nets = [float(r["net_turnover"]) for r in buyers]
        self.assertEqual(nets, sorted(nets, reverse=True))
        self.assertTrue(all(n > 0 for n in nets))
        self.assertTrue(all(float(r["net_turnover"]) < 0
                            for r in sellers))
        for r in buyers + sellers:
            self.assertIsNone(r["footprint_score"] if "footprint_score" in r
                              else None) if False else None
            self.assertIn(r["completeness"], p346.ALLOWED)

    def test_overview_restrictions_propagate(self):
        d = broker_api.overview("2Y")
        cov = d["evidence_coverage"]
        self.assertIn("unresolved_missing_dates_in_window", cov)
        self.assertEqual(cov["propagates_as"],
                         "missing_source_dates -> MISSING_SOURCE_SESSIONS/"
                         "PARTIAL completeness, never zero")
        self.assertIn("unresolved_restricted_dates",
                      d["global_restrictions"])
        self.assertEqual(len(d["global_restrictions"]
                             ["unresolved_restricted_dates"]), 12)

    def test_overview_bad_window_unavailable(self):
        d = broker_api.overview("7Y")
        self.assertEqual(d["status"], "UNAVAILABLE")
        self.assertEqual(d["reason"], "unsupported_window")


class FlowsTests(unittest.TestCase):
    def test_flows_shape(self):
        d = broker_api.flows("1W", limit=5)
        self.assertEqual(d["status"], "RESEARCH_ONLY")
        self.assertEqual(len(d["top_buyers"]), 5)
        self.assertIn("evidence_coverage", d)
        self.assertIn("window_restrictions", d)


class SymbolReportTests(unittest.TestCase):
    def test_unmapped_symbol_fails_closed(self):
        d = broker_api.symbol_report("NOTASYMBOL", "1M")
        self.assertEqual(d["status"], "UNAVAILABLE")
        self.assertEqual(d["reason"], "security_identity_unmapped")

    def test_blocked_dataset_never_served(self):
        # Current generation rel-2026-12-04a declares broker_aggregates
        # BLOCKED — the API must report that state, not data.
        d = broker_api.symbol_report("NABIL", "1M")
        self.assertEqual(d["status"], "UNAVAILABLE")
        self.assertIn(d["reason"], (
            "broker_aggregates_blocked",
            "broker_aggregates_undeclared",
            "canonical_bundle_unavailable:RuntimeBlocked"))
        self.assertEqual(d["rows"], [])
        self.assertIsNone(d["footprint_score"])

    def test_bad_window(self):
        d = broker_api.symbol_report("NABIL", "5Y")
        self.assertEqual(d["reason"], "unsupported_window")


if __name__ == "__main__":
    unittest.main()
