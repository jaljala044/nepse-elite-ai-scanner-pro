import unittest

from build_p158_prior_fundamentals import to_prior
from extract_p158_financials import fiscal_year_to_bs, quarter_from_text


class P158AdapterTests(unittest.TestCase):
    def test_fiscal_year_to_bs(self):
        self.assertEqual(fiscal_year_to_bs("2025-2026"), "2082/2083")
        self.assertEqual(fiscal_year_to_bs("2018-2019"), "2075/2076")
        self.assertIsNone(fiscal_year_to_bs(None))
        self.assertIsNone(fiscal_year_to_bs("garbage"))

    def test_quarter_from_text(self):
        self.assertEqual(quarter_from_text("first quarter ended "
                                           "15 Ashwin 2082"), 1)
        self.assertEqual(quarter_from_text("six months period"), 2)
        self.assertIsNone(quarter_from_text("unrelated notice text"))

    def test_to_prior_requires_period_and_growth_input(self):
        rec = {"status": "extracted", "symbol": "X",
               "bs_fiscal_year": "2082/2083", "reporting_quarter": 1,
               "canonical_metrics": {"net_profit": 100.0},
               "unit_multiplier": 1.0, "unit_hint": "x",
               "sha256": "ab" * 32, "retrieved_at": "2026-12-01T00:00:00Z",
               "effective_date": "2025-11-15"}
        p = to_prior(rec)
        self.assertIsNotNone(p)
        self.assertEqual(p["reporting_period"], "1st Quarter 2082/2083")
        self.assertEqual(p["unit"], "Rs. '000")
        self.assertEqual(p["canonical_metrics"]["net_profit"], 0.1)
        # missing quarter -> ineligible
        rec2 = dict(rec, reporting_quarter=None)
        self.assertIsNone(to_prior(rec2))
        # no growth input -> ineligible
        rec3 = dict(rec, canonical_metrics={"total_assets": 5.0})
        self.assertIsNone(to_prior(rec3))
        # non-extracted -> ineligible
        rec4 = dict(rec, status="text_garbled")
        self.assertIsNone(to_prior(rec4))


if __name__ == "__main__":
    unittest.main()
