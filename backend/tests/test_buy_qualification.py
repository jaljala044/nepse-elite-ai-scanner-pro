import hashlib
import unittest
from datetime import datetime, timezone

from app.buy_qualification import (
    QualificationEnvelope, QualificationError, buy_authorized,
    create_qualification_envelope, _REQUIRED_GATES,
)


class BuyQualificationTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 14, 12, tzinfo=timezone.utc)
        self.cutoff = "2026-12-14T11:00:00Z"
        self.payload = b'{"close":"500","symbol":"NABIL"}'
        self.record = {
            "record_id": "ev-1", "symbol": "NABIL", "security_id": "123",
            "horizon": "swing", "decision_cutoff": self.cutoff,
            "available_at": "2026-12-14T10:00:00Z",
            "payload_bytes": self.payload,
            "source_payload_sha256": hashlib.sha256(self.payload).hexdigest(),
            "trust_tier": "authenticated",
        }
        self.gates = {name: {"eligible": True, "trusted_eligible": True}
                      for name in _REQUIRED_GATES}

    def build(self, **overrides):
        record = dict(self.record)
        record.update(overrides.pop("record", {}))
        cutoff = overrides.pop("decision_cutoff", self.cutoff)
        policy = overrides.pop("policy_version", "v3.1.1")
        return create_qualification_envelope(
            requested_symbol="NABIL", requested_horizon="swing",
            decision_cutoff=cutoff, evidence_record_ids=["ev-1"],
            canonical_security_lookup=lambda symbol: {
                "symbol": "NABIL", "security_id": "123"
            },
            evidence_record_lookup=lambda record_id: record,
            resolve_named_gates=lambda *args: self.gates,
            policy_version=policy,
            supported_policy_versions={"v3.1.1"},
            now=self.now, **overrides,
        )

    def test_server_envelope_authorizes_only_complete_trusted_gates(self):
        envelope = self.build()
        self.assertTrue(buy_authorized(envelope))
        self.assertEqual(envelope.security_id, "123")
        self.assertEqual(envelope.evidence[0]["record_id"], "ev-1")

    def test_caller_forged_eligibility_flags_are_not_inputs(self):
        self.assertFalse(buy_authorized({
            "eligible": True, "trusted_eligible": True,
            "require_authenticated": False,
        }))

    def test_manually_constructed_envelope_is_not_server_sealed(self):
        forged = QualificationEnvelope(
            envelope_id="0" * 64, symbol="NABIL", security_id="123",
            horizon="swing", decision_cutoff=self.cutoff,
            policy_version="v3.1.1", evidence=({"record_id": "fake", "sha256": "0" * 64},),
            gates=self.gates, trusted_eligible=True, created_at=self.cutoff,
        )
        self.assertFalse(buy_authorized(forged))

    def test_rejects_cross_symbol_replay(self):
        with self.assertRaisesRegex(QualificationError, "cross_symbol"):
            self.build(record={"symbol": "NICA"})

    def test_rejects_cross_horizon_replay(self):
        with self.assertRaisesRegex(QualificationError, "cross_horizon"):
            self.build(record={"horizon": "investment"})

    def test_rejects_cutoff_mismatch(self):
        with self.assertRaisesRegex(QualificationError, "cutoff_mismatch"):
            self.build(record={"decision_cutoff": "2026-12-13T11:00:00Z"})

    def test_rejects_stale_evidence(self):
        with self.assertRaisesRegex(QualificationError, "stale"):
            self.build(record={"available_at": "2026-12-01T10:00:00Z"})

    def test_rejects_future_evidence(self):
        with self.assertRaisesRegex(QualificationError, "future_evidence"):
            self.build(record={"available_at": "2026-12-15T10:00:00Z"})

    def test_rejects_digest_tampering(self):
        with self.assertRaisesRegex(QualificationError, "digest_mismatch"):
            self.build(record={"payload_bytes": b"tampered"})

    def test_rejects_untrusted_evidence(self):
        with self.assertRaisesRegex(QualificationError, "not_authenticated"):
            self.build(record={"trust_tier": "caller_attested"})

    def test_rejects_unknown_policy(self):
        with self.assertRaisesRegex(QualificationError, "unknown_policy"):
            self.build(policy_version="unknown")

    def test_rejects_partial_named_gates(self):
        self.gates = dict(list(self.gates.items())[:-1])
        with self.assertRaisesRegex(QualificationError, "incomplete"):
            self.build()

    def test_rejects_untrusted_gate_even_if_eligible(self):
        self.gates["broker_trust"] = {"eligible": True, "trusted_eligible": False}
        with self.assertRaisesRegex(QualificationError, "not_trusted_eligible"):
            self.build()

    def test_rejects_future_decision_cutoff(self):
        with self.assertRaisesRegex(QualificationError, "future_decision_cutoff"):
            self.build(decision_cutoff="2026-12-15T00:00:00Z")


if __name__ == "__main__":
    unittest.main()
