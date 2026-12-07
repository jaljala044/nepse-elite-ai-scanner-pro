"""T15 — immutable signal record contract tests."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import signal_tracking as st  # noqa: E402

EV = [{"evidence_id": "E1", "available_at": "2026-01-05T10:00:00+05:45"}]
DT = "2026-01-05T15:00:00+05:45"


def _env(details):
    return st.freeze_signal(symbol="AAA", decision_time=DT,
                            horizon="swing", action="NO TRADE",
                            methodology="m1", evidence=EV,
                            details=details)


class TestSignalTrackingLevel5(unittest.TestCase):

    def test_freeze_signal_immutable_hash(self):
        e1 = _env({"a": 1})
        e2 = _env({"a": 1})
        self.assertEqual(e1["signal_id"], e2["signal_id"])
        self.assertTrue(st.verify_signal(e1))
        bad = dict(e1)
        bad["record"] = dict(e1["record"], symbol="BBB")
        self.assertFalse(st.verify_signal(bad))

    def test_production_action_rejected(self):
        with self.assertRaises(ValueError):
            st.freeze_signal(symbol="AAA", decision_time=DT,
                             horizon="swing", action="BUY",
                             methodology="m1", evidence=EV,
                             details={})

    def test_future_evidence_rejected(self):
        with self.assertRaises(ValueError):
            st.freeze_signal(
                symbol="AAA", decision_time=DT, horizon="swing",
                action="NO TRADE", methodology="m1",
                evidence=[{"evidence_id": "E2",
                           "available_at": "2026-01-06T00:00:00+00:00"}],
                details={})

    def test_detail_field_contract(self):
        full = {k: "x" for k in st.SIGNAL_DETAIL_FIELDS}
        v = st.validate_signal_details(full)
        self.assertTrue(v["valid"])
        partial = st.validate_signal_details({"entry": "100"})
        self.assertFalse(partial["valid"])
        self.assertIn("stop", partial["missing"])
        self.assertNotIn("entry", partial["missing"])

    def test_outcome_field_contract(self):
        full = {k: "x" for k in st.OUTCOME_FIELDS}
        self.assertTrue(st.validate_outcome_record(full)["valid"])
        v = st.validate_outcome_record({"outcome": "target_hit"})
        self.assertFalse(v["valid"])
        self.assertIn("transaction_costs", v["missing"])


if __name__ == "__main__":
    unittest.main()
