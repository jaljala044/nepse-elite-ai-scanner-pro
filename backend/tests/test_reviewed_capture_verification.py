"""Synthetic evidence only; no source promotion or live recommendation."""
import copy
import hashlib
import hmac
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.reviewed_capture_verification import (
    normalized_record_sha256, verify_reviewed_capture, load_verified_ledger_snapshot,
)
from app.source_trust_registry import (
    SourcePolicy, REQUIRED_CHECKS, build_source_registry,
    build_promotion_event, append_promotion_event, _event_hash,
)


class ReviewedCaptureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "ledger.jsonl"
        self.raw = b"symbol,close\nSYNTH,100\nOTHER,101\n"
        self.key = b"synthetic-test-key-not-for-deployment"
        self.cutoff = "2026-01-05T12:00:00Z"
        self.record = {
            "record_id": "synthetic-row-1", "source_id": "synthetic-source",
            "record_type": "ohlcv", "session_date": "2026-01-05",
            "symbol": "SYNTH", "security_id": "synthetic-id",
            "horizon": "swing", "decision_cutoff": self.cutoff,
            "policy_version": "v3.1.1", "parser_version": "test-parser",
            "schema_version": "test-schema",
            "available_at": "2026-01-05T10:00:00Z",
            "source_payload_sha256": hashlib.sha256(self.raw).hexdigest(),
            "source_validation_status": "review_required",
            "finality_status": "provisional", "close": 100,
        }
        self.registry = build_source_registry([SourcePolicy(
            source_id="synthetic-source", publisher_name="Synthetic fixture",
            trust_tier="exchange_primary", allowed_record_types=("ohlcv",),
            canonical_record_types=("ohlcv",), status="active",
            effective_from="2026-01-01", effective_to=None,
            reviewer="test-reviewer", reviewed_at="2026-01-01T00:00:00Z",
            evidence_refs=("synthetic-only",),
        )])
        self.pin = self.registry["registry_sha256"]
        self.validation = {
            **{k: self.record[k] for k in (
                "symbol", "security_id", "horizon", "decision_cutoff",
                "policy_version", "record_id", "source_id", "record_type",
                "parser_version", "schema_version",
            )},
            "payload_sha256": self.record["source_payload_sha256"],
            "normalized_record_sha256": normalized_record_sha256(self.record),
            "registry_sha256": self.pin, "decision_id": "test-promotion",
            "validation_id": "test-validation", "reviewer": "test-reviewer",
            "validated_at": "2026-01-05T11:00:00Z",
            "checks": {k: "passed" for k in REQUIRED_CHECKS["ohlcv"]},
            "evidence_refs": {k: ["synthetic-only"] for k in REQUIRED_CHECKS["ohlcv"]},
        }
        self.sign()
        event = build_promotion_event(
            decision_id="test-promotion", action="promote", record=self.record,
            registry=self.registry, raw_payload_sha256=self.record["source_payload_sha256"],
            validation=self.validation, decision_time=self.cutoff,
            trusted_registry_sha256=self.pin, reviewer_keys={"test-reviewer": self.key},
        )
        self.assertTrue(event["accepted"], event)
        self.event = append_promotion_event(self.path, event)["event"]
        self.head = self.event["event_sha256"]
        self.snapshot_sha = hashlib.sha256(self.path.read_bytes()).hexdigest()

    def sign(self):
        body = {k: v for k, v in self.validation.items() if k != "signature"}
        self.validation["signature"] = hmac.new(
            self.key, json.dumps(body, sort_keys=True, separators=(",", ":")).encode(),
            hashlib.sha256,
        ).hexdigest()

    def verify(self, **changes):
        args = dict(
            record=self.record, raw_payload=self.raw, validation=self.validation,
            registry=self.registry, trusted_registry_sha256=self.pin,
            ledger_path=self.path, trusted_ledger_head=self.head,
            trusted_ledger_sha256=self.snapshot_sha,
            reviewer_keys={"test-reviewer": self.key},
            expected_symbol="SYNTH", expected_security_id="synthetic-id",
            expected_horizon="swing", expected_cutoff=self.cutoff,
            expected_policy_version="v3.1.1", decision_id="test-promotion",
        )
        args.update(changes)
        return verify_reviewed_capture(**args)


    def test_promotion_builder_rejects_nonstring_or_blank_decision_ids(self):
        for decision_id in (None, 1, True, [], {}, "", "   "):
            with self.subTest(decision_id=decision_id):
                with self.assertRaisesRegex(ValueError, "decision_id is required"):
                    build_promotion_event(
                        decision_id=decision_id, action="reject", record={},
                        registry=self.registry, raw_payload_sha256="0" * 64,
                        validation={}, decision_time=self.cutoff,
                        trusted_registry_sha256=self.pin,
                        reviewer_keys={"test-reviewer": self.key},
                    )

    def test_signed_batch_and_row_verify_without_promoting_bronze(self):
        self.assertTrue(self.verify())
        self.assertEqual(self.record["finality_status"], "provisional")
        self.assertEqual(self.record["source_validation_status"], "review_required")

    def test_stored_acceptance_must_be_json_boolean_true_not_integer_one(self):
        event = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertIs(event["accepted"], True)
        event["accepted"] = 1
        event["event_sha256"] = _event_hash(event)
        self.path.write_text(
            json.dumps(event, sort_keys=True, separators=(",", ":")) + "\\n",
            encoding="utf-8",
        )
        self.head = event["event_sha256"]
        self.snapshot_sha = hashlib.sha256(self.path.read_bytes()).hexdigest()
        self.assertFalse(self.verify())

    def test_ledger_snapshot_size_limit_is_enforced_on_read(self):
        from unittest.mock import patch
        with patch("app.reviewed_capture_verification.MAX_PROMOTION_LEDGER_BYTES", 1):
            with self.assertRaisesRegex(ValueError, "artifact_file_type_or_size_invalid|artifact_size_limit_exceeded"):
                load_verified_ledger_snapshot(
                    self.path, trusted_ledger_sha256=self.snapshot_sha,
                    trusted_ledger_head=self.head,
                )
            with self.assertRaisesRegex(ValueError, "promotion_snapshot_size_or_type_invalid"):
                load_verified_ledger_snapshot(
                    self.path, trusted_ledger_sha256=self.snapshot_sha,
                    trusted_ledger_head=self.head, snapshot_bytes=self.path.read_bytes(),
                )

    def test_raw_capture_tamper(self):
        self.assertFalse(self.verify(raw_payload=self.raw + b"tamper"))

    def test_normalized_row_tamper(self):
        self.assertFalse(self.verify(record={**self.record, "close": 999}))

    def test_forged_status(self):
        self.assertFalse(self.verify(record={
            **self.record, "source_validation_status": "verified", "finality_status": "final",
        }))

    def test_cross_record_replay(self):
        self.assertFalse(self.verify(record={**self.record, "record_id": "other"}))

    def test_equivalent_cutoff_offset_matches_signed_instant(self):
        self.assertTrue(self.verify(expected_cutoff="2026-01-05T17:45:00+05:45"))

    def test_context_replay(self):
        for field, value in (
            ("expected_symbol", "OTHER"), ("expected_security_id", "other-id"),
            ("expected_horizon", "positional"), ("expected_cutoff", "2026-01-06T12:00:00Z"),
            ("expected_policy_version", "unknown"),
        ):
            with self.subTest(field=field):
                self.assertFalse(self.verify(**{field: value}))

    def test_untrusted_reviewer(self):
        self.assertFalse(self.verify(reviewer_keys={"test-reviewer": b"wrong"}))

    def test_missing_or_wrong_pins(self):
        self.assertFalse(self.verify(trusted_registry_sha256="0" * 64))
        self.assertFalse(self.verify(trusted_ledger_head="0" * 64))
        self.assertFalse(self.verify(trusted_ledger_head=""))

    def test_revocation_and_old_ledger_pin(self):
        event = build_promotion_event(
            decision_id="test-revoke", action="revoke", record=self.record,
            registry=self.registry, raw_payload_sha256=self.record["source_payload_sha256"],
            validation=self.validation, decision_time=self.cutoff,
            trusted_registry_sha256=self.pin, reviewer_keys={"test-reviewer": self.key},
        )
        head = append_promotion_event(self.path, event)["event"]["event_sha256"]
        self.assertFalse(self.verify())
        self.assertFalse(self.verify(trusted_ledger_head=head,
            trusted_ledger_sha256=hashlib.sha256(self.path.read_bytes()).hexdigest()))

    def test_recomputed_normalized_digest_without_signature(self):
        altered = {**self.record, "close": 999}
        claim = {**self.validation, "normalized_record_sha256": normalized_record_sha256(altered)}
        self.assertFalse(self.verify(record=altered, validation=claim))

    def test_signed_row_without_matching_promotion(self):
        self.record["close"] = 999
        self.validation["normalized_record_sha256"] = normalized_record_sha256(self.record)
        self.sign()
        self.assertFalse(self.verify())

    def test_missing_ledger(self):
        self.assertFalse(self.verify(ledger_path=self.path.with_name("missing.jsonl")))

    def test_same_event_hash_different_snapshot(self):
        # Whitespace changes do not change the existing canonical event hash.
        # The full-file pin must still reject a changed byte sequence.
        self.path.write_bytes(b" " + self.path.read_bytes())
        self.assertFalse(self.verify())

    def test_missing_or_wrong_snapshot_pin(self):
        self.assertFalse(self.verify(trusted_ledger_sha256=""))
        self.assertFalse(self.verify(trusted_ledger_sha256="0" * 64))

    def test_recordless_rejection_does_not_hide_prior_promotion(self):
        event = build_promotion_event(
            decision_id="recordless-reject", action="reject", record={},
            registry=self.registry, raw_payload_sha256="0" * 64,
            validation={}, decision_time=self.cutoff,
            trusted_registry_sha256=self.pin,
            reviewer_keys={"test-reviewer": self.key},
        )
        self.assertIsNone(event["record_id"])
        self.assertFalse(event["accepted"])
        appended = append_promotion_event(self.path, event)["event"]
        snapshot = load_verified_ledger_snapshot(
            self.path, trusted_ledger_sha256=hashlib.sha256(self.path.read_bytes()).hexdigest(),
            trusted_ledger_head=appended["event_sha256"])
        self.assertIn(self.record["record_id"], snapshot.latest_by_record)

    def test_recordless_refused_revocation_is_audit_only(self):
        event = build_promotion_event(
            decision_id="recordless-revoke", action="revoke", record={},
            registry=self.registry, raw_payload_sha256="0" * 64,
            validation={}, decision_time=self.cutoff,
            trusted_registry_sha256=self.pin,
            reviewer_keys={"test-reviewer": self.key},
        )
        self.assertIsNone(event["record_id"])
        self.assertFalse(event["accepted"])
        appended = append_promotion_event(self.path, event)["event"]
        snapshot = load_verified_ledger_snapshot(
            self.path, trusted_ledger_sha256=hashlib.sha256(self.path.read_bytes()).hexdigest(),
            trusted_ledger_head=appended["event_sha256"])
        self.assertIn(self.record["record_id"], snapshot.latest_by_record)

    def test_accepted_event_without_record_id_rejected_from_snapshot(self):
        event = append_promotion_event(self.path, {
            "decision_id": "bad-missing-record", "action": "promote",
            "record_id": None, "accepted": True,
        })["event"]
        with self.assertRaisesRegex(ValueError, "record_id_invalid"):
            load_verified_ledger_snapshot(
                self.path, trusted_ledger_sha256=hashlib.sha256(self.path.read_bytes()).hexdigest(),
                trusted_ledger_head=event["event_sha256"])

    def test_registry_tamper(self):
        registry = copy.deepcopy(self.registry)
        registry["sources"][0]["status"] = "revoked"
        self.assertFalse(self.verify(registry=registry))


if __name__ == "__main__":
    unittest.main()
