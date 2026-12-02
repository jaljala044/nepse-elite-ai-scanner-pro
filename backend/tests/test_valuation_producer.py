import unittest
from datetime import datetime, timezone

from app.valuation_producer import (compute_valuation_metrics, pit_price,
                                    to_valuation_evidence_item,
                                    normalize_reporting_period)

AS_OF = "2026-12-02T00:00:00+00:00"


def fund(**cm):
    base = {"reporting_period": "1st Quarter 2083/2084",
            "fetched_at": "2026-11-20T00:00:00+00:00",
            "canonical_metrics": {}}
    base["canonical_metrics"].update(cm)
    return base


class PitPriceTests(unittest.TestCase):
    def test_latest_close_at_or_before_cutoff(self):
        rows = [{"date": "2026-11-19", "close": "100"},
                {"date": "2026-11-20", "close": "105"},
                {"date": "2026-12-05", "close": "999"}]
        price, pdate = pit_price(rows, as_of=datetime(2026, 12, 2,
                                                    tzinfo=timezone.utc))
        self.assertEqual(price, 105.0)
        self.assertEqual(pdate, "2026-11-20")

    def test_no_future_price(self):
        rows = [{"date": "2026-12-10", "close": "100"}]
        price, pdate = pit_price(rows, as_of=datetime(2026, 12, 2,
                                                    tzinfo=timezone.utc))
        self.assertIsNone(price)


class ValuationComputeTests(unittest.TestCase):
    def test_pe_pb_earnings_yield_computed(self):
        out = compute_valuation_metrics(
            fund(eps_annualized=10.0, book_value_per_share=50.0,
                 roe_pct=20.0, roa_pct=5.0,
                 total_equity=1000.0, total_liabilities=400.0),
            price=200.0, price_date="2026-11-20", as_of=AS_OF)
        m = out["metrics"]
        self.assertEqual(m["pe_ratio"], 20.0)
        self.assertEqual(m["pb_ratio"], 4.0)
        self.assertAlmostEqual(m["earnings_yield"], 0.05)
        self.assertAlmostEqual(m["debt_to_equity"], 0.4)
        self.assertEqual(out["status"], "computed")

    def test_missing_inputs_reported_unavailable_not_fabricated(self):
        out = compute_valuation_metrics(fund(), price=None,
                                        price_date=None, as_of=AS_OF)
        self.assertEqual(out["status"], "insufficient_inputs")
        self.assertIn("pit_price_unavailable", out["unavailable"].values())
        self.assertNotIn("pe_ratio", out["metrics"])

    def test_negative_eps_never_yields_pe(self):
        out = compute_valuation_metrics(
            fund(eps_annualized=-5.0, book_value_per_share=50.0),
            price=100.0, price_date="2026-11-20", as_of=AS_OF)
        self.assertNotIn("pe_ratio", out["metrics"])
        self.assertIn("pb_ratio", out["metrics"])

    def test_growth_requires_prior_period(self):
        out = compute_valuation_metrics(
            fund(net_profit=150.0, operating_income=400.0),
            price=100.0, price_date="d", as_of=AS_OF)
        self.assertIn("earnings_growth", out["unavailable"])
        self.assertIn("revenue_growth", out["unavailable"])
        prior = fund(net_profit=100.0, operating_income=300.0)
        out2 = compute_valuation_metrics(
            fund(net_profit=150.0, operating_income=400.0),
            price=100.0, price_date="d", as_of=AS_OF,
            prior_fundamentals=prior)
        self.assertAlmostEqual(out2["metrics"]["earnings_growth"], 0.5)
        self.assertAlmostEqual(out2["metrics"]["revenue_growth"], 1/3, places=3)

    def test_naive_as_of_rejected(self):
        with self.assertRaises(ValueError):
            compute_valuation_metrics(fund(), price=1.0, price_date="d",
                                      as_of="2026-12-02")


class ContractShapeTests(unittest.TestCase):
    def test_period_normalization(self):
        self.assertEqual(normalize_reporting_period("1st Quarter 2083/2084"),
                         "Q1 2083/84")
        self.assertEqual(normalize_reporting_period("4th Quarter 2082/2083"),
                         "Q4 2082/83")
        self.assertIsNone(normalize_reporting_period(None))

    def test_evidence_item_shape(self):
        rec = {"status": "computed", "symbol": "AAA",
               "reporting_period": "1st Quarter 2083/2084",
               "metrics": {"pe_ratio": 20.0}}
        item = to_valuation_evidence_item(
            rec, source_payload_sha256="ab" * 32,
            available_at="2026-12-02T00:00:00+00:00")
        self.assertEqual(item["status"], "verified")
        self.assertEqual(item["reporting_period"], "Q1 2083/84")
        self.assertIn("pe_ratio", item["metrics"])


if __name__ == "__main__":
    unittest.main()
