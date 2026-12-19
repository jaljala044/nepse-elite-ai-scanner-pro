import unittest

from smoke_merolagani_floorsheet import aggregate_transactions, counts_reconcile


class MerolaganiAggregateTests(unittest.TestCase):
    def test_contract_number_order_derives_open_and_close(self):
        rows = [
            {"transaction_no": "20200116000002", "rate": 101, "quantity": 20},
            {"transaction_no": "20200116000001", "rate": 99, "quantity": 30},
            {"transaction_no": "20200116000003", "rate": 105, "quantity": 10},
        ]
        result = aggregate_transactions(rows)
        self.assertEqual(result["open"], 99)
        self.assertEqual(result["close"], 105)
        self.assertEqual(result["high"], 105)
        self.assertEqual(result["low"], 99)
        self.assertEqual(result["volume"], 60)
        self.assertEqual(result["trade_count"], 3)

    def test_count_reconciliation_requires_all_four_counts_to_match(self):
        self.assertTrue(counts_reconcile(10, 10, 10, 10))
        self.assertFalse(counts_reconcile(10, None, 10, 10))
        self.assertFalse(counts_reconcile(10, 10, 9, 10))
        self.assertFalse(counts_reconcile(10, 10, 10, 9))


    def test_missing_trade_fields_fail_closed(self):
        with self.assertRaises(ValueError):
            aggregate_transactions([
                {"transaction_no": "1", "rate": None, "quantity": 10}
            ])


if __name__ == "__main__":
    unittest.main()
