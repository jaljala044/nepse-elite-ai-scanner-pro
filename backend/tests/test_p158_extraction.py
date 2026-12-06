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

    def test_to_prior_excludes_ambiguous_growth_inputs(self):
        rec = {"status": "extracted", "symbol": "X",
               "bs_fiscal_year": "2082/2083", "reporting_quarter": 1,
               "canonical_metrics": {"net_profit": 100.0,
                                     "total_equity": 50.0},
               "metric_provenance": {
                   "net_profit": {"ambiguous": True},
                   "total_equity": {"ambiguous": False}},
               "unit_multiplier": 1.0, "unit_hint": "x",
               "sha256": "ab" * 32,
               "retrieved_at": "2026-12-01T00:00:00Z",
               "effective_date": "2025-11-15"}
        # ambiguous net_profit is the only growth input -> reject
        self.assertIsNone(to_prior(rec))
        # add a clean operating income -> eligible, np stripped
        rec["canonical_metrics"]["total_operating_income"] = 90.0
        rec["metric_provenance"]["total_operating_income"] = {}
        p = to_prior(rec)
        self.assertIsNotNone(p)
        self.assertNotIn("net_profit", p["canonical_metrics"])
        self.assertIn("total_equity", p["canonical_metrics"])


class VerificationVariantTests(unittest.TestCase):
    def test_signed_numeric_variants(self):
        from verify_p158_extractions import num_variants
        pos = num_variants(500)
        self.assertIn("500", pos)
        self.assertIn("+500", pos)
        self.assertNotIn("(500)", pos)
        neg = num_variants(-500)
        self.assertIn("-500", neg)
        self.assertIn("(500)", neg)
        self.assertIn("500-", neg)
        self.assertNotIn("500", neg)  # bare magnitude never verifies
        paren_float = num_variants(-1234.5)
        self.assertTrue(any(v.startswith("(") for v in paren_float))
        zero = num_variants(0)
        self.assertIn("0", zero)
        self.assertIn("0.00", zero)

    def test_token_boundary(self):
        from verify_p158_extractions import _token_re
        rx = _token_re("1,234")
        self.assertFalse(rx.search("value 11,234 end"))
        self.assertFalse(rx.search("value 1,2345 end"))
        self.assertFalse(rx.search("value 1,234.56 end"))
        self.assertTrue(rx.search("value 1,234 end"))
        self.assertTrue(rx.search("value 1,234.00 end"))


class MergePrecisionTests(unittest.TestCase):
    def _prior(self, np_, bound, source="sharesansar-announcement-title",
               **kw):
        p = {"symbol": "AAA",
             "reporting_period": "1st Quarter 2082/2083",
             "reporting_period_label": "1st Quarter 2082/2083",
             "unit": "Rs. '000",
             "figures_basis": "quarterly_cumulative_as_reported",
             "statement_basis": "unspecified",
             "canonical_metrics": {"net_profit": np_},
             "metric_provenance": {"net_profit":
                                   {"precision_bound_000": bound}},
             "source": source,
             "publication_dates": ["2025-11-01"]}
        p.update(kw)
        return p

    def test_precision_bound_permits_rounding_difference(self):
        a = self._prior(1000.0, 5.0)
        b = self._prior(1004.0, 5.0)
        self.assertFalse(self._diverges(a, b))

    def _diverges(self, a, b):
        from decimal import Decimal
        import merge_prior_sources as m
        va, vb = m.np_value(a), m.np_value(b)
        ba, bb = m.precision_bound(a), m.precision_bound(b)
        return abs(va - vb) > ba + bb + Decimal("0.000001")

    def test_real_conflict_still_quarantined(self):
        a = self._prior(1000.0, 5.0)
        b = self._prior(2000.0, 5.0)
        self.assertTrue(self._diverges(a, b))

    def test_sign_flip_conflicts(self):
        a = self._prior(-100.0, 5.0)
        b = self._prior(100.0, 5.0)
        self.assertTrue(self._diverges(a, b))

    def test_mixed_statement_basis_incompatible(self):
        import merge_prior_sources as m
        a = self._prior(10.0, 0.0,
                        source="nepse-p158-filing-pdf",
                        statement_basis="consolidated")
        b = self._prior(10.0, 5.0, statement_basis="standalone")
        ok, why = m.basis_compatible([a, b])
        self.assertFalse(ok)
        self.assertEqual(why, "mixed_statement_basis")


if __name__ == "__main__":
    unittest.main()
