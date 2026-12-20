"""Synthetic tests for bounded, rollback-compatible ledger checkpoint projection."""
import hashlib
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.source_trust_registry import (
    append_promotion_event, verify_promotion_ledger_text,
)
from app.promotion_ledger_rotation import (
    _assert_history_budget, _find_historical_decision, _write_immutable_at,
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
            self.assertEqual(
                checkpoint_audit["events"][0]["decision_id"],
                "checkpoint/" + hashlib.sha256(source).hexdigest(),
            )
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
            self.assertIs(by_record["B"]["accepted"], True)
            self.assertFalse(any(key.startswith("checkpoint_") for key in by_record["B"]))

    def test_chained_checkpoint_preserves_original_decision_metadata(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            append_promotion_event(path, {
                "decision_id": "accepted-A", "action": "promote",
                "record_id": "A", "accepted": True,
            })
            append_promotion_event(path, {
                "decision_id": "rejected-A", "action": "reject",
                "record_id": "A", "accepted": False,
            })
            source = path.read_bytes()
            source_audit = verify_promotion_ledger_text(source.decode("utf-8"))
            first = build_rollback_compatible_checkpoint(
                source, expected_source_head=source_audit["last_event_sha256"],
            )
            first_audit = verify_promotion_ledger_text(first.decode("utf-8"))
            first_event = next(
                event for event in first_audit["events"]
                if event.get("record_id") == "A"
            )
            original_metadata = {
                "checkpoint_original_action": first_event["checkpoint_original_action"],
                "checkpoint_original_accepted": first_event["checkpoint_original_accepted"],
                "checkpoint_original_event_sha256": first_event["checkpoint_original_event_sha256"],
            }

            second = build_rollback_compatible_checkpoint(
                first, expected_source_head=first_audit["last_event_sha256"],
            )
            second_audit = verify_promotion_ledger_text(second.decode("utf-8"))
            second_event = next(
                event for event in second_audit["events"]
                if event.get("record_id") == "A"
            )
            self.assertEqual(
                {key: second_event[key] for key in original_metadata},
                original_metadata,
            )
            self.assertEqual(second_event["checkpoint_original_action"], "reject")
            self.assertIs(second_event["checkpoint_original_accepted"], False)
            self.assertEqual(
                second_event["checkpoint_original_event_sha256"],
                source_audit["events"][-1]["event_sha256"],
            )

    def test_refused_promotion_preserves_prior_active_state_and_capture_body(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "ledger.jsonl"
            append_promotion_event(path, {
                "decision_id": "accepted-A", "action": "promote",
                "record_id": "A", "accepted": True,
                "source_payload_sha256": "a" * 64,
            })
            append_promotion_event(path, {
                "decision_id": "refused-repromotion-A", "action": "promote",
                "record_id": "A", "accepted": False,
                "reasons": ["review_checks_failed"],
            })
            source = path.read_bytes()
            source_audit = verify_promotion_ledger_text(source.decode("utf-8"))
            checkpoint = build_rollback_compatible_checkpoint(
                source, expected_source_head=source_audit["last_event_sha256"],
            )
            checkpoint_audit = verify_promotion_ledger_text(checkpoint.decode("utf-8"))
            self.assertEqual(current_active_record_ids(source), {"A"})
            self.assertEqual(legacy_active_record_ids(checkpoint), {"A"})
            projected = [
                event for event in checkpoint_audit["events"]
                if event.get("record_id") == "A"
            ]
            self.assertEqual(len(projected), 2)
            original = source_audit["events"][0]
            self.assertEqual(
                {k: v for k, v in projected[0].items()
                 if k not in {"previous_event_sha256", "event_sha256"}},
                {k: v for k, v in original.items()
                 if k not in {"previous_event_sha256", "event_sha256"}},
            )
            self.assertTrue(projected[0]["accepted"])
            self.assertEqual(projected[0]["action"], "promote")
            # The later refusal must remain the latest event for readback:
            # it cannot be silently converted into an accepted capture.
            self.assertEqual(projected[1]["decision_id"], "refused-repromotion-A")
            self.assertFalse(projected[1]["accepted"])
            self.assertEqual(projected[1]["action"], "promote")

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

    def test_frozen_prechange_format_one_checkpoint_remains_verifiable(self):
        # Literal bytes captured from the merge-base format-1 encoding.
        # This fixture is intentionally not generated by the current builder.
        source = (
            b'{"accepted":true,"action":"promote","decision_id":"legacy-promote-A",'
            b'"event_sha256":"57673e6b311cd207a8d77dc1166702a4b5163db1e057ee74c47f6f1744a70efa",'
            b'"previous_event_sha256":null,"record_id":"A"}\n'
        )
        checkpoint = (
            b'{"accepted":false,"action":"checkpoint","checkpoint_format":1,'
            b'"checkpoint_record_count":1,'
            b'"checkpoint_source_head":"57673e6b311cd207a8d77dc1166702a4b5163db1e057ee74c47f6f1744a70efa",'
            b'"checkpoint_source_sha256":"cf6c01e5f5798a983b5dd26edd41b00d144847fef24070d7a42d5d43856f388d",'
            b'"decision_id":"checkpoint/cf6c01e5f5798a983b5dd26edd41b00d144847fef24070d7a42d5d43856f388d",'
            b'"event_sha256":"56b01265113c447b73af12196df48a4e29dc832c2f1c856d5c0482da245af5b1",'
            b'"previous_event_sha256":null,"record_id":null,"schema_version":1}\n'
            b'{"accepted":true,"action":"promote","decision_id":"legacy-promote-A",'
            b'"event_sha256":"57673e6b311cd207a8d77dc1166702a4b5163db1e057ee74c47f6f1744a70efa",'
            b'"previous_event_sha256":"56b01265113c447b73af12196df48a4e29dc832c2f1c856d5c0482da245af5b1",'
            b'"record_id":"A"}\n'
        )
        self.assertEqual(
            hashlib.sha256(source).hexdigest(),
            "cf6c01e5f5798a983b5dd26edd41b00d144847fef24070d7a42d5d43856f388d",
        )
        checkpoint_audit = verify_promotion_ledger_text(checkpoint.decode("utf-8"))
        self.assertTrue(checkpoint_audit["valid"])
        self.assertEqual(checkpoint_audit["events"][0]["checkpoint_format"], 1)
        self.assertTrue(verify_rollback_compatible_checkpoint(
            checkpoint, source,
            expected_checkpoint_sha256=hashlib.sha256(checkpoint).hexdigest(),
            expected_checkpoint_head=checkpoint_audit["last_event_sha256"],
            expected_source_sha256=hashlib.sha256(source).hexdigest(),
            expected_source_head="57673e6b311cd207a8d77dc1166702a4b5163db1e057ee74c47f6f1744a70efa",
        ))

    def test_format_one_legacy_source_bytes_marker_remains_verifiable(self):
        with TemporaryDirectory() as directory:
            source = self.make_ledger(Path(directory) / "ledger.jsonl")
            source_audit = verify_promotion_ledger_text(source.decode("utf-8"))
            checkpoint = build_rollback_compatible_checkpoint(
                source, expected_source_head=source_audit["last_event_sha256"],
                checkpoint_format=1,
            )
            checkpoint_audit = verify_promotion_ledger_text(checkpoint.decode("utf-8"))
            marker = checkpoint_audit["events"][0]
            self.assertEqual(marker["checkpoint_format"], 1)
            self.assertEqual(marker["decision_id"], "checkpoint/" + hashlib.sha256(source).hexdigest())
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


    def test_signed_rotation_manifest_binds_archive_checkpoint_and_generation(self):
        from app.promotion_ledger_checkpoint import (
            build_signed_rotation_manifest,
            verify_signed_rotation_manifest,
        )

        key = b"rotation-signing-key-material-32-bytes-minimum"
        archive = b"immutable original ledger bytes"
        checkpoint = b"verified checkpoint bytes"
        source_head = "1" * 64
        checkpoint_head = "2" * 64
        manifest = build_signed_rotation_manifest(
            generation=1,
            archive_name="ledger-generation-1.jsonl",
            archive_bytes=archive,
            source_head=source_head,
            checkpoint_name="ledger-checkpoint-1.jsonl",
            checkpoint_bytes=checkpoint,
            checkpoint_head=checkpoint_head,
            previous_manifest_sha256=None,
            signer_id="deployment-key-1",
            signing_key=key,
        )
        digest = hashlib.sha256(manifest).hexdigest()
        self.assertTrue(verify_signed_rotation_manifest(
            manifest,
            trusted_manifest_sha256=digest,
            signer_keys={"deployment-key-1": key},
            expected_generation=1,
            expected_previous_manifest_sha256=None,
        ))
        parsed = json.loads(manifest)
        self.assertEqual(parsed["archive_size"], len(archive))
        self.assertEqual(parsed["archive_sha256"], hashlib.sha256(archive).hexdigest())
        self.assertEqual(parsed["checkpoint_size"], len(checkpoint))
        self.assertEqual(parsed["checkpoint_sha256"], hashlib.sha256(checkpoint).hexdigest())
        self.assertFalse(verify_signed_rotation_manifest(
            manifest,
            trusted_manifest_sha256=digest,
            signer_keys={"deployment-key-1": key},
            expected_generation=2,
            expected_previous_manifest_sha256=None,
        ))
        self.assertFalse(verify_signed_rotation_manifest(
            manifest,
            trusted_manifest_sha256=digest,
            signer_keys={"deployment-key-1": key},
            expected_generation=1,
            expected_previous_manifest_sha256="3" * 64,
        ))
        self.assertFalse(verify_signed_rotation_manifest(
            manifest,
            trusted_manifest_sha256="0" * 64,
            signer_keys={"deployment-key-1": key},
            expected_generation=1,
            expected_previous_manifest_sha256=None,
        ))

    def test_signed_rotation_manifest_rejects_tampering_and_untrusted_signer(self):
        from app.promotion_ledger_checkpoint import (
            build_signed_rotation_manifest,
            verify_signed_rotation_manifest,
        )

        key = b"rotation-signing-key-material-32-bytes-minimum"
        manifest = build_signed_rotation_manifest(
            generation=1,
            archive_name="archive-1.jsonl",
            archive_bytes=b"archive",
            source_head="a" * 64,
            checkpoint_name="checkpoint-1.jsonl",
            checkpoint_bytes=b"checkpoint",
            checkpoint_head="b" * 64,
            previous_manifest_sha256=None,
            signer_id="trusted",
            signing_key=key,
        )
        digest = hashlib.sha256(manifest).hexdigest()
        self.assertFalse(verify_signed_rotation_manifest(
            manifest + b" ",
            trusted_manifest_sha256=digest,
            signer_keys={"trusted": key},
            expected_generation=1,
            expected_previous_manifest_sha256=None,
        ))
        self.assertFalse(verify_signed_rotation_manifest(
            manifest,
            trusted_manifest_sha256=digest,
            signer_keys={"other": key},
            expected_generation=1,
            expected_previous_manifest_sha256=None,
        ))
        self.assertFalse(verify_signed_rotation_manifest(
            manifest,
            trusted_manifest_sha256=digest,
            signer_keys={"trusted": b"short"},
            expected_generation=1,
            expected_previous_manifest_sha256=None,
        ))

    def test_signed_rotation_manifest_requires_safe_names_and_linked_generations(self):
        from app.promotion_ledger_checkpoint import build_signed_rotation_manifest

        key = b"rotation-signing-key-material-32-bytes-minimum"
        with self.assertRaisesRegex(ValueError, "name_invalid"):
            build_signed_rotation_manifest(
                generation=1,
                archive_name="../escape.jsonl",
                archive_bytes=b"archive",
                source_head="a" * 64,
                checkpoint_name="checkpoint.jsonl",
                checkpoint_bytes=b"checkpoint",
                checkpoint_head="b" * 64,
                previous_manifest_sha256=None,
                signer_id="trusted",
                signing_key=key,
            )
        with self.assertRaisesRegex(ValueError, "name_invalid"):
            build_signed_rotation_manifest(
                generation=1,
                archive_name="same.jsonl",
                archive_bytes=b"archive",
                source_head="a" * 64,
                checkpoint_name="same.jsonl",
                checkpoint_bytes=b"checkpoint",
                checkpoint_head="b" * 64,
                previous_manifest_sha256=None,
                signer_id="trusted",
                signing_key=key,
            )
        with self.assertRaisesRegex(ValueError, "generation_link_invalid"):
            build_signed_rotation_manifest(
                generation=2,
                archive_name="archive-2.jsonl",
                archive_bytes=b"archive",
                source_head="a" * 64,
                checkpoint_name="checkpoint-2.jsonl",
                checkpoint_bytes=b"checkpoint",
                checkpoint_head="b" * 64,
                previous_manifest_sha256=None,
                signer_id="trusted",
                signing_key=key,
            )


    def test_rotation_artifact_verifier_checks_signed_manifest_and_exact_pair(self):
        from app.promotion_ledger_checkpoint import (
            build_signed_rotation_manifest,
            verify_rotation_artifacts,
        )

        with TemporaryDirectory() as directory:
            archive = self.make_ledger(Path(directory) / "source.jsonl")
            source_audit = verify_promotion_ledger_text(archive.decode("utf-8"))
            checkpoint = build_rollback_compatible_checkpoint(
                archive, expected_source_head=source_audit["last_event_sha256"],
            )
            checkpoint_audit = verify_promotion_ledger_text(checkpoint.decode("utf-8"))
            key = b"rotation-signing-key-material-32-bytes-minimum"
            manifest = build_signed_rotation_manifest(
                generation=1,
                archive_name="archive-1.jsonl",
                archive_bytes=archive,
                source_head=source_audit["last_event_sha256"],
                checkpoint_name="checkpoint-1.jsonl",
                checkpoint_bytes=checkpoint,
                checkpoint_head=checkpoint_audit["last_event_sha256"],
                previous_manifest_sha256=None,
                signer_id="trusted",
                signing_key=key,
            )
            pins = {
                "trusted_manifest_sha256": hashlib.sha256(manifest).hexdigest(),
                "signer_keys": {"trusted": key},
                "expected_generation": 1,
                "expected_previous_manifest_sha256": None,
            }
            verified = verify_rotation_artifacts(manifest, archive, checkpoint, **pins)
            self.assertIsNotNone(verified)
            self.assertEqual(verified["source_head"], source_audit["last_event_sha256"])
            self.assertEqual(verified["checkpoint_head"], checkpoint_audit["last_event_sha256"])
            self.assertIsNone(verify_rotation_artifacts(
                manifest, archive + b"tamper", checkpoint, **pins,
            ))
            self.assertIsNone(verify_rotation_artifacts(
                manifest, archive, checkpoint + b"tamper", **pins,
            ))
            self.assertIsNone(verify_rotation_artifacts(
                manifest, archive, checkpoint, **{
                    **pins, "signer_keys": {"untrusted": key},
                },
            ))

    def test_rotation_temp_file_is_removed_when_preparation_write_fails(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            root_fd = os.open(str(root), os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
            try:
                with patch("app.promotion_ledger_rotation._write_all",
                           side_effect=OSError("simulated disk full")):
                    with self.assertRaisesRegex(OSError, "simulated disk full"):
                        _write_immutable_at(root_fd, "archive-g1.jsonl", b"payload")
            finally:
                os.close(root_fd)
            self.assertEqual({item.name for item in root.iterdir()}, {".rotation-tmp"})
            self.assertEqual(list((root / ".rotation-tmp").iterdir()), [])

    def test_history_discovery_allows_unrelated_0644_file_but_not_manifest_archive(self):
        from app.promotion_ledger_checkpoint import build_signed_rotation_manifest

        with TemporaryDirectory() as directory:
            root = Path(directory)
            source_path = root / "source.jsonl"
            append_promotion_event(source_path, {
                "decision_id": "history-fixture", "action": "promote",
                "record_id": "A", "accepted": True,
            })
            archive = source_path.read_bytes()
            source_audit = verify_promotion_ledger_text(archive.decode("utf-8"))
            checkpoint = build_rollback_compatible_checkpoint(
                archive, expected_source_head=source_audit["last_event_sha256"],
            )
            checkpoint_audit = verify_promotion_ledger_text(checkpoint.decode("utf-8"))
            archive_path = root / "legacy-flat-ledger.jsonl"
            checkpoint_path = root / "checkpoint-g1.jsonl"
            manifest_path = root / "manifest-g1.json"
            archive_path.write_bytes(archive)
            archive_path.chmod(0o644)
            checkpoint_path.write_bytes(checkpoint)
            checkpoint_path.chmod(0o600)
            key = b"rotation-signing-key-material-32-bytes-minimum"
            manifest = build_signed_rotation_manifest(
                generation=1, archive_name=archive_path.name, archive_bytes=archive,
                source_head=source_audit["last_event_sha256"],
                checkpoint_name=checkpoint_path.name, checkpoint_bytes=checkpoint,
                checkpoint_head=checkpoint_audit["last_event_sha256"],
                previous_manifest_sha256=None, signer_id="legacy-permission-test",
                signing_key=key,
            )
            manifest_path.write_bytes(manifest)
            manifest_path.chmod(0o600)
            current = {
                "rotation_generation": 1,
                "rotation_manifest_sha256": hashlib.sha256(manifest).hexdigest(),
                "rotation_previous_manifest_sha256": None,
                "rotation_manifest_path": str(manifest_path),
            }
            with self.assertRaisesRegex(
                ValueError, "rotation_history_artifact_permissions_invalid",
            ):
                _find_historical_decision(
                    current, root, {"legacy-permission-test": key}, "not-present",
                )

    def test_rotation_budget_ignores_orphan_staging_at_exact_admission_limit(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            staging = root / ".rotation-tmp"
            staging.mkdir(mode=0o700)
            (staging / "manifest-g2-abandoned.tmp").write_bytes(b"x" * 1024)
            archive = root / "ledger-generation-1.jsonl"
            checkpoint = root / "snapshot-generation-1.jsonl"
            archive.write_bytes(b"a" * 20)
            checkpoint.write_bytes(b"c" * 20)
            archive.chmod(0o600)
            checkpoint.chmod(0o600)
            legacy = root / "legacy-flat-ledger.jsonl"
            legacy.write_bytes(b"l" * 20)
            legacy.chmod(0o644)
            proposed = [{
                "archive_name": archive.name, "archive_bytes": b"a" * 20,
                "checkpoint_name": checkpoint.name, "checkpoint_bytes": b"c" * 20,
                "manifest_name": "manifest-generation-2.json", "manifest_bytes": b"m" * 4,
            }]
            with patch("app.promotion_ledger_rotation.MAX_ROTATION_HISTORY_BYTES", 64), \
                    patch("app.promotion_ledger_rotation.MAX_ROTATION_HISTORY_GENERATIONS", 1):
                # Three existing small files plus the pending manifest exactly
                # fill the four-file/64-byte admission limits; the orphan temp
                # file is staged outside the signed-history inventory.
                _assert_history_budget(root, proposed)

    def test_history_discovery_ignores_legacy_0644_flat_file_and_orphan_staging(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            legacy = root / "legacy-flat-ledger.jsonl"
            legacy.write_text(json.dumps({
                "schema_version": 1, "archive_name": "archive.jsonl",
                "checkpoint_name": "checkpoint.jsonl", "signature": "untrusted",
            }), encoding="utf-8")
            legacy.chmod(0o644)
            staging = root / ".rotation-tmp"
            staging.mkdir(mode=0o700)
            (staging / "manifest-g1-abandoned.tmp").write_bytes(b"partial manifest")
            current = {
                "rotation_generation": 1,
                "rotation_manifest_sha256": "a" * 64,
                "rotation_previous_manifest_sha256": None,
                "rotation_manifest_path": str(root / "manifest-g1.json"),
            }
            with self.assertRaisesRegex(
                ValueError, "rotation_history_manifest_link_missing_or_ambiguous",
            ):
                _find_historical_decision(current, root, {}, "pending-revocation")

    def test_rotation_budget_counts_legacy_named_large_artifacts(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "ledger-generation-1.jsonl").write_bytes(b"x" * 128)
            with patch("app.promotion_ledger_rotation.MAX_ROTATION_HISTORY_BYTES", 127):
                with self.assertRaisesRegex(ValueError, "rotation_history_byte_budget_exhausted"):
                    _assert_history_budget(root, [])


if __name__ == "__main__":
    unittest.main()
