import unittest
from unittest.mock import patch

from app.market_sector_broker_adapter import derive_context


class MarketSectorBrokerAdapterTests(unittest.TestCase):
    def test_boolean_broker_id_is_rejected_before_replay(self):
        with patch("app.market_sector_broker_adapter.derive_chart_evidence") as chart, \
             patch("app.market_sector_broker_adapter.replay_broker_patterns") as replay:
            with self.assertRaisesRegex(ValueError, "explicit_unique_broker_cohort_required"):
                derive_context(
                    symbol="AAA", sector_symbol="HYDRO",
                    stock_rows=[], index_rows=[], sector_rows=[],
                    broker_records=[], broker_numbers=[True],
                    sessions=["2025-01-01"], assessment_time="2025-01-02T00:00:00+05:45")
            chart.assert_not_called()
            replay.assert_not_called()

    def test_nonpositive_and_duplicate_broker_ids_are_rejected(self):
        for cohort in ([0], [-1], [42, 42]):
            with self.subTest(cohort=cohort):
                with self.assertRaisesRegex(ValueError, "explicit_unique_broker_cohort_required"):
                    derive_context(
                        symbol="AAA", sector_symbol="HYDRO",
                        stock_rows=[], index_rows=[], sector_rows=[],
                        broker_records=[], broker_numbers=cohort,
                        sessions=["2025-01-01"], assessment_time="2025-01-02T00:00:00+05:45")


if __name__ == "__main__":
    unittest.main()
