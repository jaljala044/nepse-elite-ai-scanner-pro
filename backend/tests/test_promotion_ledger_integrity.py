"""Synthetic regression cases for linear-time promotion ledger validation."""
import json
import os
import unittest
from tempfile import TemporaryDirectory
from pathlib import Path

from app.source_trust_registry import (
    _event_hash, verify_promotion_ledger_text, append_promotion_event,
    verify_promotion_ledger, active_promoted_record_ids,
)
from app.reviewed_capture_verification import load_verified_ledger_snapshot
import hashlib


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

    def test_legacy_invalid_decision_ids_remain_auditable_but_are_withheld(self):
        for value in (None, "", [], {}, False, 1):
            with self.subTest(value=value):
                result = audit(chain([value]))
                self.assertTrue(result["valid"])
                self.assertEqual(result["errors"], [])
                self.assertIn("line_1:legacy_invalid_decision_id_withheld",
                              result["warnings"])

    def test_legacy_invalid_decision_ids_remain_auditable_and_allow_valid_append(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            events = []
            previous = None
            for decision_id, action, record_id, accepted in (
                ("valid-prior", "promote", "OLD", True),
                (1, "revoke", "OLD", False),
                ("", "promote", "NEW", True),
            ):
                event = {
                    "decision_id": decision_id, "action": action,
                    "record_id": record_id, "accepted": accepted,
                    "previous_event_sha256": previous,
                }
                event["event_sha256"] = _event_hash(event)
                previous = event["event_sha256"]
                events.append(event)
            original_lines = [json.dumps(event, sort_keys=True, separators=(",", ":"))
                              for event in events]
            path.write_text("\n".join(original_lines) + "\n")

            result = verify_promotion_ledger(path)
            self.assertTrue(result["valid"])
            self.assertEqual(len(result["warnings"]), 2)
            self.assertEqual(path.read_text().splitlines(), original_lines)
            self.assertEqual(active_promoted_record_ids(path), set())

            appended = append_promotion_event(path, {
                "decision_id": "valid-next", "action": "reject",
                "record_id": None, "accepted": False,
            })
            self.assertFalse(appended["idempotent"])
            after = verify_promotion_ledger(path)
            self.assertTrue(after["valid"])
            self.assertEqual(len(after["events"]), 4)
            self.assertEqual(len(after["warnings"]), 2)
            self.assertEqual(active_promoted_record_ids(path), set())

    def test_valid_revocation_after_unrelated_legacy_warning(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            promotion = {
                "decision_id": "promote-A", "action": "promote",
                "record_id": "RECORD-A", "accepted": True,
                "previous_event_sha256": None,
            }
            promotion["event_sha256"] = _event_hash(promotion)
            legacy = {
                "decision_id": "", "action": "promote",
                "record_id": "RECORD-B", "accepted": True,
                "previous_event_sha256": promotion["event_sha256"],
            }
            legacy["event_sha256"] = _event_hash(legacy)
            path.write_text(
                json.dumps(promotion, sort_keys=True, separators=(",", ":")) + "\n"
                + json.dumps(legacy, sort_keys=True, separators=(",", ":")) + "\n"
            )
            self.assertEqual(active_promoted_record_ids(path), {"RECORD-A"})

            appended = append_promotion_event(path, {
                "decision_id": "revoke-A", "action": "revoke",
                "record_id": "RECORD-A", "accepted": False,
            })
            self.assertFalse(appended["idempotent"])
            audit_result = verify_promotion_ledger(path)
            self.assertTrue(audit_result["valid"])
            self.assertEqual(len(audit_result["warnings"]), 1)
            self.assertEqual(active_promoted_record_ids(path), set())

    def test_recordless_refused_revocation_is_audit_only_for_pinned_provider_snapshot(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            append_promotion_event(path, {
                "decision_id": "accepted-prior-promotion",
                "action": "promote", "record_id": "RECORD-1",
                "accepted": True,
            })
            append_promotion_event(path, {
                "decision_id": "refused-revocation-without-target",
                "action": "revoke", "record_id": None,
                "accepted": False,
                "reasons": ["record_id_required_for_revocation"],
            })
            audit_result = verify_promotion_ledger(path)
            self.assertTrue(audit_result["valid"])
            self.assertEqual(active_promoted_record_ids(path), {"RECORD-1"})
            raw = path.read_bytes()
            snapshot = load_verified_ledger_snapshot(
                path, trusted_ledger_sha256=hashlib.sha256(raw).hexdigest(),
                trusted_ledger_head=audit_result["last_event_sha256"],
            )
            self.assertIn("RECORD-1", snapshot.latest_by_record)
            self.assertEqual(
                json.loads(snapshot.latest_by_record["RECORD-1"])["decision_id"],
                "accepted-prior-promotion",
            )

    def test_targeted_rejection_deactivates_prior_promotion(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            append_promotion_event(path, {
                "decision_id": "accepted-promotion",
                "action": "promote", "record_id": "RECORD-1",
                "accepted": True,
            })
            append_promotion_event(path, {
                "decision_id": "targeted-rejection",
                "action": "reject", "record_id": "RECORD-1",
                "accepted": False,
            })
            self.assertEqual(active_promoted_record_ids(path), set())
            audit_result = verify_promotion_ledger(path)
            raw = path.read_bytes()
            snapshot = load_verified_ledger_snapshot(
                path, trusted_ledger_sha256=hashlib.sha256(raw).hexdigest(),
                trusted_ledger_head=audit_result["last_event_sha256"],
            )
            latest = json.loads(snapshot.latest_by_record["RECORD-1"])
            self.assertEqual(latest["decision_id"], "targeted-rejection")
            self.assertEqual(latest["action"], "revoke")
            self.assertEqual(latest["decision_action"], "reject")
            self.assertIs(latest["accepted"], False)
            # Simulate the merge-base reader: it only understands promote
            # and revoke. The persisted compatibility action must therefore
            # deactivate the old promotion after rollback as well.
            rollback_active = set()
            for event in audit_result["events"]:
                if event.get("action") == "promote" and event.get("accepted") is True:
                    rollback_active.add(event.get("record_id"))
                elif event.get("action") == "revoke":
                    rollback_active.discard(event.get("record_id"))
            self.assertEqual(rollback_active, set())
            retry = append_promotion_event(path, {
                "decision_id": "targeted-rejection",
                "action": "reject", "record_id": "RECORD-1",
                "accepted": False,
            })
            self.assertTrue(retry["idempotent"])

            append_promotion_event(path, {
                "decision_id": "reviewed-repromotion",
                "action": "promote", "record_id": "RECORD-1",
                "accepted": True,
            })
            self.assertEqual(active_promoted_record_ids(path), {"RECORD-1"})


    def test_valid_append_after_legacy_event_without_decision_id(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            legacy = {"decision_id": "legacy-no-newline", "action": "reject",
                      "record_id": None, "accepted": False,
                      "previous_event_sha256": None}
            legacy["event_sha256"] = _event_hash(legacy)
            path.write_text(json.dumps(legacy))  # Legacy final record has no newline.
            appended = append_promotion_event(path, {
                "decision_id": "valid-after-legacy", "action": "reject",
                "record_id": None, "accepted": False,
            })
            self.assertFalse(appended["idempotent"])
            self.assertTrue(verify_promotion_ledger(path)["valid"])
            self.assertEqual(len(verify_promotion_ledger(path)["events"]), 2)


    def test_legacy_first_event_over_64kib_remains_appendable(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            append_promotion_event(path, {
                "decision_id": "large-first-event", "action": "reject",
                "record_id": None, "accepted": False, "legacy_payload": "x" * 70000,
            })
            result = append_promotion_event(path, {
                "decision_id": "after-large-first-event", "action": "reject",
                "record_id": None, "accepted": False,
            })
            self.assertFalse(result["idempotent"])
            self.assertTrue(verify_promotion_ledger(path)["valid"])

    def test_rotation_config_fifo_is_rejected_without_blocking(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            fifo = root / "rotation-config.fifo"
            os.mkfifo(fifo)
            with self.assertRaisesRegex(ValueError, "promotion_ledger_rotation_config_invalid"):
                append_promotion_event(
                    root / "ledger.jsonl",
                    {"decision_id": "fifo-config", "action": "reject",
                     "record_id": None, "accepted": False},
                    rotation_config_path=fifo,
                    rotation_root=root,
                    rotation_signer_id="fifo-test",
                    rotation_signing_key=b"fifo-test-signing-key-material-at-least-32-bytes",
                )

    def test_legacy_ledger_fifo_probe_is_rejected_without_blocking(self):\n        with TemporaryDirectory() as directory:\n            fifo = Path(directory) / "ledger.fifo"\n            os.mkfifo(fifo)\n            with self.assertRaisesRegex(ValueError, "promotion ledger must be a bounded regular file"):\n                append_promotion_event(fifo, {\n                    "decision_id": "fifo-ledger", "action": "reject",\n                    "record_id": None, "accepted": False,\n                })\n    def test_append_enforces_exact_reader_size_limit(self):
        from unittest.mock import patch

        with TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            first = append_promotion_event(path, {
                "decision_id": "first", "action": "reject",
                "record_id": None, "accepted": False,
            })["event"]
            original = path.read_bytes()
            second = {
                "decision_id": "second", "action": "reject",
                "record_id": None, "accepted": False,
                "previous_event_sha256": first["event_sha256"],
            }
            second["event_sha256"] = _event_hash(second)
            next_line = (json.dumps(second, sort_keys=True,
                                    separators=(",", ":")) + "\n").encode()
            exact_size = len(original) + len(next_line)

            with patch("app.source_trust_registry.MAX_PROMOTION_LEDGER_BYTES",
                       exact_size - 1):
                with self.assertRaisesRegex(ValueError, "size limit exceeded"):
                    append_promotion_event(path, {
                        "decision_id": "second", "action": "reject",
                        "record_id": None, "accepted": False,
                    })
            self.assertEqual(path.read_bytes(), original)

            with patch("app.source_trust_registry.MAX_PROMOTION_LEDGER_BYTES",
                       exact_size):
                append_promotion_event(path, {
                    "decision_id": "second", "action": "reject",
                    "record_id": None, "accepted": False,
                })
            self.assertEqual(path.stat().st_size, exact_size)
            self.assertTrue(verify_promotion_ledger(path)["valid"])

    def test_legacy_rejection_event_retry_is_idempotent(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            legacy = {
                "decision_id": "legacy-reject-A", "action": "reject",
                "record_id": "RECORD-A", "accepted": False,
                "previous_event_sha256": None,
            }
            legacy["event_sha256"] = _event_hash(legacy)
            path.write_text(json.dumps(legacy, sort_keys=True, separators=(",", ":")) + "\n")
            retry = append_promotion_event(path, {
                "decision_id": "legacy-reject-A", "action": "reject",
                "record_id": "RECORD-A", "accepted": False,
            })
            self.assertTrue(retry["idempotent"])
            self.assertEqual(path.read_text().splitlines(), [
                json.dumps(legacy, sort_keys=True, separators=(",", ":"))
            ])

    def test_partial_append_failure_restores_verified_prior_bytes(self):
        from unittest.mock import patch

        with TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            append_promotion_event(path, {
                "decision_id": "prior", "action": "promote",
                "record_id": "RECORD-A", "accepted": True,
            })
            before = path.read_bytes()
            real_write = os.write
            calls = 0

            def partial_then_fail(fd, payload):
                nonlocal calls
                calls += 1
                if calls == 1:
                    return real_write(fd, payload[:5])
                raise OSError("simulated disk full")

            with patch("app.source_trust_registry.os.write",
                       side_effect=partial_then_fail):
                with self.assertRaisesRegex(OSError, "simulated disk full"):
                    append_promotion_event(path, {
                        "decision_id": "next", "action": "revoke",
                        "record_id": "RECORD-A", "accepted": False,
                    })
            self.assertEqual(path.read_bytes(), before)
            self.assertTrue(verify_promotion_ledger(path)["valid"])
            append_promotion_event(path, {
                "decision_id": "retry-after-failure", "action": "revoke",
                "record_id": "RECORD-A", "accepted": False,
            })
            self.assertTrue(verify_promotion_ledger(path)["valid"])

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

    def test_oversized_json_integer_is_reported_as_invalid_event(self):
        result = verify_promotion_ledger_text(
            '{"decision_id":"oversized","large":' + ("9" * 5000) + '}'
        )
        self.assertFalse(result["valid"])
        self.assertIn("line_1:invalid_json_event", result["errors"])

    def test_deeply_nested_event_is_denied_without_raising(self):
        from unittest.mock import patch

        # Simulate the parser's recursion-limit failure deterministically;
        # recursion thresholds differ between supported Python runtimes.
        with patch("app.source_trust_registry.json.loads",
                   side_effect=RecursionError("maximum recursion depth exceeded")):
            result = verify_promotion_ledger_text('{"decision_id":"deep"}')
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
