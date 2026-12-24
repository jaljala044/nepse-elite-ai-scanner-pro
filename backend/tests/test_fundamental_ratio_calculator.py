"""Synthetic PIT financial ratio calculator regressions; never source certification."""
import hashlib
import unittest

from app.fundamental_ratio_calculator import calculate_financial_ratios


CUTOFF = "2026-12-24T12:00:00Z"


def source(kind, metrics, **changes):
    payload = ("synthetic-" + kind).encode()
    value = {
        "symbol": "NABIL",
        "source_id": "synthetic-" + kind,
        "source_url": "https://issuer.example/" + kind + ".pdf",
        "payload_bytes": payload,
        "payload_sha256": hashlib.sha256(payload).hexdigest(),
        "reporting_period": "FY2025",
        "currency": "NPR",
        "amount_scale": "1",
        "share_scale": "1",
        "published_at": "2026-04-10T09:00:00Z",
        "available_at": "2026-04-10T09:05:00Z",
        "fetched_at": "2026-04-10T09:10:00Z",
        "metrics": metrics,
    }
    value.update(changes)
    return value


def valid_inputs():
    income = source("income", {
        "revenue": "1000",
        "net_income": "100",
        "weighted_average_shares": "50",
    })
    balance = source("balance", {
        "current_assets": "400",
        "current_liabilities": "200",
        "total_assets": "1000",
        "total_equity": "500",
        "total_debt": "200",
        "prior_total_assets": "800",
        "prior_total_equity": "400",
    })
    market = source("market", {
        "close": "20",
        "shares_outstanding": "50",
    })
    return income, balance, market


