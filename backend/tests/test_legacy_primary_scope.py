"""Legacy scanner must not compress the excluded historical interval."""
import unittest
from datetime import date
from unittest.mock import patch
from app import main


class LegacyPrimaryScopeTests(unittest.TestCase):
    def test_all_legacy_consumers_receive_primary_rows_only(self):
        rows = [dict(date=date.fromisoformat(day), open=10, high=12,
                     low=9, close=11, volume=100)
                for day in ("2010-12-30", "2013-01-02", "2015-01-01",
                            "2015-01-02", "2016-01-01")]
        expected = rows[2:4]
        with patch.object(main, "DATA", {"AAA": rows}), \
             patch.object(main, "EQUITY_UNIVERSE", {"symbols": ["AAA"]}), \
             patch.object(main, "analyze", return_value={"status": "insufficient_data"}) as analyze, \
             patch.object(main, "assess", return_value=["test_unreviewed"]) as assess, \
             patch.object(main, "evaluate_idpat_v3", return_value={}) as idpat, \
             patch.object(main, "evaluate_provisional", return_value={}) as provisional, \
             patch.object(main, "evaluate_timeframes", return_value={}) as frames, \
             patch.object(main, "evaluate_confluence", return_value={}):
            result = main.scan(main.ScanRequest(symbols=["AAA"], as_of=date(2015, 1, 2)))
        self.assertEqual(analyze.call_args.args[1], expected)
        self.assertEqual(assess.call_args.args[1], expected)
        for consumer in (idpat, provisional, frames):
            self.assertEqual(consumer.call_args.args[0], expected)
        item = result["results"][0]
        self.assertEqual(item["historical_scope"]["archive_only_rows"], 1)
        self.assertEqual(item["historical_scope"]["excluded_period_rows"], 1)
        self.assertEqual(item["status"], "unknown_result")
        self.assertFalse(item["buy_list_eligible"])
        self.assertEqual(len(rows), 5)


if __name__ == "__main__":
    unittest.main()
