"""Prepared CA-adjustment pipeline: Agent-4 evidence adapter ->
corporate_action_ledger end-to-end. Uses VERIFIED-status fixtures
shaped exactly like p_agent4_ca_evidence_ledger entries; real
artifact currently yields zero events (all UNVERIFIED_OCR_REVIEW)."""
import json
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import agent4_ca_evidence as a4  # noqa: E402
from app import corporate_action_ledger as cal  # noqa: E402

DT = "2026-03-01T00:00:00+00:00"


def _entry(**over):
    e = {"security": "AAA", "event_kinds": ["bonus_issue"],
         "verification_status": "VERIFIED_PRIMARY",
         "capture_id": "cap1", "document_sha256": "d" * 64,
         "ex_date": "2026-02-10", "record_date": "2026-02-05",
         "entitlement_ratio": "0.5",
         "knowledge_date": "2026-01-20T00:00:00+05:45",
         "announcement_date": "2026-01-15",
         "source_authority": "test"}
    e.update(over)
    return e


def _write(entries):
    t = tempfile.NamedTemporaryFile("w", suffix=".json",
                                    delete=False)
    json.dump({"entries": entries}, t)
    t.close()
    return t.name


class TestCAEvidencePipeline(unittest.TestCase):

    def test_verified_bonus_flows_into_ledger(self):
        out = a4.load_agent4_ca_evidence(_write([_entry()]))
        self.assertEqual(out["summary"]["usable_events"], 1)
        ev = dict(out["events"][0])
        ev["action_id"] = "A4-1"
        rep = cal.apply_corporate_actions(
            positions={"AAA": {"qty": 100, "cost": "10000"}},
            cash=Decimal("5000"), events=[ev],
            decision_time=DT)
        # 1.5 bonus on 100 settled shares -> +50 shares, cost
        # conserved at 10000 total
        pos = rep["positions"]["AAA"]
        self.assertEqual(pos["qty"], 150)
        self.assertEqual(Decimal(str(pos["cost"])), Decimal("10000"))
        self.assertTrue(rep["applied_events"])

    def test_unverified_evidence_never_reaches_ledger(self):
        e = _entry(verification_status="UNVERIFIED_OCR_REVIEW")
        out = a4.load_agent4_ca_evidence(_write([e]))
        self.assertEqual(out["events"], [])
        rep = cal.apply_corporate_actions(
            positions={"AAA": {"qty": 100, "cost": "10000"}},
            cash=Decimal("5000"), events=out["events"],
            decision_time=DT)
        self.assertEqual(rep["positions"]["AAA"]["qty"], 100)

    def test_missing_ex_date_blocked_upstream(self):
        e = _entry(ex_date=None)
        out = a4.load_agent4_ca_evidence(_write([e]))
        self.assertEqual(out["events"], [])
        self.assertTrue(any("missing_dates" in x["reason"]
                            for x in out["excluded"]))

    def test_suspension_window_flows_through(self):
        e = {"security": "BBB", "kind": "trading_suspension",
             "verification_status": "VERIFIED",
             "suspension_start": "2026-02-20",
             "resumption_date": "2026-02-27",
             "knowledge_date": "2026-02-10T00:00:00+05:45"}
        out = a4.load_agent4_ca_evidence(_write([e]))
        ev = dict(out["events"][0]); ev["action_id"] = "S-1"
        rep = cal.apply_corporate_actions(
            positions={"BBB": {"qty": 10, "cost": "1000"}},
            cash=Decimal("0"), events=[ev], decision_time=DT)
        # suspension mutates no holdings
        self.assertEqual(rep["positions"]["BBB"]["qty"], 10)
        self.assertTrue(cal.is_suspended(
            "BBB", "2026-02-22",
            rep.get("suspensions", [])))

    def test_future_available_at_excluded_by_ledger(self):
        # adapter emits event but ledger PIT gate must still exclude
        # events whose available_at is after decision_time
        e = _entry(knowledge_date="2026-04-01T00:00:00+05:45")
        out = a4.load_agent4_ca_evidence(_write([e]))
        ev = dict(out["events"][0]); ev["action_id"] = "F-1"
        rep = cal.apply_corporate_actions(
            positions={"AAA": {"qty": 100, "cost": "10000"}},
            cash=Decimal("0"), events=[ev], decision_time=DT)
        self.assertEqual(rep["positions"]["AAA"]["qty"], 100)
        self.assertEqual(rep["applied_events"], [])


if __name__ == "__main__":
    unittest.main()