class FundamentalRatioCalculatorTests(unittest.TestCase):
    def calculate(self, inputs=None, decision_time=CUTOFF):
        return calculate_financial_ratios(
            *(valid_inputs() if inputs is None else inputs),
            decision_time=decision_time,
        )

    def test_calculates_ratios_from_matching_point_in_time_inputs(self):
        result, errors = self.calculate()
        self.assertEqual(errors, [])
        metrics = result["derived_metrics"]
        self.assertEqual(metrics["eps"], "2")
        self.assertEqual(metrics["net_margin"], "0.1")
        self.assertEqual(metrics["roe"], "0.2222222222222222222222222222")
        self.assertEqual(metrics["roa"], "0.1111111111111111111111111111")
        self.assertEqual(metrics["current_ratio"], "2")
        self.assertEqual(metrics["debt_to_equity"], "0.4")
        self.assertEqual(metrics["market_cap"], "1000")
        self.assertEqual(metrics["book_value_per_share"], "10")
        self.assertEqual(metrics["pe_ratio"], "10")
        self.assertEqual(metrics["pb_ratio"], "2")
        self.assertEqual(metrics["ps_ratio"], "1")
        self.assertEqual(metrics["earnings_yield"], "0.1")
        self.assertEqual(result["status"], "research_only")
        self.assertEqual(result["trust_tier"], "caller_attested")
        self.assertEqual(result["rights_status"], "unknown")
        self.assertFalse(result["rights_qualified"])
        self.assertFalse(result["display_eligible"])
        self.assertFalse(result["production_eligible"])
        self.assertFalse(result["investment_horizon_eligible"])
        self.assertFalse(result["canonical_admission_allowed"])
        self.assertEqual(len(result["source_lineage"]), 3)
        self.assertEqual(len(result["derived_payload_sha256"]), 64)

    def test_applies_explicit_amount_and_share_scales(self):
        income, balance, market = valid_inputs()
        income["amount_scale"] = "1000000"
        balance["amount_scale"] = "1000000"
        income["share_scale"] = "1000000"
        market["share_scale"] = "1000000"
        result, errors = self.calculate((income, balance, market))
        self.assertEqual(errors, [])
        self.assertEqual(result["derived_metrics"]["eps"], "2")
        self.assertEqual(result["derived_metrics"]["market_cap"], "1000000000")

    def test_mismatched_symbol_period_currency_or_scales_denied(self):
        cases = [
            (1, "symbol", "NICA", "source_symbol_mismatch"),
            (1, "reporting_period", "FY2024", "source_reporting_period_mismatch"),
            (2, "currency", "USD", "source_currency_mismatch"),
            (1, "amount_scale", "1000", "statement_amount_scale_mismatch"),
            (2, "share_scale", "1000", "share_scale_mismatch"),
        ]
        for index, field, value, expected in cases:
            with self.subTest(field=field):
                inputs = list(valid_inputs())
                inputs[index][field] = value
                result, errors = self.calculate(tuple(inputs))
                self.assertIsNone(result)
                self.assertIn(expected, errors)

    def test_missing_or_mismatched_payload_digest_denied(self):
        for field, value, expected in (
            ("payload_bytes", None, "income_payload_missing"),
            ("payload_sha256", "0" * 64, "income_payload_digest_mismatch"),
        ):
            with self.subTest(field=field):
                inputs = list(valid_inputs())
                inputs[0][field] = value
                result, errors = self.calculate(tuple(inputs))
                self.assertIsNone(result)
                self.assertIn(expected, errors)

    def test_future_or_out_of_order_source_timestamps_denied(self):
        cases = (
            ("fetched_at", "2026-12-25T00:00:00Z", "income_source_after_decision_cutoff"),
            ("available_at", "2026-04-10T09:00:00Z", "income_timestamp_order_invalid"),
            ("published_at", "invalid", "income_timestamps_invalid"),
        )
        for field, value, expected in cases:
            with self.subTest(field=field):
                inputs = list(valid_inputs())
                inputs[0][field] = value
                result, errors = self.calculate(tuple(inputs))
                self.assertIsNone(result)
                self.assertIn(expected, errors)

    def test_url_credentials_or_fragment_denied(self):
        for value in (
            "https://user:pass@issuer.example/report.pdf",
            "https://issuer.example/report.pdf#section",
            "http://issuer.example/report.pdf",
        ):
            with self.subTest(value=value):
                inputs = list(valid_inputs())
                inputs[0]["source_url"] = value
                result, errors = self.calculate(tuple(inputs))
                self.assertIsNone(result)
                self.assertIn("income_source_url_invalid", errors)

    def test_nonpositive_denominators_are_explicitly_withheld(self):
        income, balance, market = valid_inputs()
        income["metrics"]["revenue"] = "0"
        balance["metrics"]["total_equity"] = "-100"
        balance["metrics"]["prior_total_equity"] = "-100"
        balance["metrics"]["current_liabilities"] = "0"
        result, errors = self.calculate((income, balance, market))
        self.assertEqual(errors, [])
        metrics = result["derived_metrics"]
        self.assertIsNone(metrics["net_margin"])
        self.assertIsNone(metrics["roe"])
        self.assertIsNone(metrics["current_ratio"])
        self.assertIsNone(metrics["debt_to_equity"])
        self.assertIsNone(metrics["pb_ratio"])
        self.assertEqual(result["metric_exclusions"]["net_margin"], "nonpositive_denominator")
        self.assertEqual(result["metric_exclusions"]["current_ratio"], "nonpositive_denominator")

    def test_loss_making_company_has_no_positive_pe_or_earnings_yield(self):
        income, balance, market = valid_inputs()
        income["metrics"]["net_income"] = "-10"
        result, errors = self.calculate((income, balance, market))
        self.assertEqual(errors, [])
        self.assertEqual(result["derived_metrics"]["eps"], "-0.2")
        self.assertIsNone(result["derived_metrics"]["pe_ratio"])
        self.assertIsNone(result["derived_metrics"]["earnings_yield"])
        self.assertEqual(result["metric_exclusions"]["pe_ratio"], "nonpositive_eps")

    def test_zero_share_count_or_price_rejected(self):
        cases = (
            (0, "weighted_average_shares", "income_weighted_average_shares_nonpositive"),
            (2, "shares_outstanding", "market_shares_outstanding_nonpositive"),
            (2, "close", "market_close_nonpositive"),
        )
        for index, key, expected in cases:
            with self.subTest(key=key):
                inputs = list(valid_inputs())
                inputs[index]["metrics"][key] = "0"
                result, errors = self.calculate(tuple(inputs))
                self.assertIsNone(result)
                self.assertIn(expected, errors)

    def test_invalid_decision_timestamp_rejected(self):
        result, errors = self.calculate(decision_time="2026-12-24T12:00:00")
        self.assertIsNone(result)
        self.assertEqual(errors, ["decision_time_invalid"])


if __name__ == "__main__":
    unittest.main()
