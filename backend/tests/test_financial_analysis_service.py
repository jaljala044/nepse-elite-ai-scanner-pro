"""Tests for the PIT financial analysis composition service (T05/T06)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.financial_analysis_service import (  # noqa: E402
    FinancialAnalysisService, SUPPORTED_VIEWS, _parse_period)
from app.financial_data_service import FinancialDataServiceError  # noqa: E402

REPO_BACKEND = Path(__file__).resolve().parent.parent
EVIDENCE_DIR = (REPO_BACKEND / "evidence" /
                "sharesansar_fundamentals_2026-12-02")
DB = EVIDENCE_DIR / "fundamentals_store.duckdb"
MANIFEST = EVIDENCE_DIR / "extracted" / "artifact_manifest_f01.json"
AS_OF = "2026-12-02T10:30:00+00:00"


def _svc():
    return FinancialAnalysisService(DB, manifest_path=MANIFEST)


@unittest.skipUnless(DB.exists(), "evidence store not present")
class TestAnalysisViews(unittest.TestCase):

    def test_all_views_supported(self):
        self.assertEqual(len(SUPPORTED_VIEWS), 11)

    def test_unsupported_view_rejected(self):
        with self.assertRaises(FinancialDataServiceError):
            _svc().view("bogus", symbol="EBL", as_of=AS_OF)

    def test_missing_symbol_rejected(self):
        with self.assertRaises(FinancialDataServiceError):
            _svc().view("company_summary", symbol="  ", as_of=AS_OF)

    def test_bad_as_of_fails_closed(self):
        with self.assertRaises(FinancialDataServiceError):
            _svc().view("company_summary", symbol="EBL",
                        as_of="garbage")

    def test_company_summary_ebl(self):
        r = _svc().view("company_summary", symbol="EBL", as_of=AS_OF)
        self.assertTrue(r["research_only"])
        self.assertFalse(r["production_eligible"])
        self.assertTrue(r["manifest_verified"])
        self.assertEqual(r["fundamentals"]["status"], "ok")
        self.assertEqual(r["fundamentals"]["reporting_period"],
                         "Q1 2083/84")
        self.assertIn("net_profit", r["fundamentals"]["metrics"])

    def test_unknown_symbol_unavailable_not_error(self):
        r = _svc().view("company_summary", symbol="ZZZZ", as_of=AS_OF)
        self.assertEqual(r["fundamentals"]["status"], "unavailable")
        self.assertEqual(r["valuation"]["status"], "unavailable")

    def test_history_returns_all_pit_records(self):
        r = _svc().view("history", symbol="EBL", as_of=AS_OF)
        self.assertGreater(r["record_count"], 3)
        periods = {o["reporting_period"]
                   for o in r["fundamental_observations"]}
        self.assertIn("Q1 2083/84", periods)

    def test_comparison_has_metric_differences(self):
        r = _svc().view("comparison", symbol="EBL", as_of=AS_OF)
        c = r["comparison"]
        self.assertEqual(c["status"], "ok")
        self.assertIn("metric_differences", c)

    def test_growth_revenue_matches_valuation(self):
        r = _svc().view("growth_metrics", symbol="EBL", as_of=AS_OF)
        g = r["growth"]
        rev = g["revenue_growth_observation"]
        self.assertEqual(rev["status"], "ok")
        self.assertAlmostEqual(rev["growth"], 0.111535, places=5)
        # earnings growth may be unavailable — must carry a reason
        eg = g["earnings_growth_observation"]
        if eg["status"] == "unavailable":
            self.assertTrue(eg["reason"])

    def test_profitability_unavailable_reason(self):
        r = _svc().view("profitability", symbol="EBL", as_of=AS_OF)
        p = r["profitability"]
        for k in ("roe_pct", "roa_pct", "net_margin"):
            self.assertIn(k, p)

    def test_valuation_view_passthrough(self):
        r = _svc().view("valuation", symbol="EBL", as_of=AS_OF)
        v = r["valuation"]
        self.assertEqual(v["status"], "ok")
        self.assertIn("unavailable", v)

    def test_leverage_view(self):
        r = _svc().view("leverage", symbol="EBL", as_of=AS_OF)
        self.assertIn("debt_to_equity", r["leverage"])

    def test_sector_view_bank_label(self):
        r = _svc().view("sector_fundamentals", symbol="EBL",
                        as_of=AS_OF)
        self.assertIn(r["sector_class"], ("banking", "other"))
        if r["sector_class"] == "banking":
            self.assertIn("interest", (r.get("note") or ""))

    def test_period_coverage(self):
        r = _svc().view("period_coverage", symbol="EBL", as_of=AS_OF)
        self.assertGreater(r["period_count"], 3)
        self.assertTrue(all("record_types" in p
                            for p in r["periods"]))

    def test_restricted_lists_quarantine(self):
        r = _svc().view("restricted", symbol="EBL", as_of=AS_OF)
        self.assertGreaterEqual(r["restricted_count"], 1)
        reasons = {x for e in r["restricted"] for x in e["reasons"]}
        self.assertTrue(reasons & {"quarantined_metrics",
                                   "verification_quarantined"} or
                        any(x.startswith("identity:")
                            for x in reasons))

    def test_drilldown_requires_record_id(self):
        with self.assertRaises(FinancialDataServiceError):
            _svc().view("evidence_drilldown", symbol="EBL",
                        as_of=AS_OF)

    def test_drilldown_returns_full_record(self):
        h = _svc().view("history", symbol="EBL", as_of=AS_OF)
        rid = h["fundamental_observations"][0]["record_id"]
        d = _svc().view("evidence_drilldown", symbol="EBL",
                        as_of=AS_OF, record_id=rid)
        self.assertEqual(d["record_id"], rid)
        self.assertTrue(d["manifest_verified"])
        self.assertIn("record", d)

    def test_drilldown_wrong_symbol_not_found(self):
        h = _svc().view("history", symbol="EBL", as_of=AS_OF)
        rid = h["fundamental_observations"][0]["record_id"]
        d = _svc().view("evidence_drilldown", symbol="NABIL",
                        as_of=AS_OF, record_id=rid)
        self.assertEqual(d["record"]["status"], "unavailable")

    def test_pit_as_of_2020_all_unavailable(self):
        r = _svc().view("company_summary", symbol="EBL",
                        as_of="2020-01-01T00:00:00+00:00")
        self.assertEqual(r["fundamentals"]["status"], "unavailable")
        self.assertEqual(r["valuation"]["status"], "unavailable")


class TestPeriodParsing(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(_parse_period("Q1 2083/84"), (1, 2083))
        self.assertEqual(_parse_period("Q4 2078/79"), (4, 2078))
        self.assertIsNone(_parse_period("Annual 2082/83"))
        self.assertIsNone(_parse_period(None))


@unittest.skipUnless(DB.exists(), "evidence store not present")
class TestAnalysisEndpoint(unittest.TestCase):
    """T06: acceptance through the actual running application."""

    def setUp(self):
        from fastapi.testclient import TestClient
        from app.main import app
        self.client = TestClient(app)

    def _get(self, **params):
        params.setdefault("as_of", AS_OF)
        return self.client.get("/v1/research/financial-analysis",
                               params=params)

    def test_endpoint_company_summary(self):
        r = self._get(view="company_summary", symbol="EBL")
        self.assertEqual(r.status_code, 200, r.text[:200])
        d = r.json()
        self.assertFalse(d["production_eligible"])
        self.assertEqual(d["fundamentals"]["status"], "ok")

    def test_endpoint_all_views_200(self):
        for v in sorted(SUPPORTED_VIEWS):
            if v == "evidence_drilldown":
                continue
            r = self._get(view=v, symbol="EBL")
            self.assertEqual(r.status_code, 200, (v, r.text[:200]))

    def test_endpoint_bad_view_422(self):
        r = self._get(view="bogus", symbol="EBL")
        self.assertEqual(r.status_code, 422)

    def test_endpoint_bad_as_of_422(self):
        r = self.client.get("/v1/research/financial-analysis",
                            params={"view": "company_summary",
                                    "symbol": "EBL",
                                    "as_of": "garbage"})
        self.assertEqual(r.status_code, 422)

    def test_endpoint_unknown_symbol_200_unavailable(self):
        r = self._get(view="company_summary", symbol="ZZZZ")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["fundamentals"]["status"],
                         "unavailable")

    def test_endpoint_pit_2020(self):
        r = self.client.get("/v1/research/financial-analysis",
                            params={"view": "company_summary",
                                    "symbol": "EBL",
                                    "as_of": "2020-01-01T00:00:00+00:00"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["fundamentals"]["status"],
                         "unavailable")


if __name__ == "__main__":
    unittest.main()
