import unittest
from app.scanner_common_cohort import METHODS
from app.scanner_direction_outcomes import evaluate_directions


class DirectionOutcomeIntervalTests(unittest.TestCase):
    def test_disjoint_intervals_are_sorted_by_instant_not_decision_order(self):
        first=("ABC","swing","2025-01-05T08:00:00Z")
        second=("ABC","swing","2025-01-05T14:45:00+05:45")
        def row(key):
            return {"key":key,"reviews":{m:{"direction":"BULLISH"} for m in METHODS}}
        evidence={"status":"verified","source_id":"synthetic"}
        paths={
            first:dict(evidence,symbol="ABC",horizon="swing",
                start_time="2025-01-05T12:05:00Z",end_time="2025-01-05T12:30:00Z",
                available_at="2025-01-05T13:00:00Z",start_close=100,end_close=110),
            second:dict(evidence,symbol="ABC",horizon="swing",
                start_time="2025-01-05T14:50:00+05:45",end_time="2025-01-05T15:15:00+05:45",
                available_at="2025-01-05T15:45:00+05:45",start_close=100,end_close=110),
        }
        result=evaluate_directions(
            {"rows":[row(first),row(second)]},paths,"2025-01-05T14:00:00Z")
        for method in METHODS:
            self.assertEqual(result["metrics"][method]["correct"],2)
            self.assertEqual(result["metrics"][method]["withheld"],0)
        self.assertIsNone(result["winner"])
        self.assertFalse(result["production_eligible"])


if __name__ == "__main__":
    unittest.main()
