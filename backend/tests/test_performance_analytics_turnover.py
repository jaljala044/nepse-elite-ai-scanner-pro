import unittest

from app.performance_analytics import turnover_metrics


class TurnoverEvidenceTests(unittest.TestCase):
    def test_returns_only_records_do_not_claim_zero_turnover_or_fees(self):
        result = turnover_metrics(
            [{"net_return_pct": "2.5"}, {"net_return_pct": "-1.0"}],
            equity_curve=[100000, 101000])
        self.assertEqual(result["execution_evidence_status"], "unavailable")
        self.assertIsNone(result["gross_notional"])
        self.assertIsNone(result["total_fees"])
        self.assertIsNone(result["turnover_ratio"])
        self.assertIsNone(result["cost_drag_pct"])
        self.assertTrue(result["fee_evidence_incomplete"])

    def test_missing_fee_keeps_cost_drag_unavailable(self):
        result = turnover_metrics(
            [{"side": "BUY", "quantity": 10, "price": 100}],
            equity_curve=[100000])
        self.assertEqual(result["execution_evidence_status"], "complete")
        self.assertEqual(result["gross_notional"], "1000")
        self.assertIsNone(result["total_fees"])
        self.assertIsNone(result["cost_drag_pct"])
        self.assertTrue(result["fee_evidence_incomplete"])

    def test_partial_execution_records_do_not_report_complete_gross(self):
        result = turnover_metrics([
            {"side": "BUY", "quantity": 10, "price": 100, "fee": 1},
            {"side": "SELL", "net_return_pct": 2, "fee": 1},
        ], equity_curve=[100000])
        self.assertEqual(result["execution_evidence_status"], "incomplete")
        self.assertIsNone(result["gross_notional"])
        self.assertIsNone(result["turnover_ratio"])
        self.assertEqual(result["partial_gross_notional"], "1000")

    def test_explicit_empty_execution_set_preserves_zero_totals(self):
        result = turnover_metrics([], equity_curve=[100000])
        self.assertEqual(result["execution_evidence_status"], "empty")
        self.assertEqual(result["gross_notional"], "0")
        self.assertEqual(result["total_fees"], "0")
        self.assertFalse(result["fee_evidence_incomplete"])
        self.assertEqual(result["turnover_ratio"], 0.0)
        self.assertEqual(result["cost_drag_pct"], 0.0)

    def test_complete_execution_and_fee_evidence_reports_metrics(self):
        result = turnover_metrics([
            {"side": "BUY", "quantity": 10, "price": 100, "fee": 2},
            {"side": "SELL", "quantity": 10, "price": 110, "fee": 2},
        ], equity_curve=[100000])
        self.assertEqual(result["execution_evidence_status"], "complete")
        self.assertEqual(result["gross_notional"], "2100")
        self.assertEqual(result["total_fees"], "4")
        self.assertEqual(result["turnover_ratio"], 0.021)
        self.assertEqual(result["cost_drag_pct"], 0.004)


if __name__ == "__main__":
    unittest.main()
