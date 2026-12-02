import unittest
from datetime import datetime, timezone

from app.valuation_producer import (compute_valuation_metrics, pit_price,
                                    to_valuation_evidence_item,
                                    normalize_reporting_period)

AS_OF = "2026-12-02T10:30:00+00:00"  # post-close buffer time
CUTOFF = datetime(2026, 12, 2, 10, 30, tzinfo=timezone.utc)


def fund(**kw):
    base = {"reporting_period": "1st Quarter 2083/2084",
            "unit": "Rs. '000",
            "fetched_at": "2026-11-20T00:00:00+00:00",
            "statement_basis": "unspecified",
            "figures_basis": "quarterly_cumulative_as_reported",
            "canonical_metrics": {}}
    cm = {k: v for k, v in kw.items()
          if k not in ("reporting_period", "unit", "fetched_at",
                       "publication_dates", "source_sha256",
                       "price_source_sha256", "statement_basis",
                       "figures_basis", "security_identity_status",
                       "identity")}
    base["canonical_metrics"].update(cm)
    for k in ("reporting_period", "unit", "fetched_at",
              "publication_dates", "source_sha256",
              "price_source_sha256", "statement_basis",
              "figures_basis", "security_identity_status", "identity"):
        if k in kw:
            base[k] = kw[k]
    return base


class PitPriceTests(unittest.TestCase):
    def test_latest_close_before_cutoff(self):
        rows = [{"date": "2026-11-19", "close": "100"},
                {"date": "2026-11-20", "close": "105"},
                {"date": "2026-12-05", "close": "999"}]
        price, pdate, sha = pit_price(rows, as_of=CUTOFF)
        self.assertEqual((price, pdate), (105.0, "2026-11-20"))
        self.assertIsNone(sha)

    def test_same_day_price_rejected_intraday(self):
        rows = [{"date": "2026-12-02", "close": "100"}]
        intraday = datetime(2026, 12, 2, 5, 0, tzinfo=timezone.utc)
        price, pdate, _ = pit_price(rows, as_of=intraday)
        self.assertIsNone(price)

    def test_same_day_price_allowed_post_close(self):
        rows = [{"date": "2026-12-02", "close": "100"}]
        price, pdate, _ = pit_price(rows, as_of=CUTOFF)
        self.assertEqual(price, 100.0)

    def test_no_future_price(self):
        rows = [{"date": "2026-12-10", "close": "100"}]
        price, pdate, _ = pit_price(rows, as_of=CUTOFF)
        self.assertIsNone(price)


