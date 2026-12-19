import hashlib
import json
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from app.buy_qualification import (
    QualificationEnvelope, QualificationError, buy_authorized,
    _create_qualification_envelope, _REQUIRED_GATES,
    _canonical_json, _envelope_material,
)


class BuyQualificationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
        # Freeze the authorization clock for dated positive fixtures. Expiry
        # tests below explicitly move that clock beyond the policy window.
        from unittest.mock import patch
        clock_patch = patch("app.buy_qualification.datetime", wraps=datetime)
        self.clock = clock_patch.start()
        self.addCleanup(clock_patch.stop)
        self.clock.now.return_value = self.now
        self.cutoff = "2026-12-14T11:00:00Z"
        self.metadata = {
            "schema_version": "nepse.evidence/v1", "record_id": "ev-1",
            "symbol": "NABIL", "security_id": "123", "horizon": "swing",
            "decision_cutoff": self.cutoff, "available_at": "2026-12-14T10:00:00Z",
            "source_id": "source-1", "policy_version": "v3.1.1",
        }
        self.payload = json.dumps({**self.metadata, "close": "500"}).encode()
        self.record = {
            **self.metadata, "payload_bytes": self.payload,
            "source_payload_sha256": hashlib.sha256(self.payload).hexdigest(),
            "trust_tier": "authenticated_store",
            "source_validation_status": "verified",
            "finality_status": "final",
        }
        self.gates = self.make_gates()

    def make_gates(self):
        return {
            name: {
                "eligible": True, "trusted_eligible": True,
                "symbol": "NABIL", "security_id": "123", "horizon": "swing",
                "decision_cutoff": self.cutoff, "policy_version": "v3.1.1",
                "evidence_record_ids": ["ev-1"],
                "evidence_sha256s": [hashlib.sha256(self.payload).hexdigest()],
            }
            for name in _REQUIRED_GATES
        }

    def build(self, **overrides):
        record = dict(self.record)
        record.update(overrides.pop("record", {}))
        cutoff = overrides.pop("decision_cutoff", self.cutoff)
        return _create_qualification_envelope(
            requested_symbol="NABIL", requested_horizon="swing",
            decision_cutoff=cutoff, evidence_record_ids=["ev-1"],
            canonical_security_lookup=lambda symbol: {
                "symbol": "NABIL", "security_id": "123"
            },
            evidence_record_lookup=lambda record_id: record,
            resolve_named_gates=overrides.pop("resolve_named_gates", lambda *args: self.gates),
            policy_version=overrides.pop("policy_version", "v3.1.1"),
            now=overrides.pop("now", self.now), **overrides,
        )

    def test_server_envelope_authorizes_only_complete_bound_gates(self):
        envelope = self.build()
        self.assertTrue(buy_authorized(envelope))
        self.assertEqual(envelope.security_id, "123")
        self.assertEqual(envelope.evidence[0]["record_id"], "ev-1")

    def test_multi_record_raw_capture_binds_to_separate_normalized_row_digest(self):
        # The raw capture is a multi-slot bundle and intentionally does not
        # repeat one catalog row's metadata at its JSON root.
        raw_capture = b'{"slots":{"market_regime":{"value":"bull"}},"rows":[1,2,3]}'
        raw_digest = hashlib.sha256(raw_capture).hexdigest()
        normalized_record = {
            **self.metadata,
            "source_payload_sha256": raw_digest,
            "trust_tier": "authenticated_store",
            "source_validation_status": "verified",
            "finality_status": "final",
        }
        normalized_bytes = json.dumps(
            normalized_record, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False,
        ).encode("utf-8")
        normalized_digest = hashlib.sha256(normalized_bytes).hexdigest()
        record = {
            **normalized_record,
            "payload_bytes": raw_capture,
            "normalized_record_bytes": normalized_bytes,
            "normalized_record_sha256": normalized_digest,
        }
        gates = {
            name: {
                "eligible": True, "trusted_eligible": True,
                "symbol": "NABIL", "security_id": "123", "horizon": "swing",
                "decision_cutoff": self.cutoff, "policy_version": "v3.1.1",
                "evidence_record_ids": ["ev-1"],
                "evidence_sha256s": [raw_digest],
                "evidence_normalized_sha256s": [normalized_digest],
            }
            for name in _REQUIRED_GATES
        }
        envelope = self.build(
            record=record,
            resolve_named_gates=lambda *args: gates,
        )
        self.assertTrue(buy_authorized(envelope))
        self.assertEqual(envelope.evidence[0]["sha256"], raw_digest)
        self.assertEqual(envelope.evidence[0]["normalized_sha256"], normalized_digest)

        mismatched_gates = {
            name: dict(gate) for name, gate in gates.items()
        }
        mismatched_gates[_REQUIRED_GATES[0]]["evidence_normalized_sha256s"] = [
            "0" * 64
        ]
        with self.assertRaisesRegex(
            QualificationError,
            "risk_gate_binding_mismatch:" + _REQUIRED_GATES[0]
            + ":evidence_normalized_sha256s",
        ):
            self.build(
                record=record,
                resolve_named_gates=lambda *args: mismatched_gates,
            )

    def test_normalized_row_digest_tampering_is_rejected(self):
        raw_capture = b'{"slots":{"market_regime":{"value":"bull"}}}'
        raw_digest = hashlib.sha256(raw_capture).hexdigest()
        normalized_record = {
            **self.metadata,
            "source_payload_sha256": raw_digest,
            "trust_tier": "authenticated_store",
            "source_validation_status": "verified",
            "finality_status": "final",
        }
        normalized_bytes = json.dumps(
            normalized_record, sort_keys=True, separators=(",", ":"),
            ensure_ascii=False, allow_nan=False,
        ).encode("utf-8")
        normalized_digest = hashlib.sha256(normalized_bytes).hexdigest()
        record = {
            **normalized_record,
            "payload_bytes": raw_capture,
            "normalized_record_bytes": normalized_bytes,
            "normalized_record_sha256": "0" * 64,
        }
        gates = {
            name: {
                "eligible": True, "trusted_eligible": True,
                "symbol": "NABIL", "security_id": "123", "horizon": "swing",
                "decision_cutoff": self.cutoff, "policy_version": "v3.1.1",
                "evidence_record_ids": ["ev-1"],
                "evidence_sha256s": [raw_digest],
                "evidence_normalized_sha256s": [normalized_digest],
            }
            for name in _REQUIRED_GATES
        }
        with self.assertRaisesRegex(
            QualificationError, "evidence_normalized_record_digest_mismatch"
        ):
            self.build(record=record, resolve_named_gates=lambda *args: gates)

    def test_caller_forged_eligibility_flags_are_not_inputs(self):
        self.assertFalse(buy_authorized({
            "eligible": True, "trusted_eligible": True,
            "require_authenticated": False,
        }))

    def test_manually_constructed_envelope_is_not_server_sealed(self):
        forged = QualificationEnvelope(
            envelope_id="0" * 64, symbol="NABIL", security_id="123",
            horizon="swing", decision_cutoff=self.cutoff,
            policy_version="v3.1.1",
            evidence=({"record_id": "fake", "sha256": "0" * 64},),
            gates=self.gates, trusted_eligible=True, created_at=self.cutoff,
        )
        self.assertFalse(buy_authorized(forged))

    def test_rejects_cross_symbol_replay(self):
        with self.assertRaisesRegex(QualificationError, "cross_symbol"):
            self.build(record={"symbol": "NICA"})

    def test_rejects_cross_horizon_replay(self):
        with self.assertRaisesRegex(QualificationError, "cross_horizon"):
            self.build(record={"horizon": "investment"})

    def test_rejects_security_id_mismatch(self):
        with self.assertRaisesRegex(QualificationError, "security_id_mismatch"):
            self.build(record={"security_id": "999"})

    def test_rejects_numeric_security_id_coercion(self):
        with self.assertRaisesRegex(QualificationError, "security_id_mismatch"):
            self.build(record={"security_id": 123})

    def test_rejects_cutoff_mismatch(self):
        with self.assertRaisesRegex(QualificationError, "cutoff_mismatch"):
            self.build(record={"decision_cutoff": "2026-12-13T11:00:00Z"})

    def test_rejects_stale_evidence(self):
        with self.assertRaisesRegex(QualificationError, "stale"):
            self.build(record={"available_at": "2026-12-01T10:00:00Z"})

    def test_rejects_timestamp_precision_beyond_datetime_microseconds(self):
        with self.assertRaisesRegex(QualificationError, "precision_unsupported"):
            self.build(record={"available_at": "2026-12-14T11:00:00.1234567Z"})
        from app.buy_qualification import _timestamp
        self.assertEqual(
            _timestamp("2026-12-14T11:00:00.123456Z", "cutoff"),
            datetime(2026, 12, 14, 11, 0, 0, 123456, tzinfo=timezone.utc),
        )

    def test_timestamp_parser_rejects_non_rfc3339_separators_and_fractional_offsets(self):
        from app.buy_qualification import _timestamp
        for value in (
            "2026-12-14X11:00:00.1234567Z",
            "2026-12-14 11:00:00Z",
            "2026-12-14T11:00:00+05:45:00.1",
            "2026-12-14T11:00:00+0545",
        ):
            with self.subTest(value=value):
                with self.assertRaisesRegex(QualificationError, "cutoff_invalid"):
                    _timestamp(value, "cutoff")

    def test_rechecks_evidence_freshness_after_gate_resolution(self):
        def slow_resolver(*_args):
            self.clock.now.return_value = self.now + timedelta(days=7, seconds=1)
            return self.gates
        with self.assertRaisesRegex(QualificationError, "stale_evidence"):
            self.build(
                resolve_named_gates=slow_resolver,
                now_provider=lambda: self.clock.now.return_value,
            )

    def test_rechecks_evidence_expiry_after_envelope_hash_before_sealing(self):
        clock_values = iter((
            self.now,
            self.now + timedelta(days=7, seconds=1),
        ))
        with self.assertRaisesRegex(QualificationError, "stale_evidence"):
            self.build(now_provider=lambda: next(clock_values))

    def test_rejects_cutoff_that_moves_into_the_future_before_sealing(self):
        clock_values = iter((
            self.now,
            self.now.replace(hour=10, minute=59),
        ))
        with self.assertRaisesRegex(QualificationError, "future_decision_cutoff"):
            self.build(now_provider=lambda: next(clock_values))

    def test_nested_evidence_freeze_failure_is_a_qualification_error(self):
        nested = []
        for _ in range(600):
            nested = [nested]
        payload = json.dumps({**self.metadata, "nested": nested}).encode()
        with self.assertRaisesRegex(QualificationError, "evidence_payload_nesting_invalid"):
            self.build(record={
                "payload_bytes": payload,
                "source_payload_sha256": hashlib.sha256(payload).hexdigest(),
            })

    def test_rejects_future_evidence(self):
        with self.assertRaisesRegex(QualificationError, "future_evidence"):
            self.build(record={"available_at": "2026-12-15T10:00:00Z"})

    def test_rejects_digest_tampering(self):
        with self.assertRaisesRegex(QualificationError, "digest_mismatch"):
            self.build(record={"payload_bytes": b"tampered"})

    def test_rejects_payload_metadata_replay(self):
        altered = json.dumps({**self.metadata, "symbol": "NICA"}).encode()
        with self.assertRaisesRegex(QualificationError, "payload_record_mismatch"):
            self.build(record={
                "payload_bytes": altered,
                "source_payload_sha256": hashlib.sha256(altered).hexdigest(),
            })

    def test_rejects_payload_source_or_schema_missing(self):
        for field in ("source_id", "schema_version"):
            with self.subTest(field=field):
                payload_record = dict(self.metadata)
                payload_record.pop(field)
                altered = json.dumps({**payload_record, "close": "500"}).encode()
                with self.assertRaisesRegex(QualificationError, "payload_record_mismatch|payload_binding_missing"):
                    self.build(record={
                        "payload_bytes": altered,
                        "source_payload_sha256": hashlib.sha256(altered).hexdigest(),
                    })

    def test_rejects_provisional_store_record_even_with_trusted_tier(self):
        with self.assertRaisesRegex(QualificationError, "independently_verified_and_final"):
            self.build(record={"source_validation_status": "review_required",
                               "finality_status": "provisional",
                               "trust_tier": "authenticated_store"})

    def test_rejects_verified_but_nonfinal_store_record(self):
        with self.assertRaisesRegex(QualificationError, "independently_verified_and_final"):
            self.build(record={"source_validation_status": "verified",
                               "finality_status": "provisional",
                               "trust_tier": "authenticated_store"})

    def test_rejects_final_but_not_independently_verified_store_record(self):
        with self.assertRaisesRegex(QualificationError, "independently_verified_and_final"):
            self.build(record={"source_validation_status": "review_required",
                               "finality_status": "final",
                               "trust_tier": "authenticated_store"})

    def test_rejects_untrusted_evidence(self):
        for trust_tier in ("caller_attested", [], {}, None, 1):
            with self.subTest(trust_tier=trust_tier):
                with self.assertRaisesRegex(QualificationError, "not_authenticated"):
                    self.build(record={"trust_tier": trust_tier})

    def test_rejects_blank_schema_and_source_identifiers(self):
        for field in ("schema_version", "source_id"):
            with self.subTest(field=field):
                metadata = {**self.metadata, field: "   "}
                payload = json.dumps({**metadata, "close": "500"}).encode()
                with self.assertRaisesRegex(QualificationError, "payload_binding_missing"):
                    self.build(record={field: "   ", "payload_bytes": payload,
                                       "source_payload_sha256": hashlib.sha256(payload).hexdigest()})

    def test_rejects_unknown_policy(self):
        with self.assertRaisesRegex(QualificationError, "unknown_policy"):
            self.build(policy_version="unknown")

    def test_rejects_partial_named_gates(self):
        self.gates = dict(list(self.gates.items())[:-1])
        with self.assertRaisesRegex(QualificationError, "incomplete"):
            self.build()

    def test_rejects_untrusted_gate_even_if_eligible(self):
        self.gates["broker_trust"]["trusted_eligible"] = False
        with self.assertRaisesRegex(QualificationError, "not_trusted_eligible"):
            self.build()

    def test_rejects_gate_replay_from_other_cutoff(self):
        self.gates["market_regime"]["decision_cutoff"] = "2026-12-13T11:00:00Z"
        with self.assertRaisesRegex(QualificationError, "risk_gate_binding_mismatch"):
            self.build()

    def test_rejects_gate_evidence_digest_mismatch(self):
        self.gates["data_quality"]["evidence_sha256s"] = ["0" * 64]
        with self.assertRaisesRegex(QualificationError, "risk_gate_binding_mismatch"):
            self.build()

    def test_rejects_future_decision_cutoff(self):
        with self.assertRaisesRegex(QualificationError, "future_decision_cutoff"):
            self.build(decision_cutoff="2026-12-15T00:00:00Z")

    def test_rejects_caller_supplied_policy_and_clock_on_public_api(self):
        from app.buy_qualification import create_qualification_envelope
        common = {
            "requested_symbol": "NABIL", "requested_horizon": "swing",
            "decision_cutoff": self.cutoff, "evidence_record_ids": ["ev-1"],
            "canonical_security_lookup": lambda _: {"symbol": "NABIL", "security_id": "123"},
            "evidence_record_lookup": lambda _: self.record,
            "resolve_named_gates": lambda *args: self.gates,
        }
        for forbidden in ({"policy_version": "attacker-policy"}, {"now": self.now}):
            with self.subTest(forbidden=tuple(forbidden)):
                with self.assertRaises(TypeError):
                    create_qualification_envelope(**common, **forbidden)
        envelope = create_qualification_envelope(**common)
        self.assertEqual(envelope.policy_version, "v3.1.1")
        self.assertTrue(buy_authorized(envelope))

    def test_rejects_blank_canonical_security_id(self):
        with self.assertRaisesRegex(QualificationError, "canonical_identity_incomplete"):
            _create_qualification_envelope(
                requested_symbol="NABIL", requested_horizon="swing",
                decision_cutoff=self.cutoff, evidence_record_ids=["ev-1"],
                canonical_security_lookup=lambda _: {"symbol": "NABIL", "security_id": "   "},
                evidence_record_lookup=lambda _: self.record,
                resolve_named_gates=lambda *args: self.gates,
                policy_version="v3.1.1", now=self.now,
            )

    def test_material_hash_binds_symbol_without_replacing_registry_identity(self):
        envelope = self.build()
        forged = replace(envelope, symbol="NICA")
        self.assertEqual(forged.envelope_id, envelope.envelope_id)
        self.assertIs(forged._seal, envelope._seal)
        self.assertFalse(buy_authorized(forged))

    def test_rejects_recomputed_digest_on_replaced_identity(self):
        envelope = self.build()
        changed = replace(envelope, symbol="NICA")
        material = _envelope_material(
            symbol=changed.symbol, security_id=changed.security_id,
            horizon=changed.horizon, decision_cutoff=changed.decision_cutoff,
            policy_version=changed.policy_version, evidence=changed.evidence,
            gates=changed.gates, trusted_eligible=changed.trusted_eligible,
            created_at=changed.created_at,
        )
        forged = replace(changed, envelope_id=hashlib.sha256(_canonical_json(material)).hexdigest())
        self.assertFalse(buy_authorized(forged))

    def test_rejects_recomputed_digest_on_replaced_evidence(self):
        envelope = self.build()
        altered_evidence = (dict(envelope.evidence[0], record_id="ev-forged"),)
        changed = replace(envelope, evidence=altered_evidence)
        material = _envelope_material(
            symbol=changed.symbol, security_id=changed.security_id,
            horizon=changed.horizon, decision_cutoff=changed.decision_cutoff,
            policy_version=changed.policy_version, evidence=changed.evidence,
            gates=changed.gates, trusted_eligible=changed.trusted_eligible,
            created_at=changed.created_at,
        )
        forged = replace(changed, envelope_id=hashlib.sha256(_canonical_json(material)).hexdigest())
        self.assertFalse(buy_authorized(forged))

    def test_authorization_rejects_envelope_after_policy_freshness_expiry(self):
        issued_at = self.now - timedelta(days=8)
        available_at = (issued_at - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
        cutoff = issued_at.isoformat().replace("+00:00", "Z")
        metadata = {
            **self.metadata, "decision_cutoff": cutoff, "available_at": available_at,
        }
        payload = json.dumps({**metadata, "close": "500"}).encode()
        record = {
            **metadata, "payload_bytes": payload,
            "source_payload_sha256": hashlib.sha256(payload).hexdigest(),
            "trust_tier": "authenticated_store",
            "source_validation_status": "verified",
            "finality_status": "final",
        }
        gates = {
            name: {
                "eligible": True, "trusted_eligible": True,
                "symbol": "NABIL", "security_id": "123", "horizon": "swing",
                "decision_cutoff": cutoff, "policy_version": "v3.1.1",
                "evidence_record_ids": ["ev-1"],
                "evidence_sha256s": [hashlib.sha256(payload).hexdigest()],
            }
            for name in _REQUIRED_GATES
        }
        envelope = _create_qualification_envelope(
            requested_symbol="NABIL", requested_horizon="swing",
            decision_cutoff=cutoff, evidence_record_ids=["ev-1"],
            canonical_security_lookup=lambda _: {"symbol": "NABIL", "security_id": "123"},
            evidence_record_lookup=lambda _: record,
            resolve_named_gates=lambda *args: gates,
            policy_version="v3.1.1", now=issued_at,
        )
        self.assertFalse(buy_authorized(envelope))

    def test_identical_envelope_digests_keep_independent_issuance_seals(self):
        first = self.build()
        second = self.build()
        self.assertEqual(first.envelope_id, second.envelope_id)
        self.assertIsNot(first._seal, second._seal)
        self.assertTrue(buy_authorized(first))
        self.assertTrue(buy_authorized(second))

    def test_envelope_nested_mappings_are_immutable(self):
        envelope = self.build()
        with self.assertRaises(TypeError):
            envelope.gates["data_quality"]["eligible"] = False
        with self.assertRaises(TypeError):
            envelope.evidence[0]["sha256"] = "0" * 64
        self.assertTrue(buy_authorized(envelope))

    def test_authorization_rechecks_sealed_digest(self):
        envelope = self.build()
        symbol_tampered = replace(envelope, symbol="NICA")
        self.assertFalse(buy_authorized(symbol_tampered),
                         "symbol tampering must fail against the preserved envelope ID and seal")
        mutated = replace(envelope, envelope_id="0" * 64)
        self.assertFalse(buy_authorized(mutated))
        changed_gate = dict(envelope.gates)
        changed_gate["data_quality"] = {**envelope.gates["data_quality"], "eligible": False}
        tampered = replace(envelope, gates=changed_gate)
        self.assertFalse(buy_authorized(tampered))

    def test_rejects_duplicate_payload_members_even_with_valid_digest(self):
        for suffix in (b', "symbol": "NABIL"}',
                       b', "nested": {"value": 1, "value": 2}}'):
            with self.subTest(suffix=suffix):
                payload = self.payload[:-1] + suffix
                with self.assertRaisesRegex(QualificationError, "payload_schema_invalid"):
                    self.build(record={"payload_bytes": payload,
                                       "source_payload_sha256": hashlib.sha256(payload).hexdigest()})

    def test_rejects_nonstandard_json_constants_even_with_valid_digest(self):
        for constant in (b"NaN", b"Infinity", b"-Infinity", b"1e999", b"-1e999"):
            with self.subTest(constant=constant):
                payload = self.payload[:-1] + b', "metric": ' + constant + b"}"
                with self.assertRaisesRegex(QualificationError, "payload_schema_invalid"):
                    self.build(record={"payload_bytes": payload,
                                       "source_payload_sha256": hashlib.sha256(payload).hexdigest()})


    def test_rejects_record_policy_replay(self):
        with self.assertRaisesRegex(QualificationError, "evidence_policy_version_mismatch"):
            self.build(record={"policy_version": "v3.0"})

    def test_rejects_original_payload_policy_replay(self):
        self.payload = json.dumps({**self.metadata, "policy_version": "v3.0"}).encode()
        self.gates = self.make_gates()
        with self.assertRaisesRegex(QualificationError, "evidence_policy_version_mismatch"):
            self.build(record={"payload_bytes": self.payload,
                               "source_payload_sha256": hashlib.sha256(self.payload).hexdigest()})

    def test_rejects_missing_payload_policy(self):
        metadata = {k: v for k, v in self.metadata.items() if k != "policy_version"}
        self.payload = json.dumps(metadata).encode()
        self.gates = self.make_gates()
        with self.assertRaisesRegex(QualificationError, "evidence_policy_version_mismatch"):
            self.build(record={"payload_bytes": self.payload,
                               "source_payload_sha256": hashlib.sha256(self.payload).hexdigest()})


    def test_unsigned_adapter_metrics_never_reach_gate_resolver(self):
        def resolve(symbol, security_id, horizon, records):
            self.assertEqual(records[0]["close"], "500")
            self.assertNotIn("fabricated_signal", records[0])
            return self.gates
        envelope = self.build(record={"close": "9999", "fabricated_signal": True},
                              resolve_named_gates=resolve)
        self.assertTrue(buy_authorized(envelope))

    def test_raw_payload_cannot_override_authoritative_trust(self):
        payload = json.dumps({**self.metadata, "trust_tier": "caller_attested",
                              "finality_status": "provisional",
                              "source_validation_status": "unverified"}).encode()
        self.payload = payload
        self.gates = self.make_gates()
        def resolve(symbol, security_id, horizon, records):
            self.assertEqual(records[0]["trust_tier"], "authenticated_store")
            self.assertEqual(records[0]["finality_status"], "final")
            self.assertEqual(records[0]["source_validation_status"], "verified")
            return self.gates
        self.assertTrue(buy_authorized(self.build(
            record={"payload_bytes": payload,
                    "source_payload_sha256": hashlib.sha256(payload).hexdigest()},
            resolve_named_gates=resolve)))

    def test_gate_resolver_cannot_mutate_verified_payload(self):
        payload = json.dumps({**self.metadata, "metrics": {"series": [1, 2]}}).encode()
        self.payload = payload
        self.gates = self.make_gates()
        def resolve(symbol, security_id, horizon, records):
            with self.assertRaises(TypeError):
                records[0]["symbol"] = "NICA"
            with self.assertRaises(TypeError):
                records[0]["metrics"]["series"][0] = 999
            self.assertEqual(records[0]["metrics"]["series"], (1, 2))
            return self.gates
        self.assertTrue(buy_authorized(self.build(
            record={"payload_bytes": payload,
                    "source_payload_sha256": hashlib.sha256(payload).hexdigest()},
            resolve_named_gates=resolve)))

    def test_resolver_receives_exact_digest_not_embedded_digest(self):
        payload = json.dumps({**self.metadata, "source_payload_sha256": "0"*64}).encode()
        self.payload = payload
        self.gates = self.make_gates()
        digest = hashlib.sha256(payload).hexdigest()
        def resolve(symbol, security_id, horizon, records):
            self.assertEqual(records[0]["source_payload_sha256"], digest)
            return self.gates
        self.assertTrue(buy_authorized(self.build(
            record={"payload_bytes": payload, "source_payload_sha256": digest},
            resolve_named_gates=resolve)))

    def test_missing_finality_cannot_be_supplied_by_raw_payload(self):
        payload = json.dumps({**self.metadata, "finality_status": "final",
                              "source_validation_status": "verified",
                              "trust_tier": "authenticated_store"}).encode()
        with self.assertRaisesRegex(QualificationError, "independently_verified_and_final"):
            self.build(record={"payload_bytes": payload,
                               "source_payload_sha256": hashlib.sha256(payload).hexdigest(),
                               "finality_status": None})


    def test_selector_mutation_during_lookup_does_not_change_bound_ids(self):
        ids = ["ev-1"]
        def lookup(record_id):
            ids.append("unreviewed")
            return self.record
        envelope = _create_qualification_envelope(
            requested_symbol="NABIL", requested_horizon="swing",
            decision_cutoff=self.cutoff, evidence_record_ids=ids,
            canonical_security_lookup=lambda _: {"symbol": "NABIL", "security_id": "123"},
            evidence_record_lookup=lookup, resolve_named_gates=lambda *args: self.gates,
            policy_version="v3.1.1", now=self.now,
        )
        self.assertEqual(tuple(r["record_id"] for r in envelope.evidence), ("ev-1",))
        self.assertTrue(buy_authorized(envelope))

    def test_gate_result_is_independent_of_resolver_mutations(self):
        envelope = self.build()
        self.gates["data_quality"]["eligible"] = False
        self.gates["data_quality"]["evidence_record_ids"].append("unreviewed")
        self.assertTrue(buy_authorized(envelope))
        self.assertEqual(envelope.gates["data_quality"]["evidence_record_ids"], ("ev-1",))

    def test_ambiguous_gate_keys_rejected_without_coercion(self):
        self.gates["data_quality"]["metrics"] = {1: "first", "1": "second"}
        with self.assertRaisesRegex(QualificationError, "envelope_nonstring_key"):
            self.build()

    def test_nonfinite_gate_metrics_rejected_before_issuance(self):
        for value in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(value=value):
                self.gates["data_quality"]["metrics"] = {"value": value}
                with self.assertRaisesRegex(QualificationError, "envelope_nonfinite_value"):
                    self.build()

    def test_retired_policy_envelope_cannot_authorize(self):
        from unittest.mock import patch
        envelope = self.build()
        with patch("app.buy_qualification._ACTIVE_POLICY_VERSION", "v3.2"):
            self.assertFalse(buy_authorized(envelope))


    def test_null_gate_mapping_denied(self):
        self.assertFalse(buy_authorized(replace(self.build(), gates=None)))

    def test_scalar_gate_mapping_denied(self):
        self.assertFalse(buy_authorized(replace(self.build(), gates=1)))

    def test_unhashable_gate_members_denied(self):
        self.assertFalse(buy_authorized(replace(self.build(), gates=[{}])))

    def test_nonmapping_evidence_reference_denied(self):
        self.assertFalse(buy_authorized(replace(self.build(), evidence=(1,))))

    def test_mutable_evidence_container_denied(self):
        envelope = self.build()
        self.assertFalse(buy_authorized(replace(envelope, evidence=list(envelope.evidence))))

    def test_unhashable_policy_version_denied(self):
        self.assertFalse(buy_authorized(replace(self.build(), policy_version=[])))

    def test_nonstring_envelope_digest_denied(self):
        self.assertFalse(buy_authorized(replace(self.build(), envelope_id=b"0"*64)))

    def test_utc_conversion_overflow_rejected(self):
        from app.buy_qualification import _timestamp
        for value in ("0001-01-01T00:00:00+01:00", "9999-12-31T23:59:59-01:00"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(QualificationError, "cutoff_invalid"):
                    _timestamp(value, "cutoff")

    def test_recursive_gate_result_rejected(self):
        self.gates["data_quality"]["metrics"] = cycle = {}
        cycle["self"] = cycle
        with self.assertRaisesRegex(QualificationError, "risk_gate_nesting_invalid"):
            self.build()

    def test_unpaired_surrogate_gate_result_rejected(self):
        self.gates["data_quality"]["metrics"] = {"label": "\ud800"}
        with self.assertRaisesRegex(QualificationError, "envelope_serialization_invalid"):
            self.build()


    def test_replaced_evidence_mapping_cannot_bypass_freshness(self):
        envelope = self.build()
        original = envelope.evidence[0]

        class SplitView(dict):
            def __init__(self, source, cutoff):
                super().__init__(source)
                self._source = source
                self._cutoff = cutoff

            def items(self):
                return self._source.items()

            def get(self, key, default=None):
                if key == "available_at":
                    return self._cutoff
                return self._source.get(key, default)

        self.clock.now.return_value = self.now + timedelta(days=8)
        self.assertFalse(buy_authorized(envelope))
        # Put the original evidence just outside the seven-day window while
        # the substituted cutoff remains just inside it. Both the original
        # envelope and the forged split view must be rejected.
        self.clock.now.return_value = self.now + timedelta(days=7, minutes=-90)
        self.assertFalse(buy_authorized(envelope))
        # A mapping whose digest view and freshness view disagree must not
        # reuse an issued seal, even when dataclasses.replace retains it.
        forged = replace(
            envelope,
            evidence=(SplitView(original, envelope.decision_cutoff),),
        )
        self.assertFalse(buy_authorized(forged))


if __name__ == "__main__":
    unittest.main()
