"""Synthetic tests for bounded, rollback-compatible ledger checkpoint projection."""
import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from app.source_trust_registry import (
    append_promotion_event, verify_promotion_ledger_text,
)
from app.promotion_ledger_checkpoint import (
    build_rollback_compatible_checkpoint,
    verify_rollback_compatible_checkpoint,
)


def current_active_record_ids(snapshot: bytes) -> set[str]:
    audit = verify_promotion_ledger_text(snapshot.decode("utf-8"))
    if not audit["valid"]:
        raise ValueError("invalid ledger")
    active = set()
    for event in audit["events"]:
        record_id = event.get("record_id")
        if event.get("action") == "promote" and event.get("accepted") is True:
            active.add(record_id)
        elif event.get("action") in {"reject", "revoke"}:
            active.discard(record_id)
    return active


def legacy_active_record_ids(snapshot: bytes) -> set[str]:
    """Model the merge-base reader, which only recognizes promote and revoke."""
    audit = verify_promotion_ledger_text(snapshot.decode("utf-8"))
    if not audit["valid"]:
        raise ValueError("invalid ledger")
    active = set()
    for event in audit["events"]:
        record_id = event.get("record_id")
        if event.get("action") == "promote" and event.get("accepted") is True:
            active.add(record_id)
        elif event.get("action") == "revoke":
            active.discard(record_id)
    return active


class PromotionLedgerCheckpointTests(unittest.TestCase):
    def make_ledger(self, path: Path) -> bytes:
        append_promotion_event(path, {
            "decision_id": "promote-A", "action": "promote",
            "record_id": "A", "accepted": True,
        })
        append_promotion_event(path, {
            "decision_id": "reject-A", "action": "reject",
            "record_id": "A", "accepted": False,
        })
        append_promotion_event(path, {
            "decision_id": "promote-B", "action": "promote",
            "record_id": "B", "accepted": True,
        })
        append_promotion_event(path, {
            "decision_id": "recordless-audit", "action": "revoke",
            "record_id": None, "accepted": False,
        })
        return path.read_bytes()

    def test_checkpoint_preserves_active_set_for_legacy_reader(self):
        with TemporaryDirectory() as directory:
            source_path = Path(directory) / "ledger.jsonl"
            source = self.make_ledger(source_path)
            source_audit = verify_promotion_ledger_text(source.decode("utf-8"))
            checkpoint = build_rollback_compatible_checkpoint(
                source, expected_source_head=source_audit["last_event_sha256"],
            )
            checkpoint_audit = verify_promotion_ledger_text(checkpoint.decode("utf-8"))
            self.assertTrue(checkpoint_audit["valid"])
            self.assertEqual(len(checkpoint_audit["events"]), 3)  # marker + A + B
            self.assertEqual(current_active_record_ids(source), {"B"})
            self.assertEqual(legacy_active_record_ids(checkpoint), {"B"})

            by_record = {
                event.get("record_id"): event
                for event in checkpoint_audit["events"]
                if isinstance(event.get("record_id"), str)
            }
            self.assertEqual(by_record["A"]["action"], "revoke")
            self.assertEqual(by_record["A"]["checkpoint_original_action"], "reject")
            self.assertEqual(by_record["B"]["action"], "promote")
            self.assertEqual(by_record["B"]["checkpoint_original_action"], "promote")

    def test_checkpoint_is_deterministic_and_verifiable_against_archived_bytes(self):
        with TemporaryDirectory() as directory:
            source = self.make_ledger(Path(directory) / "ledger.jsonl")
            source_audit = verify_promotion_ledger_text(source.decode("utf-8"))
            checkpoint = build_rollback_compatible_checkpoint(
                source, expected_source_head=source_audit["last_event_sha256"],
            )
            checkpoint_audit = verify_promotion_ledger_text(checkpoint.decode("utf-8"))
            self.assertEqual(
                checkpoint,
                build_rollback_compatible_checkpoint(
                    source, expected_source_head=source_audit["last_event_sha256"],
                ),
            )
            self.assertTrue(verify_rollback_compatible_checkpoint(
                checkpoint, source,
                expected_checkpoint_sha256=hashlib.sha256(checkpoint).hexdigest(),
                expected_checkpoint_head=checkpoint_audit["last_event_sha256"],
                expected_source_sha256=hashlib.sha256(source).hexdigest(),
                expected_source_head=source_audit["last_event_sha256"],
            ))

    def test_checkpoint_verification_rejects_tampered_archive_or_checkpoint(self):
        with TemporaryDirectory() as directory:
            source = self.make_ledger(Path(directory) / "ledger.jsonl")
            source_audit = verify_promotion_ledger_text(source.decode("utf-8"))
            checkpoint = build_rollback_compatible_checkpoint(
                source, expected_source_head=source_audit["last_event_sha256"],
            )
            checkpoint_audit = verify_promotion_ledger_text(checkpoint.decode("utf-8"))
            pins = {
                "expected_checkpoint_sha256": hashlib.sha256(checkpoint).hexdigest(),
                "expected_checkpoint_head": checkpoint_audit["last_event_sha256"],
                "expected_source_sha256": hashlib.sha256(source).hexdigest(),
                "expected_source_head": source_audit["last_event_sha256"],
            }
            self.assertFalse(verify_rollback_compatible_checkpoint(
                checkpoint + b" ", source, **pins,
            ))
            self.assertFalse(verify_rollback_compatible_checkpoint(
                checkpoint, source + b" ", **pins,
            ))

    def test_checkpoint_rejects_bad_source_head(self):
        with TemporaryDirectory() as directory:
            source = self.make_ledger(Path(directory) / "ledger.jsonl")
            with self.assertRaisesRegex(ValueError, "source_head_mismatch"):
                build_rollback_compatible_checkpoint(source, expected_source_head="0" * 64)

    def test_checkpoint_refuses_legacy_invalid_decision_ids(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            append_promotion_event(path, {
                "decision_id": "valid", "action": "promote",
                "record_id": "A", "accepted": True,
            })
            event = {
                "decision_id": "", "action": "revoke", "record_id": "A",
                "accepted": False,
            }
            from app.source_trust_registry import _event_hash
            event["previous_event_sha256"] = verify_promotion_ledger_text(
                path.read_text(),
            )["last_event_sha256"]
            event["event_sha256"] = _event_hash(event)
            with path.open("ab") as handle:
                handle.write((json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n").encode())
            source = path.read_bytes()
            source_audit = verify_promotion_ledger_text(source.decode("utf-8"))
            self.assertTrue(source_audit["valid"])
            self.assertTrue(source_audit["warnings"])
            with self.assertRaisesRegex(ValueError, "legacy_decision_ids_present"):
                build_rollback_compatible_checkpoint(
                    source, expected_source_head=source_audit["last_event_sha256"],
                )


if __name__ == "__main__":
    unittest.main()