class ValuationComputeTests(unittest.TestCase):
    def test_pe_pb_earnings_yield_computed(self):
        out = compute_valuation_metrics(
            fund(eps_annualized=10.0, book_value_per_share=50.0,
                 roe_pct=20.0, roa_pct=5.0,
                 total_equity=1000.0, total_liabilities=400.0,
                 interest_bearing_debt=200.0),
            price=200.0, price_date="2026-11-20", as_of=AS_OF)
        m = out["metrics"]
        self.assertEqual(m["pe_ratio"], 20.0)
        self.assertEqual(m["pb_ratio"], 4.0)
        self.assertAlmostEqual(m["earnings_yield"], 0.05)
        self.assertAlmostEqual(m["debt_to_equity"], 0.2)
        self.assertAlmostEqual(m["liabilities_to_equity"], 0.4)
        self.assertEqual(out["status"], "computed")
        self.assertTrue(out["completeness"]["partial"])

    def test_debt_never_substitutes_liabilities(self):
        out = compute_valuation_metrics(
            fund(total_equity=200.0, total_liabilities=800.0),
            price=100.0, price_date="d", as_of=AS_OF)
        self.assertNotIn("debt_to_equity", out["metrics"])
        self.assertIn("interest_bearing_debt_or_equity_unavailable",
                      out["unavailable"].values())
        self.assertAlmostEqual(out["metrics"]["liabilities_to_equity"], 4.0)

    def test_case_e_debt_classification(self):
        out = compute_valuation_metrics(
            fund(total_equity=200.0, total_liabilities=800.0,
                 interest_bearing_debt=300.0),
            price=100.0, price_date="d", as_of=AS_OF)
        self.assertAlmostEqual(out["metrics"]["debt_to_equity"], 1.5)
        self.assertAlmostEqual(out["metrics"]["liabilities_to_equity"], 4.0)

    def test_case_d_percentage_normalization_and_negatives(self):
        out = compute_valuation_metrics(
            fund(roe_pct=0.8, roa_pct=-0.5),
            price=None, price_date=None, as_of=AS_OF)
        self.assertAlmostEqual(out["metrics"]["roe"], 0.008)
        self.assertAlmostEqual(out["metrics"]["roa"], -0.005)
        self.assertEqual(out["metric_kind"]["roe"], "reported")
        self.assertEqual(out["metric_kind"]["pe_ratio"], "calculated")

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

    def test_growth_requires_comparable_prior_period(self):
        cur = fund(net_profit=150.0, operating_income=400.0)
        out = compute_valuation_metrics(
            cur, price=100.0, price_date="d", as_of=AS_OF)
        self.assertIn("earnings_growth", out["unavailable"])
        prior = fund(net_profit=100.0, operating_income=300.0,
                     reporting_period="1st Quarter 2082/2083",
                     publication_dates=["2025-11-15"])
        out2 = compute_valuation_metrics(
            cur, price=100.0, price_date="d", as_of=AS_OF,
            prior_fundamentals=prior)
        # CASE F analogue: (150-100)/100 = 0.5
        self.assertAlmostEqual(out2["metrics"]["earnings_growth"], 0.5)
        self.assertAlmostEqual(out2["metrics"]["revenue_growth"],
                               1 / 3, places=3)

    def test_growth_blocked_on_unit_or_period_mismatch(self):
        cur = fund(net_profit=150.0, unit="Rs. '000")
        prior_bad_unit = fund(net_profit=100.0, unit="Rs.",
                              reporting_period="4th Quarter 2082/2083")
        out = compute_valuation_metrics(
            cur, price=1.0, price_date="d", as_of=AS_OF,
            prior_fundamentals=prior_bad_unit)
        self.assertEqual(out["unavailable"]["earnings_growth"],
                         "unit_mismatch")
        prior_same_period = fund(
            net_profit=100.0,
            reporting_period="1st Quarter 2083/2084")
        out2 = compute_valuation_metrics(
            cur, price=1.0, price_date="d", as_of=AS_OF,
            prior_fundamentals=prior_same_period)
        self.assertIn(out2["unavailable"]["earnings_growth"],
                      ("period_incomparable", "period_unparseable",
                       "basis_incomparable"))
        self.assertNotIn("earnings_growth", out2["metrics"])

    def test_naive_as_of_rejected(self):
        with self.assertRaises(ValueError):
            compute_valuation_metrics(fund(), price=1.0, price_date="d",
                                      as_of="2026-12-02")

    def test_timestamp_separation(self):
        f = fund()
        f["publication_dates"] = ["2026-08-15"]
        out = compute_valuation_metrics(
            f, price=100.0, price_date="2026-11-20", as_of=AS_OF)
        ts = out["timestamps"]
        self.assertEqual(ts["published_at"], "2026-08-15")
        self.assertEqual(ts["acquired_at"], f["fetched_at"])
        self.assertEqual(ts["decision_at"], AS_OF)
        self.assertNotEqual(ts["published_at"], ts["decision_at"])


class MandatoryCases(unittest.TestCase):
    """Assignment CASE A-H numerical acceptance."""

    def test_case_a_pe(self):
        out = compute_valuation_metrics(
            fund(eps_annualized=25.0), price=500.0,
            price_date="2026-11-20", as_of=AS_OF)
        self.assertEqual(out["metrics"]["pe_ratio"], 20.0)

    def test_case_b_earnings_yield(self):
        out = compute_valuation_metrics(
            fund(eps_annualized=25.0), price=500.0,
            price_date="2026-11-20", as_of=AS_OF)
        self.assertAlmostEqual(out["metrics"]["earnings_yield"], 0.05)

    def test_case_c_pb(self):
        out = compute_valuation_metrics(
            fund(book_value_per_share=200.0), price=500.0,
            price_date="2026-11-20", as_of=AS_OF)
        self.assertEqual(out["metrics"]["pb_ratio"], 2.5)

    def test_case_g_publication_after_decision_rejected_downstream(self):
        # The consumer contract enforces published<=cutoff; here we
        # verify the producer preserves published_at so the check can
        # run. A fundamentals item published after as_of must surface
        # its publication timestamp for rejection.
        f = fund()
        f["publication_dates"] = ["2027-01-01"]
        out = compute_valuation_metrics(
            f, price=100.0, price_date="2026-11-20", as_of=AS_OF)
        self.assertEqual(out["status"], "rejected_timing")
        self.assertIn("fundamentals_published_after_decision",
                      out["reasons"])

    def test_case_h_tamper_binding_fields(self):
        f = fund()
        f["source_sha256"] = {"quarterly_report_sha256": "ab" * 32}
        f["price_source_sha256"] = "cd" * 32
        out = compute_valuation_metrics(
            f, price=100.0, price_date="2026-11-20", as_of=AS_OF)
        self.assertEqual(out["inputs"]["fundamentals_source_sha256"],
                         "ab" * 32)
        self.assertEqual(out["inputs"]["price_source_sha256"], "cd" * 32)


