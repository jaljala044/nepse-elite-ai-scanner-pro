"""Deployment provider bootstrap tests; fixtures are synthetic and never production evidence."""
import base64
import csv
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app.reviewed_risk_provider import load_reviewed_risk_provider
from app.source_trust_registry import (
    SourcePolicy, append_promotion_event, build_source_registry,
)


class ReviewedRiskProviderConfigTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.manifest = self.write("manifest.json", {
            "schema_version": 1, "as_of": "2026-01-05",
            "published_at": "2026-01-05T10:00:00Z", "records": [],
        })
        registry = build_source_registry([SourcePolicy(
            source_id="synthetic-source", publisher_name="Synthetic only",
            trust_tier="exchange_primary", allowed_record_types=("ohlcv",),
            canonical_record_types=("ohlcv",), status="active",
            effective_from="2020-01-01", effective_to=None,
            reviewer="synthetic-reviewer", reviewed_at="2020-01-01T00:00:00Z",
            evidence_refs=("synthetic-fixture",),
        )])
        self.registry_value = registry
        self.registry = self.write("registry.json", registry)
        self.ledger = self.root / "ledger.jsonl"
        event = append_promotion_event(self.ledger, {
            "decision_id": "synthetic-config-rejection",
            "action": "reject", "record_id": None, "accepted": False,
        })["event"]
        self.ledger_head = event["event_sha256"]
        self.attestations = self.write("attestations.json", {
            "a" * 64: {"decision_id": "synthetic-review", "validation": {}},
        })
        self.calendar = self.root / "session-calendar.csv"
        with self.calendar.open("w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow([
                "date", "status", "source_id", "evidence_uri",
                "raw_evidence_sha256", "published_at", "retrieved_at_utc",
                "verified_at_utc", "scope", "notes",
            ])
            writer.writerow([
                "2026-01-05", "verified_open", "synthetic-source",
                "https://example.invalid/calendar", "a" * 64, "",
                "2026-01-05T11:00:00Z", "2026-01-05T11:01:00Z",
                "synthetic", "Synthetic test calendar only",
            ])
        self.calendar.chmod(0o600)
        self.capture_root = self.root / "captures"
        self.capture_root.mkdir()
        self.database = self.root / "evidence.duckdb"
        self.config = self.root / "provider-config.json"
        self.document = {
            "schema_version": 1,
            "manifest_path": str(self.manifest),
            "manifest_sha256": self.digest(self.manifest),
            "database_path": str(self.database),
            "capture_root": str(self.capture_root),
            "registry_path": str(self.registry),
            "registry_file_sha256": self.digest(self.registry),
            "registry_sha256": self.registry_value["registry_sha256"],
            "ledger_path": str(self.ledger),
            "ledger_head": self.ledger_head,
            "ledger_sha256": self.digest(self.ledger),
            "reviewer_keys_b64": {
                "synthetic-reviewer": base64.b64encode(b"x" * 32).decode("ascii"),
            },
            "attestations_path": str(self.attestations),
            "attestations_sha256": self.digest(self.attestations),
            "session_calendar_path": str(self.calendar),
            "session_calendar_sha256": self.digest(self.calendar),
        }
        self.write_config()

    def write(self, name, value):
        path = self.root / name
        path.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")))
        path.chmod(0o600)
        return path

    @staticmethod
    def digest(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def write_config(self, value=None, raw=None, mode=0o600):
        if raw is None:
            raw = json.dumps(self.document if value is None else value,
                             sort_keys=True, separators=(",", ":"))
        self.config.write_text(raw)
        self.config.chmod(mode)

    def enable_rotation(self):
        from app.promotion_ledger_checkpoint import (
            build_rollback_compatible_checkpoint, build_signed_rotation_manifest,
        )
        from app.source_trust_registry import verify_promotion_ledger_text

        rotation_root = self.root / "rotation"
        rotation_root.mkdir(mode=0o700, exist_ok=True)
        rotation_root.chmod(0o700)
        archive = self.ledger.read_bytes()
        source_audit = verify_promotion_ledger_text(archive.decode("utf-8"))
        checkpoint = build_rollback_compatible_checkpoint(
            archive, expected_source_head=source_audit["last_event_sha256"],
        )
        checkpoint_audit = verify_promotion_ledger_text(checkpoint.decode("utf-8"))
        archive_path = rotation_root / "archive-1.jsonl"
        checkpoint_path = rotation_root / "checkpoint-1.jsonl"
        manifest_path = rotation_root / "manifest-1.json"
        for path, data in (
            (archive_path, archive), (checkpoint_path, checkpoint),
        ):
            path.write_bytes(data)
            path.chmod(0o600)
        key = b"provider-rotation-test-key-material-32-bytes"
        manifest = build_signed_rotation_manifest(
            generation=1, archive_name=archive_path.name, archive_bytes=archive,
            source_head=source_audit["last_event_sha256"],
            checkpoint_name=checkpoint_path.name, checkpoint_bytes=checkpoint,
            checkpoint_head=checkpoint_audit["last_event_sha256"],
            previous_manifest_sha256=None, signer_id="synthetic-rotation",
            signing_key=key,
        )
        manifest_path.write_bytes(manifest)
        manifest_path.chmod(0o600)
        self.document.update({
            "ledger_path": str(checkpoint_path),
            "ledger_head": checkpoint_audit["last_event_sha256"],
            "ledger_sha256": hashlib.sha256(checkpoint).hexdigest(),
            "rotation_root": str(rotation_root),
            "rotation_manifest_path": str(manifest_path),
            "rotation_manifest_sha256": hashlib.sha256(manifest).hexdigest(),
            "rotation_generation": 1,
            "rotation_previous_manifest_sha256": None,
            "rotation_signer_keys_b64": {
                "synthetic-rotation": base64.b64encode(key).decode("ascii"),
            },
        })
        self.write_config()
        return rotation_root, archive_path, checkpoint_path, manifest_path

    def test_valid_rotation_pins_install_provider(self):
        self.enable_rotation()
        provider = load_reviewed_risk_provider(self.config)
        self.assertEqual(type(provider).__name__, "ReviewedRiskProvider")
        self.assertEqual(provider._config["ledger_path"], Path(self.document["ledger_path"]))
        self.assertEqual(provider._config["ledger_head"], self.document["ledger_head"])

    def test_provider_startup_does_not_require_retired_initial_ledger_alias(self):
        self.enable_rotation()
        config = json.loads(self.config.read_text())
        retired = self.root / "retired-ledger-directory" / "legacy.jsonl"
        config["rotation_initial_ledger_path"] = str(retired)
        config["rotation_initial_ledger_sha256"] = "a" * 64
        self.write_config(config)
        self.assertFalse(retired.parent.exists())
        provider = load_reviewed_risk_provider(self.config)
        self.assertEqual(type(provider).__name__, "ReviewedRiskProvider")

    def test_rotation_rejects_tampered_archive_and_checkpoint(self):
        _root, archive_path, checkpoint_path, _manifest_path = self.enable_rotation()
        archive_path.write_bytes(archive_path.read_bytes() + b"tamper")
        with self.assertRaisesRegex(ValueError, "provider_rotation_artifacts_invalid"):
            load_reviewed_risk_provider(self.config)
        self.enable_rotation()
        checkpoint_path = Path(self.document["ledger_path"])
        checkpoint_path.write_bytes(checkpoint_path.read_bytes() + b"tamper")
        with self.assertRaisesRegex(ValueError, "provider_rotation_artifacts_invalid"):
            load_reviewed_risk_provider(self.config)

    def test_rotation_rejects_symlinked_artifact_and_partial_schema(self):
        rotation_root, archive_path, _checkpoint_path, _manifest_path = self.enable_rotation()
        target = self.root / "archive-target.jsonl"
        target.write_bytes(archive_path.read_bytes())
        target.chmod(0o600)
        archive_path.unlink()
        archive_path.symlink_to(target)
        with self.assertRaisesRegex(ValueError, "provider_rotation_artifact_not_canonical"):
            load_reviewed_risk_provider(self.config)
        partial = dict(self.document)
        partial.pop("rotation_signer_keys_b64")
        self.write_config(value=partial)
        with self.assertRaisesRegex(ValueError, "provider_config_schema_invalid"):
            load_reviewed_risk_provider(self.config)

    def test_missing_environment_configuration_disables_provider(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(load_reviewed_risk_provider())

    def test_environment_path_loads_only_the_pinned_provider(self):
        with patch.dict(os.environ, {"NEPSE_REVIEWED_RISK_CONFIG": str(self.config)}):
            provider = load_reviewed_risk_provider()
        self.assertEqual(type(provider).__name__, "ReviewedRiskProvider")

    def test_nonfinite_configuration_numbers_are_rejected(self):
        self.write_config(raw='{"schema_version":1,"unused":1e999}', mode=0o600)
        with self.assertRaisesRegex(ValueError, "nonfinite_json_number"):
            load_reviewed_risk_provider(self.config)

    def test_valid_pinned_configuration_installs_provider(self):
        provider = load_reviewed_risk_provider(self.config)
        self.assertEqual(type(provider).__name__, "ReviewedRiskProvider")
        self.assertEqual(provider._config["manifest_sha256"], self.document["manifest_sha256"])
        self.assertEqual(provider._config["ledger_head"], self.ledger_head)
        self.assertEqual(set(provider._config["attestations"]), {"a" * 64})
        self.assertEqual(provider._config["reviewer_keys"]["synthetic-reviewer"], b"x" * 32)
        self.assertIn("2026-01-05", [d.isoformat() for d in provider._config["session_calendar"]])

    def test_utf16_pinned_manifest_loads_with_the_same_encoding_detection_as_lookup(self):
        manifest = {
            "schema_version": 1, "as_of": "2026-01-05",
            "published_at": "2026-01-05T10:00:00Z",
            "label": "Łódź", "records": [],
        }
        self.manifest.write_bytes(
            json.dumps(manifest, ensure_ascii=False).encode("utf-16")
        )
        self.manifest.chmod(0o600)
        self.document["manifest_sha256"] = self.digest(self.manifest)
        self.write_config()

        provider = load_reviewed_risk_provider(self.config)
        self.assertEqual(type(provider).__name__, "ReviewedRiskProvider")
        self.assertEqual(provider._config["manifest_sha256"],
                         self.document["manifest_sha256"])

    def test_config_must_be_private_and_non_symlink(self):
        self.write_config(mode=0o644)
        with self.assertRaisesRegex(ValueError, "permissions_invalid"):
            load_reviewed_risk_provider(self.config)
        self.config.unlink()
        link = self.root / "provider-link.json"
        link.symlink_to(self.root / "provider-real.json")
        (self.root / "provider-real.json").write_text("{}")
        (self.root / "provider-real.json").chmod(0o600)
        with self.assertRaises(OSError):
            load_reviewed_risk_provider(link)

    def test_fifo_config_is_rejected_without_blocking(self):
        fifo = self.root / "provider-config.fifo"
        os.mkfifo(fifo)
        code = (
            "import sys\n"
            "from app.reviewed_risk_provider import load_reviewed_risk_provider\n"
            "try:\n"
            "    load_reviewed_risk_provider(sys.argv[1])\n"
            "except ValueError as exc:\n"
            "    print(str(exc))\n"
            "    raise SystemExit(0 if str(exc) == "
            "'configuration_file_type_or_size_invalid' else 2)\n"
            "raise SystemExit(3)\n"
        )
        try:
            result = subprocess.run(
                [sys.executable, "-c", code, str(fifo)],
                cwd=Path(__file__).resolve().parents[1],
                capture_output=True, text=True, timeout=3,
            )
        except subprocess.TimeoutExpired:
            self.fail("FIFO loader blocked; child process exceeded 3-second deadline")
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
        self.assertIn("configuration_file_type_or_size_invalid", result.stdout)

    def test_duplicate_config_keys_are_rejected(self):
        self.write_config(raw='{"schema_version":1,"schema_version":1}', mode=0o600)
        with self.assertRaisesRegex(ValueError, "duplicate_json_key"):
            load_reviewed_risk_provider(self.config)

    def test_manifest_registry_and_attestation_pins_are_enforced(self):
        for key in ("manifest_sha256", "registry_file_sha256", "attestations_sha256"):
            with self.subTest(key=key):
                altered = dict(self.document)
                altered[key] = "0" * 64
                self.write_config(value=altered)
                with self.assertRaisesRegex(ValueError, "digest_mismatch"):
                    load_reviewed_risk_provider(self.config)

    def test_canonical_registry_digest_is_separate_from_file_pin(self):
        altered = dict(self.document, registry_sha256="0" * 64)
        self.write_config(value=altered)
        with self.assertRaisesRegex(ValueError, "provider_registry_invalid"):
            load_reviewed_risk_provider(self.config)

    def test_session_calendar_pin_is_enforced(self):
        altered = dict(self.document, session_calendar_sha256="0" * 64)
        self.write_config(value=altered)
        with self.assertRaisesRegex(ValueError, "session_calendar_digest_mismatch"):
            load_reviewed_risk_provider(self.config)

    def test_ledger_digest_and_head_are_enforced(self):
        altered = dict(self.document, ledger_head="0" * 64)
        self.write_config(value=altered)
        with self.assertRaisesRegex(ValueError, "promotion_snapshot_invalid"):
            load_reviewed_risk_provider(self.config)
        altered = dict(self.document, ledger_sha256="0" * 64)
        self.write_config(value=altered)
        with self.assertRaisesRegex(ValueError, "provider_ledger_pin_invalid"):
            load_reviewed_risk_provider(self.config)

    def test_invalid_reviewer_key_and_attestation_shapes_are_rejected(self):
        altered = dict(self.document)
        altered["reviewer_keys_b64"] = {"synthetic-reviewer": base64.b64encode(b"short").decode()}
        self.write_config(value=altered)
        with self.assertRaisesRegex(ValueError, "too_short"):
            load_reviewed_risk_provider(self.config)
        altered = dict(self.document)
        altered["attestations_path"] = str(self.write("bad-attestations.json", {"bad-id": {}}))
        altered["attestations_sha256"] = self.digest(Path(altered["attestations_path"]))
        self.write_config(value=altered)
        with self.assertRaisesRegex(ValueError, "attestations_invalid"):
            load_reviewed_risk_provider(self.config)

    def test_nonabsolute_runtime_paths_are_rejected(self):
        altered = dict(self.document, manifest_path="relative/manifest.json")
        self.write_config(value=altered)
        with self.assertRaisesRegex(ValueError, "must_be_absolute"):
            load_reviewed_risk_provider(self.config)

    def test_symlinked_pinned_artifact_is_rejected(self):
        link = self.root / "manifest-link.json"
        link.symlink_to(self.manifest)
        altered = dict(self.document, manifest_path=str(link))
        self.write_config(value=altered)
        with self.assertRaisesRegex(ValueError, "symlink_denied"):
            load_reviewed_risk_provider(self.config)


    def test_rotation_publisher_requires_writer_quiescence_attestation(self):
        from app.promotion_ledger_rotation import rotate_promotion_ledger

        rotation_root = self.root / "rotation-not-quiesced"
        rotation_root.mkdir(mode=0o700)
        rotation_root.chmod(0o700)
        with self.assertRaisesRegex(
            ValueError, "rotation_requires_all_ledger_writers_quiesced",
        ):
            rotate_promotion_ledger(
                self.config, rotation_root=rotation_root,
                signer_id="publisher-test",
                signing_key=b"publisher-test-signing-key-material-at-least-32-bytes",
            )

    def test_rotation_publisher_atomically_pins_and_supports_two_generations(self):
        from app.promotion_ledger_rotation import rotate_promotion_ledger
        from app.source_trust_registry import active_promoted_record_ids

        # Add a real active record and update the operator's current ledger pins.
        append_promotion_event(self.ledger, {
            "decision_id": "synthetic-rotation-promote-a",
            "action": "promote", "record_id": "record-a", "accepted": True,
        })
        append_promotion_event(self.ledger, {
            "decision_id": "synthetic-rotation-promote-b",
            "action": "promote", "record_id": "record-b", "accepted": True,
        })
        append_promotion_event(self.ledger, {
            "decision_id": "synthetic-rotation-reject-b",
            "action": "reject", "record_id": "record-b", "accepted": False,
        })
        append_promotion_event(self.ledger, {
            "decision_id": "synthetic-rotation-promote-c",
            "action": "promote", "record_id": "record-c", "accepted": True,
        })
        append_promotion_event(self.ledger, {
            "decision_id": "synthetic-rotation-revoke-c",
            "action": "revoke", "record_id": "record-c", "accepted": False,
        })
        append_promotion_event(self.ledger, {
            "decision_id": "synthetic-rotation-promote-d-1",
            "action": "promote", "record_id": "record-d", "accepted": True,
        })
        append_promotion_event(self.ledger, {
            "decision_id": "synthetic-rotation-revoke-d",
            "action": "revoke", "record_id": "record-d", "accepted": False,
        })
        append_promotion_event(self.ledger, {
            "decision_id": "synthetic-rotation-promote-d-2",
            "action": "promote", "record_id": "record-d", "accepted": True,
        })
        audit = __import__(
            "app.source_trust_registry", fromlist=["verify_promotion_ledger_text"]
        ).verify_promotion_ledger_text(self.ledger.read_text())
        self.document["ledger_head"] = audit["last_event_sha256"]
        self.document["ledger_sha256"] = self.digest(self.ledger)
        self.write_config()
        before = active_promoted_record_ids(self.ledger)
        self.assertEqual(before, {"record-a", "record-d"})

        def legacy_reader_active(path):
            from app.source_trust_registry import verify_promotion_ledger_text
            audit = verify_promotion_ledger_text(Path(path).read_text())
            if not audit["valid"]:
                raise ValueError("legacy reader rejected checkpoint")
            active = set()
            for event in audit["events"]:
                record_id = event.get("record_id")
                if event.get("action") == "promote" and event.get("accepted") is True:
                    active.add(record_id)
                elif event.get("action") == "revoke":
                    active.discard(record_id)
            return active

        rotation_root = self.root / "rotation-published"
        rotation_root.mkdir(mode=0o700)
        rotation_root.chmod(0o700)
        key = b"publisher-test-signing-key-material-at-least-32-bytes"
        first = rotate_promotion_ledger(
            self.config, rotation_root=rotation_root, writers_quiesced=True,
            signer_id="publisher-test", signing_key=key,
        )
        self.assertEqual(first["generation"], 1)
        # A checkpoint is immutable after handoff until a continuation
        # protocol can advance the signed generation and provider pins.
        with self.assertRaisesRegex(
            ValueError, "promotion_ledger_checkpoint_requires_continuation_protocol",
        ):
            append_promotion_event(Path(first["checkpoint_path"]), {
                "decision_id": "must-not-append-after-rotation",
                "action": "promote", "record_id": "record-e", "accepted": True,
            })
        self.assertEqual(
            active_promoted_record_ids(Path(first["checkpoint_path"])), before,
        )
        self.assertEqual(legacy_reader_active(first["checkpoint_path"]), before)
        self.assertEqual(
            load_reviewed_risk_provider(self.config)._config["ledger_head"],
            first["ledger_head"],
        )

        # The second generation archives the first checkpoint, not the
        # original full ledger, while retaining the same active-record state.
        second = rotate_promotion_ledger(
            self.config, rotation_root=rotation_root, writers_quiesced=True,
            signer_id="publisher-test", signing_key=key,
        )
        self.assertEqual(second["generation"], 2)
        self.assertEqual(
            active_promoted_record_ids(Path(second["checkpoint_path"])), before,
        )
        self.assertEqual(legacy_reader_active(second["checkpoint_path"]), before)
        self.assertTrue(Path(first["archive_path"]).is_file())
        self.assertTrue(Path(first["checkpoint_path"]).is_file())
        self.assertTrue(Path(second["archive_path"]).is_file())
        self.assertEqual(
            load_reviewed_risk_provider(self.config)._config["ledger_head"],
            second["ledger_head"],
        )
        self.assertEqual(
            (Path(second["archive_path"]).stat().st_mode & 0o777), 0o400,
        )

    def test_rotation_continuation_appends_revoke_and_retries_idempotently(self):
        from app.promotion_ledger_rotation import rotate_promotion_ledger
        from app.source_trust_registry import active_promoted_record_ids

        append_promotion_event(self.ledger, {
            "decision_id": "continuation-initial-promote",
            "action": "promote", "record_id": "record-continuation",
            "accepted": True,
        })
        audit = __import__(
            "app.source_trust_registry", fromlist=["verify_promotion_ledger_text"]
        ).verify_promotion_ledger_text(self.ledger.read_text())
        self.document["ledger_head"] = audit["last_event_sha256"]
        self.document["ledger_sha256"] = self.digest(self.ledger)
        self.write_config()

        rotation_root = self.root / "rotation-continuation"
        rotation_root.mkdir(mode=0o700)
        rotation_root.chmod(0o700)
        key = b"continuation-test-signing-key-material-at-least-32-bytes"
        first = rotate_promotion_ledger(
            self.config, rotation_root=rotation_root, writers_quiesced=True,
            signer_id="continuation-test", signing_key=key,
        )
        self.assertEqual(
            active_promoted_record_ids(Path(first["checkpoint_path"])),
            {"record-continuation"},
        )

        with self.assertRaisesRegex(ValueError, "rotation_signer_id_key_change_requires_new_id"):
            append_promotion_event(
                Path(first["checkpoint_path"]),
                {"decision_id": "refused-key-replacement", "action": "revoke",
                 "record_id": "record-continuation", "accepted": False},
                rotation_config_path=self.config,
                rotation_root=rotation_root,
                rotation_signer_id="continuation-test",
                rotation_signing_key=b"different-continuation-signing-key-material-32-bytes",
            )

        # A provider-valid manifest basename ending in .rotation.lock must
        # remain discoverable; the actual config-sidecar lock is outside root.
        first_manifest = Path(first["manifest_path"])
        legacy_manifest = rotation_root / "manifest.saved.rotation.lock"
        first_manifest.rename(legacy_manifest)
        config = json.loads(self.config.read_text())
        config["rotation_manifest_path"] = str(legacy_manifest)
        self.config.write_text(json.dumps(config, sort_keys=True, separators=(",", ":")) + "\n")
        self.config.chmod(0o600)

        event = {
            "decision_id": "continuation-reject",
            "action": "reject", "record_id": "record-continuation",
            "accepted": False,
        }
        second = append_promotion_event(
            Path(first["checkpoint_path"]), event,
            rotation_config_path=self.config,
            rotation_root=rotation_root,
            rotation_signer_id="continuation-test",
            rotation_signing_key=key,
        )
        self.assertFalse(second["idempotent"])
        self.assertEqual(second["generation"], 2)
        self.assertEqual(active_promoted_record_ids(Path(second["checkpoint_path"])), set())
        wrong_root = self.root / "wrong-rotation-root"
        wrong_root.mkdir(mode=0o700)
        wrong_root.chmod(0o700)
        with self.assertRaisesRegex(ValueError, "promotion_ledger_rotation_path_mismatch"):
            append_promotion_event(
                Path(first["checkpoint_path"]),
                {"decision_id": "stale-path-wrong-root", "action": "revoke",
                 "record_id": "record-continuation", "accepted": False},
                rotation_config_path=self.config,
                rotation_root=wrong_root,
                rotation_signer_id="continuation-test",
                rotation_signing_key=key,
            )
        provider = load_reviewed_risk_provider(self.config)
        self.assertEqual(provider._config["ledger_head"], second["ledger_head"])
        self.assertEqual(json.loads(self.config.read_text())["rotation_generation"], 2)

        # A writer holding the prior immutable checkpoint path can safely
        # continue: the config pin is authoritative and the publisher re-reads
        # the current generation while holding the stable sidecar lock.
        third = append_promotion_event(
            Path(first["checkpoint_path"]),
            {
                "decision_id": "continuation-repromote",
                "action": "promote", "record_id": "record-continuation",
                "accepted": True,
            },
            rotation_config_path=self.config,
            rotation_root=rotation_root,
            rotation_signer_id="continuation-test",
            rotation_signing_key=key,
        )
        self.assertEqual(third["generation"], 3)
        self.assertEqual(
            active_promoted_record_ids(Path(third["checkpoint_path"])),
            {"record-continuation"},
        )

        from unittest.mock import patch
        with patch("app.promotion_ledger_rotation.os.fsync", side_effect=OSError("directory fsync failed")):
            with self.assertRaisesRegex(OSError, "directory fsync failed"):
                append_promotion_event(
                    Path(first["checkpoint_path"]), event,
                    rotation_config_path=self.config,
                    rotation_root=rotation_root,
                    rotation_signer_id="continuation-test",
                    rotation_signing_key=key,
                )
        retry = append_promotion_event(
            Path(first["checkpoint_path"]), event,
            rotation_config_path=self.config,
            rotation_root=rotation_root,
            rotation_signer_id="continuation-test",
            rotation_signing_key=key,
        )
        self.assertTrue(retry["idempotent"])
        self.assertEqual(retry["generation"], 3)
        self.assertEqual(
            load_reviewed_risk_provider(self.config)._config["ledger_head"],
            third["ledger_head"],
        )

    def test_invalid_candidate_provider_config_never_replaces_active_pin(self):
        import app.promotion_ledger_rotation as rotation
        real_loader = rotation.load_reviewed_risk_provider
        rotation_root = self.root / "rotation-candidate-validation"
        rotation_root.mkdir(mode=0o700)
        rotation_root.chmod(0o700)
        before_config = self.config.read_bytes()
        with patch.object(rotation, "load_reviewed_risk_provider", side_effect=[
            real_loader(self.config), ValueError("candidate rejected"),
        ]):
            with self.assertRaisesRegex(ValueError, "candidate rejected"):
                rotation.rotate_promotion_ledger(
                    self.config, rotation_root=rotation_root, writers_quiesced=True,
                    signer_id="candidate-validation",
                    signing_key=b"candidate-validation-signing-key-material-32-bytes",
                )
        self.assertEqual(self.config.read_bytes(), before_config)
        self.assertFalse(list(self.root.glob(".*.candidate-*.tmp")))
    def test_rotation_signer_id_length_is_rejected_before_publication(self):
        from app.promotion_ledger_rotation import rotate_promotion_ledger
        rotation_root = self.root / "rotation-oversized-signer"
        rotation_root.mkdir(mode=0o700)
        rotation_root.chmod(0o700)
        with self.assertRaisesRegex(ValueError, "rotation_signer_id_invalid"):
            rotate_promotion_ledger(
                self.config, rotation_root=rotation_root, writers_quiesced=True,
                signer_id="x" * (256 * 1024),
                signing_key=b"oversized-signer-test-key-material-at-least-32-bytes",
            )
        self.assertFalse(any(rotation_root.iterdir()))

    def test_generation_budget_is_checked_before_publishing_next_generation(self):
        from unittest.mock import patch
        from app.promotion_ledger_rotation import rotate_promotion_ledger
        rotation_root = self.root / "rotation-generation-budget"
        rotation_root.mkdir(mode=0o700)
        rotation_root.chmod(0o700)
        key = b"generation-budget-test-key-material-at-least-32-bytes"
        first = rotate_promotion_ledger(
            self.config, rotation_root=rotation_root, writers_quiesced=True,
            signer_id="generation-budget", signing_key=key,
        )
        original_config = self.config.read_bytes()
        with patch("app.promotion_ledger_rotation.MAX_ROTATION_HISTORY_GENERATIONS", 1):
            with self.assertRaisesRegex(ValueError, "rotation_history_generation_budget_exhausted"):
                append_promotion_event(
                    Path(first["checkpoint_path"]),
                    {"decision_id": "beyond-generation-budget", "action": "revoke",
                     "record_id": None, "accepted": False},
                    rotation_config_path=self.config, rotation_root=rotation_root,
                    rotation_signer_id="generation-budget", rotation_signing_key=key,
                )
        self.assertEqual(self.config.read_bytes(), original_config)
        self.assertEqual(json.loads(self.config.read_text())["rotation_generation"], 1)
    def test_rotation_rejects_symlink_config_lock_sidecar(self):
        from app.promotion_ledger_rotation import rotate_promotion_ledger

        rotation_root = self.root / "rotation-symlink-lock"
        rotation_root.mkdir(mode=0o700)
        rotation_root.chmod(0o700)
        lock_path = self.config.with_name(self.config.name + ".rotation.lock")
        lock_path.symlink_to(self.ledger)
        with self.assertRaises(OSError):
            rotate_promotion_ledger(
                self.config, rotation_root=rotation_root, writers_quiesced=True,
                signer_id="symlink-lock",
                signing_key=b"symlink-lock-signing-key-material-at-least-32-bytes",
            )

    def test_rotation_lock_is_stable_across_ledger_path_generations(self):
        from app.promotion_ledger_rotation import rotate_promotion_ledger

        rotation_root = self.root / "rotation-stable-config-lock"
        rotation_root.mkdir(mode=0o700)
        rotation_root.chmod(0o700)
        key = b"stable-config-lock-signing-key-material-at-least-32-bytes"
        first = rotate_promotion_ledger(
            self.config, rotation_root=rotation_root, writers_quiesced=True,
            signer_id="stable-config-lock", signing_key=key,
        )
        lock_path = self.config.with_name(self.config.name + ".rotation.lock")
        self.assertTrue(lock_path.is_file())
        first_ledger_lock = rotation_root / (Path(first["checkpoint_path"]).name + ".rotation.lock")
        self.assertFalse(first_ledger_lock.exists())

        second = append_promotion_event(
            Path(first["checkpoint_path"]), {
                "decision_id": "stable-config-lock-second-generation",
                "action": "revoke", "record_id": None, "accepted": False,
            },
            rotation_config_path=self.config, rotation_root=rotation_root,
            rotation_signer_id="stable-config-lock", rotation_signing_key=key,
        )
        self.assertEqual(second["generation"], 2)
        self.assertTrue(lock_path.is_file())
        second_ledger_lock = rotation_root / (Path(second["checkpoint_path"]).name + ".rotation.lock")
        self.assertFalse(second_ledger_lock.exists())

    def test_history_byte_budget_is_checked_before_next_generation_publication(self):
        from unittest.mock import patch
        from app.promotion_ledger_rotation import rotate_promotion_ledger
        rotation_root = self.root / "rotation-byte-budget"
        rotation_root.mkdir(mode=0o700)
        rotation_root.chmod(0o700)
        key = b"byte-budget-test-signing-key-material-at-least-32-bytes"
        first = rotate_promotion_ledger(
            self.config, rotation_root=rotation_root, writers_quiesced=True,
            signer_id="byte-budget", signing_key=key,
        )
        existing_bytes = sum(
            item.stat().st_size for item in rotation_root.iterdir()
            if item.name.startswith(("archive-", "checkpoint-", "manifest-"))
        )
        before_names = {item.name for item in rotation_root.iterdir()}
        before_config = self.config.read_bytes()
        with patch("app.promotion_ledger_rotation.MAX_ROTATION_HISTORY_BYTES", existing_bytes + 1):
            with self.assertRaisesRegex(ValueError, "rotation_history_byte_budget_exhausted"):
                append_promotion_event(
                    Path(first["checkpoint_path"]),
                    {"decision_id": "beyond-byte-budget", "action": "revoke",
                     "record_id": None, "accepted": False},
                    rotation_config_path=self.config, rotation_root=rotation_root,
                    rotation_signer_id="byte-budget", rotation_signing_key=key,
                )
        # A refused append may still leave the zero-byte flock sidecar created
        # before the budget check; it is coordination metadata, not a
        # generation payload, and is excluded from byte accounting above.
        lock_path = self.config.with_name(self.config.name + ".rotation.lock")
        self.assertTrue(lock_path.is_file())
        self.assertEqual(lock_path.stat().st_size, 0)
        current_names = {item.name for item in rotation_root.iterdir()}
        self.assertEqual(current_names, before_names)
        self.assertEqual(self.config.read_bytes(), before_config)
    def test_initial_legacy_path_retry_after_committed_continuation_is_idempotent(self):
        rotation_root = self.root / "rotation-initial-path-retry"
        rotation_root.mkdir(mode=0o700)
        rotation_root.chmod(0o700)
        key = b"initial-path-retry-signing-key-material-at-least-32-bytes"
        event = {
            "decision_id": "initial-path-retry-decision",
            "action": "revoke", "record_id": None, "accepted": False,
        }
        first = append_promotion_event(
            self.ledger, event, rotation_config_path=self.config,
            rotation_root=rotation_root, rotation_signer_id="initial-path-retry",
            rotation_signing_key=key,
        )
        self.assertFalse(first["idempotent"])
        self.assertEqual(first["generation"], 1)
        retry = append_promotion_event(
            self.ledger, event, rotation_config_path=self.config,
            rotation_root=rotation_root, rotation_signer_id="initial-path-retry",
            rotation_signing_key=key,
        )
        self.assertTrue(retry["idempotent"])
        self.assertEqual(retry["generation"], 1)
        self.assertEqual(retry["event"]["decision_id"], event["decision_id"])
    def test_continuation_crash_before_pin_keeps_previous_generation_authoritative(self):
        import app.promotion_ledger_rotation as rotation
        from app.promotion_ledger_rotation import (
            append_rotated_promotion_event, rotate_promotion_ledger,
        )
        from app.source_trust_registry import active_promoted_record_ids

        append_promotion_event(self.ledger, {
            "decision_id": "crash-continuation-promote",
            "action": "promote", "record_id": "record-crash",
            "accepted": True,
        })
        audit = __import__(
            "app.source_trust_registry", fromlist=["verify_promotion_ledger_text"]
        ).verify_promotion_ledger_text(self.ledger.read_text())
        self.document["ledger_head"] = audit["last_event_sha256"]
        self.document["ledger_sha256"] = self.digest(self.ledger)
        self.write_config()

        rotation_root = self.root / "rotation-continuation-crash"
        rotation_root.mkdir(mode=0o700)
        rotation_root.chmod(0o700)
        key = b"continuation-crash-key-material-at-least-32-bytes"
        first = rotate_promotion_ledger(
            self.config, rotation_root=rotation_root, writers_quiesced=True,
            signer_id="continuation-crash", signing_key=key,
        )
        before_config = self.config.read_bytes()

        def crash(boundary):
            if boundary == "manifest_fsync":
                raise RuntimeError("simulated continuation crash before pin")

        with self.assertRaisesRegex(RuntimeError, "continuation crash"):
            append_rotated_promotion_event(
                self.config,
                {
                    "decision_id": "crash-continuation-revoke",
                    "action": "revoke", "record_id": "record-crash",
                    "accepted": False,
                },
                rotation_root=rotation_root,
                signer_id="continuation-crash",
                signing_key=key,
                failure_hook=crash,
            )
        self.assertEqual(self.config.read_bytes(), before_config)
        provider = load_reviewed_risk_provider(self.config)
        self.assertEqual(json.loads(self.config.read_text())["rotation_generation"], 1)
        self.assertEqual(
            active_promoted_record_ids(Path(first["checkpoint_path"])),
            {"record-crash"},
        )

        # The retry must reuse the complete unpinned generation at the exact
        # retained-history budget boundary instead of charging a second copy.
        from unittest.mock import patch
        event = {
            "decision_id": "crash-continuation-revoke",
            "action": "revoke", "record_id": "record-crash",
            "accepted": False,
        }
        retained_bytes = sum(
            item.stat().st_size for item in rotation_root.iterdir()
            if item.name.startswith(("archive-", "checkpoint-", "manifest-"))
        )
        with patch.object(rotation, "MAX_ROTATION_HISTORY_BYTES", retained_bytes):
            retried = append_rotated_promotion_event(
                self.config, event, rotation_root=rotation_root,
                signer_id="continuation-crash", signing_key=key,
            )
        self.assertFalse(retried["idempotent"])
        self.assertEqual(retried["generation"], 2)
        self.assertEqual(
            active_promoted_record_ids(Path(retried["checkpoint_path"])),
            set(),
        )

    def test_rotation_continuation_compacts_before_capacity_blocked_revocation(self):
        import app.promotion_ledger_rotation as rotation
        from app.source_trust_registry import active_promoted_record_ids

        for index in range(60):
            append_promotion_event(self.ledger, {
                "decision_id": f"capacity-fill-{index}",
                "action": "promote", "record_id": "record-at-capacity",
                "accepted": True,
            })
        audit = __import__(
            "app.source_trust_registry", fromlist=["verify_promotion_ledger_text"]
        ).verify_promotion_ledger_text(self.ledger.read_text())
        self.document["ledger_head"] = audit["last_event_sha256"]
        self.document["ledger_sha256"] = self.digest(self.ledger)
        self.write_config()

        rotation_root = self.root / "rotation-capacity"
        rotation_root.mkdir(mode=0o700)
        rotation_root.chmod(0o700)
        key = b"capacity-test-signing-key-material-at-least-32-bytes"
        source_size = self.ledger.stat().st_size
        with patch.object(rotation, "MAX_PROMOTION_LEDGER_BYTES", source_size + 1):
            result = append_promotion_event(
                self.ledger,
                {
                    "decision_id": "capacity-critical-revocation",
                    "action": "revoke", "record_id": "record-at-capacity",
                    "accepted": False,
                },
                rotation_config_path=self.config,
                rotation_root=rotation_root,
                rotation_signer_id="capacity-test",
                rotation_signing_key=key,
            )

        self.assertFalse(result["idempotent"])
        self.assertEqual(result["intermediate_generation"], 1)
        self.assertEqual(result["generation"], 2)
        self.assertEqual(active_promoted_record_ids(Path(result["checkpoint_path"])), set())
        self.assertTrue(list(rotation_root.glob("archive-g1-*.jsonl")))
        self.assertTrue(list(rotation_root.glob("archive-g2-*.jsonl")))
        provider = load_reviewed_risk_provider(self.config)
        self.assertEqual(json.loads(self.config.read_text())["rotation_generation"], 2)
        self.assertEqual(provider._config["ledger_head"], result["ledger_head"])

    def test_orphan_small_files_are_included_in_discovery_scan_preflight(self):
        import app.promotion_ledger_rotation as rotation

        rotation_root = self.root / "rotation-orphan-scan-budget"
        rotation_root.mkdir(mode=0o700)
        rotation_root.chmod(0o700)
        # These files are not rotation artifacts, but continuation discovery
        # inspects every small direct-child regular file. Three orphan files
        # plus the three proposed generation artifacts exceed a one-generation
        # scan allowance (3 * MAX_ROTATION_HISTORY_GENERATIONS).
        for index in range(3):
            orphan = rotation_root / f"orphan-{index}.txt"
            orphan.write_text("orphan\n")
            orphan.chmod(0o600)
        before_config = self.config.read_bytes()
        with patch.object(rotation, "MAX_ROTATION_HISTORY_GENERATIONS", 1):
            with self.assertRaisesRegex(
                ValueError, "rotation_history_scan_limit_exceeded",
            ):
                append_promotion_event(
                    self.ledger,
                    {
                        "decision_id": "orphan-scan-budget-decision",
                        "action": "promote", "record_id": "orphan-scan-budget",
                        "accepted": True,
                    },
                    rotation_config_path=self.config,
                    rotation_root=rotation_root,
                    rotation_signer_id="orphan-scan-budget",
                    rotation_signing_key=b"orphan-scan-budget-signing-key-material-at-least-32-bytes",
                )
        self.assertEqual(self.config.read_bytes(), before_config)
        self.assertEqual(
            sorted(path.name for path in rotation_root.iterdir()),
            ["orphan-0.txt", "orphan-1.txt", "orphan-2.txt"],
        )

    def test_compact_pair_byte_budget_is_preflighted_before_either_generation_is_written(self):
        import app.promotion_ledger_rotation as rotation
        from app.promotion_ledger_checkpoint import build_rollback_compatible_checkpoint, build_signed_rotation_manifest
        from app.source_trust_registry import verify_promotion_ledger_text

        for index in range(60):
            append_promotion_event(self.ledger, {
                "decision_id": f"paired-budget-fill-{index}",
                "action": "promote", "record_id": "record-paired-budget",
                "accepted": True,
            })
        source = self.ledger.read_bytes()
        source_audit = verify_promotion_ledger_text(source.decode("utf-8"))
        self.document["ledger_head"] = source_audit["last_event_sha256"]
        self.document["ledger_sha256"] = hashlib.sha256(source).hexdigest()
        self.write_config()
        key = b"paired-budget-signing-key-material-at-least-32-bytes"
        signer_id = "paired-budget"
        event = {
            "decision_id": "paired-budget-revocation", "action": "revoke",
            "record_id": "record-paired-budget", "accepted": False,
        }
        intermediate_checkpoint = build_rollback_compatible_checkpoint(
            source, expected_source_head=source_audit["last_event_sha256"],
        )
        intermediate_audit = verify_promotion_ledger_text(intermediate_checkpoint.decode("utf-8"))
        intermediate_manifest = build_signed_rotation_manifest(
            generation=1, archive_name="archive-g1-0000000000000000.jsonl",
            archive_bytes=source, source_head=source_audit["last_event_sha256"],
            checkpoint_name="checkpoint-g1-0000000000000000.jsonl",
            checkpoint_bytes=intermediate_checkpoint,
            checkpoint_head=intermediate_audit["last_event_sha256"],
            previous_manifest_sha256=None, signer_id=signer_id, signing_key=key,
        )
        final_archive, was_idempotent, _ = rotation._append_event_to_bytes(
            intermediate_checkpoint, event,
        )
        self.assertFalse(was_idempotent)
        final_audit = verify_promotion_ledger_text(final_archive.decode("utf-8"))
        final_checkpoint = build_rollback_compatible_checkpoint(
            final_archive, expected_source_head=final_audit["last_event_sha256"],
        )
        final_checkpoint_audit = verify_promotion_ledger_text(final_checkpoint.decode("utf-8"))
        final_manifest = build_signed_rotation_manifest(
            generation=2, archive_name="archive-g2-0000000000000000.jsonl",
            archive_bytes=final_archive, source_head=final_audit["last_event_sha256"],
            checkpoint_name="checkpoint-g2-0000000000000000.jsonl",
            checkpoint_bytes=final_checkpoint,
            checkpoint_head=final_checkpoint_audit["last_event_sha256"],
            previous_manifest_sha256=hashlib.sha256(intermediate_manifest).hexdigest(),
            signer_id=signer_id, signing_key=key,
        )
        intermediate_total = len(source) + len(intermediate_checkpoint) + len(intermediate_manifest)
        combined_total = intermediate_total + len(final_archive) + len(final_checkpoint) + len(final_manifest)
        self.assertGreater(combined_total, intermediate_total)
        rotation_root = self.root / "rotation-paired-budget"
        rotation_root.mkdir(mode=0o700)
        rotation_root.chmod(0o700)
        before_config = self.config.read_bytes()
        with patch.object(rotation, "MAX_PROMOTION_LEDGER_BYTES", len(source) + 1), patch.object(
            rotation, "MAX_ROTATION_HISTORY_BYTES", intermediate_total + 1,
        ):
            with self.assertRaisesRegex(ValueError, "rotation_history_byte_budget_exhausted"):
                append_promotion_event(
                    self.ledger, event, rotation_config_path=self.config,
                    rotation_root=rotation_root, rotation_signer_id=signer_id,
                    rotation_signing_key=key,
                )
        self.assertEqual(list(rotation_root.iterdir()), [])
        self.assertEqual(self.config.read_bytes(), before_config)
    def test_rotation_publisher_failure_before_pin_keeps_old_config(self):
        from app.promotion_ledger_rotation import rotate_promotion_ledger

        rotation_root = self.root / "rotation-crash"
        rotation_root.mkdir(mode=0o700)
        rotation_root.chmod(0o700)
        original_config = self.config.read_bytes()

        def crash(boundary):
            if boundary == "manifest_fsync":
                raise RuntimeError("simulated process crash")

        with self.assertRaisesRegex(RuntimeError, "simulated process crash"):
            rotate_promotion_ledger(
                self.config, rotation_root=rotation_root, writers_quiesced=True,
                signer_id="publisher-test",
                signing_key=b"publisher-test-signing-key-material-at-least-32-bytes",
                failure_hook=crash,
            )
        self.assertEqual(self.config.read_bytes(), original_config)
        self.assertEqual(
            load_reviewed_risk_provider(self.config)._config["ledger_head"],
            self.ledger_head,
        )
        self.assertTrue(list(rotation_root.glob("archive-g1-*.jsonl")))
        self.assertTrue(list(rotation_root.glob("checkpoint-g1-*.jsonl")))

    def test_rotation_publisher_failure_after_atomic_pin_keeps_new_config_valid(self):
        from app.promotion_ledger_rotation import rotate_promotion_ledger

        rotation_root = self.root / "rotation-crash-after-pin"
        rotation_root.mkdir(mode=0o700)
        rotation_root.chmod(0o700)

        def crash(boundary):
            if boundary == "config_atomic_replace":
                raise RuntimeError("simulated crash after replace")

        with self.assertRaisesRegex(RuntimeError, "simulated crash after replace"):
            rotate_promotion_ledger(
                self.config, rotation_root=rotation_root, writers_quiesced=True,
                signer_id="publisher-test",
                signing_key=b"publisher-test-signing-key-material-at-least-32-bytes",
                failure_hook=crash,
            )
        provider = load_reviewed_risk_provider(self.config)
        self.assertEqual(provider._config["ledger_path"].name.startswith("checkpoint-g1-"), True)

    def test_rotation_failure_injection_at_each_publication_boundary(self):
        from app.promotion_ledger_rotation import rotate_promotion_ledger

        original = self.config.read_bytes()
        boundaries = (
            "archive_fsync", "checkpoint_fsync", "manifest_fsync",
            "artifact_directory_fsync", "config_temp_fsync",
            "config_atomic_replace",
        )
        key = b"publisher-test-signing-key-material-at-least-32-bytes"
        for boundary in boundaries:
            with self.subTest(boundary=boundary):
                self.config.write_bytes(original)
                self.config.chmod(0o600)
                rotation_root = self.root / ("rotation-boundary-" + boundary)
                rotation_root.mkdir(mode=0o700)
                rotation_root.chmod(0o700)

                def crash(observed):
                    if observed == boundary:
                        raise RuntimeError("injected:" + boundary)

                with self.assertRaisesRegex(RuntimeError, "injected:"):
                    rotate_promotion_ledger(
                        self.config, rotation_root=rotation_root,
                        writers_quiesced=True, signer_id="publisher-test",
                        signing_key=key, failure_hook=crash,
                    )
                provider = load_reviewed_risk_provider(self.config)
                if boundary == "config_atomic_replace":
                    self.assertTrue(
                        provider._config["ledger_path"].name.startswith("checkpoint-g1-"),
                    )
                else:
                    self.assertEqual(
                        self.config.read_bytes(), original,
                    )
                    self.assertEqual(
                        provider._config["ledger_head"], self.ledger_head,
                    )

    def test_rotation_config_sidecar_aliasing_ledger_is_rejected(self):
        from app.promotion_ledger_rotation import rotate_promotion_ledger
        import fcntl

        rotation_root = self.root / "rotation-lock-alias"
        rotation_root.mkdir(mode=0o700)
        lock_path = self.config.with_name(self.config.name + ".rotation.lock")
        os.link(self.ledger, lock_path)
        real_flock = fcntl.flock
        acquisitions = []

        def guarded_flock(fd, operation):
            if operation == fcntl.LOCK_EX:
                acquisitions.append(fd)
                self.assertEqual(len(acquisitions), 1, "would deadlock on same inode")
            return real_flock(fd, operation)

        with patch("app.promotion_ledger_rotation.fcntl.flock", side_effect=guarded_flock):
            with self.assertRaisesRegex(ValueError, "rotation_config_lock_aliases_ledger"):
                rotate_promotion_ledger(
                    self.config, rotation_root=rotation_root, writers_quiesced=True,
                    signer_id="alias", signing_key=b"x" * 32,
                )



    def test_rotation_append_derives_root_and_retries_stale_checkpoint_path(self):
        from app.promotion_ledger_rotation import rotate_promotion_ledger

        rotation_root = self.root / "rotation-stale-retry"
        rotation_root.mkdir(mode=0o700)
        key = b"provider-rotation-test-key-material-32-bytes"
        rotate_promotion_ledger(
            self.config, rotation_root=rotation_root,
            signer_id="synthetic-rotation", signing_key=key,
            writers_quiesced=True,
        )
        first_checkpoint = Path(json.loads(self.config.read_text())["ledger_path"])
        event = {
            "decision_id": "stale-checkpoint-retry",
            "action": "reject", "record_id": None, "accepted": False,
        }
        result = append_promotion_event(
            first_checkpoint, event, rotation_config_path=self.config,
            rotation_signer_id="synthetic-rotation",
            rotation_signing_key=key,
        )
        self.assertEqual(result["generation"], 2)
        retry = append_promotion_event(
            first_checkpoint, event, rotation_config_path=self.config,
            rotation_signer_id="synthetic-rotation",
            rotation_signing_key=key,
        )
        self.assertTrue(retry["idempotent"])
        self.assertEqual(retry["generation"], 2)
        self.assertIsNotNone(load_reviewed_risk_provider(self.config))




    def test_rotation_config_inside_artifact_root_is_rejected_before_writes(self):
        from app.promotion_ledger_rotation import rotate_promotion_ledger

        root = self.root / "config-inside-artifact-root"
        root.mkdir(mode=0o700)
        root.chmod(0o700)
        config_inside = root / "provider.json"
        config_inside.write_bytes(self.config.read_bytes())
        config_inside.chmod(0o600)
        with self.assertRaisesRegex(
            ValueError, "rotation_config_must_be_outside_rotation_root",
        ):
            rotate_promotion_ledger(
                config_inside, rotation_root=root, writers_quiesced=True,
                signer_id="inside-root",
                signing_key=b"inside-root-signing-key-material-at-least-32-bytes",
            )
        self.assertEqual([item.name for item in root.iterdir()], ["provider.json"])



if __name__ == "__main__":
    unittest.main()
