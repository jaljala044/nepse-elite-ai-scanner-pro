"""Synthetic regression cases for linear-time promotion ledger validation."""
import json
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from app.source_trust_registry import (
    _event_hash, verify_promotion_ledger_text, append_promotion_event,
    verify_promotion_ledger,
)


def chain(ids):
    events = []
    previous = None
    for decision_id in ids:
        event = {"decision_id": decision_id, "previous_event_sha256": previous}
        event["event_sha256"] = _event_hash(event)
        previous = event["event_sha256"]
        events.append(event)
    return events


def audit(events):
    return verify_promotion_ledger_text("\n".join(json.dumps(event) for event in events))


class PromotionLedgerIntegrityTests(unittest.TestCase):
    def test_large_unique_chain(self):
        events = chain(str(i) for i in range(8000))
        result = audit(events)
        self.assertTrue(result["valid"])
        self.assertEqual(result["events"], events)
        self.assertEqual(result["last_event_sha256"], events[-1]["event_sha256"])

    def test_nonadjacent_duplicate(self):
        result = audit(chain(["a", "b", "a"]))
        self.assertFalse(result["valid"])
        self.assertIn("line_3:duplicate_decision_id", result["errors"])

    def test_invalid_decision_ids(self):
        for value in (None, "", [], {}, False, 1):
            with self.subTest(value=value):
                result = audit(chain([value]))
                self.assertFalse(result["valid"])
                self.assertIn("line_1:invalid_decision_id", result["errors"])

    def test_payload_tampering(self):
        events = chain(["a", "b"])
        events[0]["decision_id"] = "changed"
        self.assertIn("line_1:event_hash_mismatch", audit(events)["errors"])

    def test_broken_predecessor(self):
        events = chain(["a", "b"])
        events[1]["previous_event_sha256"] = "0" * 64
        self.assertIn("line_2:previous_hash_mismatch", audit(events)["errors"])

    def test_empty_snapshot(self):
        result = audit([])
        self.assertTrue(result["valid"])
        self.assertIsNone(result["last_event_sha256"])

    def test_malformed_event(self):
        result = verify_promotion_ledger_text("[]")
        self.assertFalse(result["valid"])
        self.assertIn("line_1:invalid_json_event", result["errors"])

    def test_invalid_append_id_does_not_poison_next_valid_append(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            for invalid in (1, True, [], {}, None, "", "   "):
                with self.subTest(invalid=invalid):
                    with self.assertRaisesRegex(ValueError, "invalid_decision_id"):
                        append_promotion_event(path, {
                            "decision_id": invalid, "action": "reject",
                            "record_id": None, "accepted": False,
                        })
                    self.assertFalse(path.exists())
            append_promotion_event(path, {
                "decision_id": "valid-next", "action": "reject",
                "record_id": None, "accepted": False,
            })
            self.assertTrue(verify_promotion_ledger(path)["valid"])