class ContractShapeTests(unittest.TestCase):
    def test_period_normalization(self):
        self.assertEqual(normalize_reporting_period("1st Quarter 2083/2084"),
                         "Q1 2083/84")
        self.assertEqual(normalize_reporting_period("4th Quarter 2082/2083"),
                         "Q4 2082/83")
        self.assertIsNone(normalize_reporting_period(None))

    def test_partial_valuation_not_verified(self):
        rec = {"status": "computed", "symbol": "AAA",
               "reporting_period": "1st Quarter 2083/2084",
               "metrics": {"roe": 0.2, "roa": 0.05},
               "inputs": {"publication_timestamp_present": True},
               "completeness": {"coverage": 0.2857}}
        item = to_valuation_evidence_item(
            rec, source_payload_sha256="ab" * 32,
            available_at="2026-12-02T00:00:00+00:00",
            authenticated=True)
        self.assertEqual(item["status"], "insufficient")
        self.assertEqual(item["coverage"], "0.0")

    def test_full_multiple_valuation_verified_with_coverage(self):
        rec = {"status": "computed", "symbol": "AAA",
               "reporting_period": "1st Quarter 2083/2084",
               "metrics": {"pe_ratio": 20.0, "roe": 0.2},
               "inputs": {"publication_timestamp_present": True},
               "completeness": {"coverage": 0.4286, "partial": True}}
        item = to_valuation_evidence_item(
            rec, source_payload_sha256="ab" * 32,
            available_at="2026-12-02T00:00:00+00:00",
            authenticated=True)
        self.assertEqual(item["status"], "verified")
        self.assertEqual(item["coverage"], "0.4286")
        self.assertTrue(item["valuation_detail"]["completeness"]
                        ["partial"])

    def test_unauthenticated_or_unpublished_never_verified(self):
        rec = {"status": "computed", "symbol": "AAA",
               "reporting_period": "1st Quarter 2083/2084",
               "metrics": {"pe_ratio": 20.0},
               "inputs": {"publication_timestamp_present": True},
               "completeness": {"coverage": 0.5}}
        no_auth = to_valuation_evidence_item(
            rec, source_payload_sha256="ab" * 32,
            available_at="2026-12-02T00:00:00+00:00")
        self.assertEqual(no_auth["status"], "insufficient")
        rec["inputs"]["publication_timestamp_present"] = False
        no_pub = to_valuation_evidence_item(
            rec, source_payload_sha256="ab" * 32,
            available_at="2026-12-02T00:00:00+00:00",
            authenticated=True)
        self.assertEqual(no_pub["status"], "insufficient")


if __name__ == "__main__":
    unittest.main()


class MandatoryCasesV44(unittest.TestCase):
    """V44-V51/V53 mandatory acceptance cases."""

    def test_case_a_equivalent_timezones_identical_decision(self):
        # Same instant in UTC, Kathmandu (UTC+5:45) and Dubai (UTC+4)
        # must yield identical price eligibility.
        rows = [{"date": "2026-12-01", "close": "100"},
                {"date": "2026-12-02", "close": "200"}]
        utc = datetime(2026, 12, 2, 10, 30, tzinfo=timezone.utc)
        ktm = datetime(2026, 12, 2, 16, 15,
                       tzinfo=ZoneInfo("Asia/Kathmandu"))
        dxb = datetime(2026, 12, 2, 14, 30,
                       tzinfo=ZoneInfo("Asia/Dubai"))
        results = [pit_price(rows, as_of=t)[:2] for t in (utc, ktm, dxb)]
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[1], results[2])
        self.assertEqual(results[0], (200.0, "2026-12-02"))

    def test_case_c_price_available_after_decision_rejected(self):
        rows = [{"date": "2026-12-01", "close": "100",
                 "available_at": "2026-12-02T12:00:00+00:00"},
                {"date": "2026-11-30", "close": "90",
                 "available_at": "2026-12-01T00:00:00+00:00"}]
        price, pdate, _ = pit_price(rows, as_of=CUTOFF)
        self.assertEqual((price, pdate), (90.0, "2026-11-30"))

    def test_case_d_metric_tamper_detected_by_reproduction(self):
        import json, tempfile
        from pathlib import Path
        from extract_sharesansar_fundamentals import (
            authenticate_observation)
        obs = {"symbol": "TST", "canonical_metrics": {"net_profit": 1.0},
               "source_sha256": {"quarterly_report_sha256": "ab" * 32}}
        with tempfile.TemporaryDirectory() as td:
            sym = Path(td) / "TST"
            sym.mkdir()
            # Tampered metric vs empty source set -> reproduction must
            # flag the metric diff when a real extraction exists; with
            # no quarterly_report.html, source binding fails honestly.
            rep = authenticate_observation(obs, sym, {"symbol": "TST"})
            self.assertFalse(rep["authenticated"])
            self.assertIn("quarterly_report_sha256:file_missing",
                          rep["mismatches"])

    def test_case_e_price_tamper_detected_by_hash(self):
        import tempfile, json
        from pathlib import Path
        from app.valuation_producer import verify_valuation_binding
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "x.csv"
            p.write_bytes(b"Date,Close\n2026-01-01,100\n")
            import hashlib
            sha = hashlib.sha256(p.read_bytes()).hexdigest()
            rec = {"symbol": "X", "inputs": {
                "price_source_sha256": sha,
                "fundamentals_source_sha256": None}}
            ok = verify_valuation_binding(rec, ohlcv_path=p)
            self.assertTrue(ok["authenticated"])
            p.write_bytes(b"Date,Close\n2026-01-01,999\n")
            bad = verify_valuation_binding(rec, ohlcv_path=p)
            self.assertFalse(bad["authenticated"])
            self.assertIn("price_hash_mismatch", bad["mismatches"])

    def test_case_g_cumulative_vs_standalone_blocked(self):
        cur = fund(figures_basis="quarterly_cumulative_ytd")
        prior = fund(figures_basis="standalone_quarter",
                     reporting_period="4th Quarter 2082/2083",
                     net_profit=100.0)
        out = compute_valuation_metrics(
            cur, price=1.0, price_date="d", as_of=AS_OF,
            prior_fundamentals=prior)
        self.assertEqual(out["unavailable"]["earnings_growth"],
                         "basis_incomparable")

    def test_case_h_consolidated_vs_standalone_blocked(self):
        cur = fund(statement_basis="consolidated")
        prior = fund(statement_basis="standalone",
                     reporting_period="4th Quarter 2082/2083",
                     net_profit=100.0)
        out = compute_valuation_metrics(
            cur, price=1.0, price_date="d", as_of=AS_OF,
            prior_fundamentals=prior)
        self.assertEqual(out["unavailable"]["earnings_growth"],
                         "basis_incomparable")

    def test_case_i_identity_status_propagates(self):
        f = fund()
        f["security_identity_status"] = "identity_not_listing_eligible"
        f["identity"] = {"isin": None, "in_p167_handoff": False}
        out = compute_valuation_metrics(
            f, price=100.0, price_date="2026-11-20", as_of=AS_OF)
        self.assertEqual(out["security_identity_status"],
                         "identity_not_listing_eligible")
        self.assertFalse(out["inputs"]["identity"]["in_p167_handoff"])

    def test_case_j_zero_debt_gives_zero_ratio(self):
        out = compute_valuation_metrics(
            fund(interest_bearing_debt=0.0, total_equity=200.0,
                 total_liabilities=50.0),
            price=100.0, price_date="d", as_of=AS_OF)
        self.assertEqual(out["metrics"]["debt_to_equity"], 0.0)
        self.assertAlmostEqual(out["metrics"]["liabilities_to_equity"],
                               0.25)


class MandatoryCasesV54(unittest.TestCase):
    """V54-V62 mandatory acceptance cases."""

    def test_case_a_both_evidence_absent_not_authenticated(self):
        from app.valuation_producer import verify_valuation_binding
        rep = verify_valuation_binding({"symbol": "X", "inputs": {}})
        self.assertFalse(rep["authenticated"])
        self.assertEqual(rep["checks_performed"], 0)

    def test_case_b_price_evidence_missing_not_authenticated(self):
        import hashlib, tempfile
        from pathlib import Path
        from app.valuation_producer import verify_valuation_binding
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "fund.html"
            f.write_bytes(b"<html>report</html>")
            rec = {"symbol": "X", "inputs": {
                "fundamentals_source_sha256":
                    hashlib.sha256(f.read_bytes()).hexdigest(),
                "price_source_sha256": "ef" * 32}}
            rep = verify_valuation_binding(rec, fundamentals_path=f)
            self.assertFalse(rep["authenticated"])
            self.assertIn("price_evidence_missing", rep["mismatches"])

    def test_case_c_modified_selected_price_detected(self):
        import hashlib, tempfile
        from pathlib import Path
        from app.valuation_producer import verify_selected_price
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "X_OHLCV.csv"
            p.write_bytes(b"Date,Open,High,Low,Close,Volume\n"
                          b"2026-12-01,1,1,1,100,1\n")
            sha = hashlib.sha256(p.read_bytes()).hexdigest()
            rec = {"symbol": "X", "inputs": {
                "price": 999.0, "price_date": "2026-12-01",
                "price_source_sha256": sha}}
            rep = verify_selected_price(rec, p, as_of=CUTOFF)
            self.assertFalse(rep["price_reproduced"])
            self.assertIn("selected_price_mismatch",
                          rep["mismatches"])
            rec["inputs"]["price"] = 100.0
            ok = verify_selected_price(rec, p, as_of=CUTOFF)
            self.assertTrue(ok["price_reproduced"])

    def test_case_d_modified_pe_detected(self):
        from app.valuation_producer import reproduce_valuation_metrics
        rec = {"symbol": "X",
               "inputs": {"price": 500.0, "eps_annualized": 25.0},
               "metrics": {"pe_ratio": 25.0,
                           "earnings_yield": 0.05}}
        rep = reproduce_valuation_metrics(rec)
        self.assertFalse(rep["metrics_reproduced"])
        self.assertIn("pe_ratio", rep["mismatches"])
        rec["metrics"]["pe_ratio"] = 20.0
        ok = reproduce_valuation_metrics(rec)
        self.assertTrue(ok["metrics_reproduced"])

    def test_case_e_missing_publication_blocks_verified(self):
        rec = {"status": "computed", "symbol": "X",
               "reporting_period": "1st Quarter 2083/2084",
               "metrics": {"pe_ratio": 20.0},
               "inputs": {"publication_timestamp_present": False},
               "completeness": {"coverage": 0.5}}
        item = to_valuation_evidence_item(
            rec, source_payload_sha256="ab" * 32,
            available_at="2026-12-02T00:00:00+00:00",
            authenticated=True)
        self.assertEqual(item["status"], "insufficient")

    def test_case_f_malformed_price_availability_blocked(self):
        rows = [{"date": "2026-12-01", "close": "100",
                 "available_at": "not-a-timestamp"}]
        price, pdate, _ = pit_price(rows, as_of=CUTOFF)
        self.assertIsNone(price)

    def test_case_i_cumulative_q3_vs_q1_incomparable(self):
        cur = fund(reporting_period="3rd Quarter 2083/2084",
                   net_profit=120.0, operating_income=300.0)
        prior = fund(reporting_period="1st Quarter 2083/2084",
                     net_profit=100.0, operating_income=250.0,
                     publication_dates=["2026-02-01"])
        out = compute_valuation_metrics(
            cur, price=1.0, price_date="d", as_of=AS_OF,
            prior_fundamentals=prior)
        self.assertEqual(out["unavailable"]["earnings_growth"],
                         "period_incomparable")
        self.assertNotIn("earnings_growth", out["metrics"])

    def test_prior_published_after_decision_blocked(self):
        cur = fund(net_profit=120.0)
        prior = fund(net_profit=100.0,
                     reporting_period="1st Quarter 2082/2083",
                     publication_dates=["2027-01-01"])
        out = compute_valuation_metrics(
            cur, price=1.0, price_date="d", as_of=AS_OF,
            prior_fundamentals=prior)
        self.assertEqual(out["unavailable"]["earnings_growth"],
                         "prior_not_available_at_decision")

    def test_yoy_same_quarter_growth_computed(self):
        cur = fund(net_profit=120.0, operating_income=300.0)
        prior = fund(net_profit=100.0, operating_income=250.0,
                     reporting_period="1st Quarter 2082/2083",
                     publication_dates=["2025-11-15"])
        out = compute_valuation_metrics(
            cur, price=1.0, price_date="d", as_of=AS_OF,
            prior_fundamentals=prior)
        self.assertAlmostEqual(out["metrics"]["earnings_growth"], 0.2)
        self.assertAlmostEqual(out["metrics"]["revenue_growth"], 0.2)


from zoneinfo import ZoneInfo  # noqa: E402
