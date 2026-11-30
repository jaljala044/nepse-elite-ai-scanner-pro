import unittest

from app.training_scope_manifest import (
    approve_training_scope,
    build_training_scope_proposal,
    verify_training_scope_approval,
)


class TrainingScopeManifestTests(unittest.TestCase):
    cutoff = "2026-11-30T12:00:00+05:45"
    key = "scope-review-test-secret-key-minimum-32-bytes"

    def inputs(self):
        sessions = [
            {"session_date": "2026-11-27", "status": "verified",
             "session_state": "confirmed_trading_session", "available_at": self.cutoff},
            {"session_date": "2026-11-30", "status": "verified",
             "session_state": "confirmed_trading_session", "available_at": self.cutoff},
        ]
        sources = [
            {"capture": {"source_record_id": "record-1"}, "available_at": self.cutoff},
            {"capture": {"source_record_id": "record-2"}, "available_at": self.cutoff},
        ]
        return sessions, sources

    def test_proposal_is_deterministic_but_not_approved(self):
        sessions, sources = self.inputs()
        first = build_training_scope_proposal(
            scope_id="scope-a", as_of=self.cutoff,
            session_reports=sessions, provenance_reports=sources)
        second = build_training_scope_proposal(
            scope_id="scope-a", as_of=self.cutoff,
            session_reports=list(reversed(sessions)), provenance_reports=list(reversed(sources)))
        self.assertEqual(first["scope_sha256"], second["scope_sha256"])
        self.assertEqual(first["review_status"], "review_required")
        self.assertFalse(verify_training_scope_approval(first, {"reviewer-1": self.key}))

    def test_scope_fingerprint_binds_complete_report_content(self):
        sessions, sources = self.inputs()
        first = build_training_scope_proposal(
            scope_id="scope-a", as_of=self.cutoff,
            session_reports=sessions, provenance_reports=sources)
        changed_sources = [dict(row) for row in sources]
        changed_sources[0] = {
            **changed_sources[0],
            "capture": {**changed_sources[0]["capture"], "payload_sha256": "c" * 64},
        }
        second = build_training_scope_proposal(
            scope_id="scope-a", as_of=self.cutoff,
            session_reports=sessions, provenance_reports=changed_sources)
        self.assertNotEqual(first["provenance_reports_sha256"], second["provenance_reports_sha256"])
        self.assertNotEqual(first["scope_sha256"], second["scope_sha256"])

    def test_approval_is_bound_to_scope_reviewer_and_timestamp(self):
        sessions, sources = self.inputs()
        proposal = build_training_scope_proposal(
            scope_id="scope-a", as_of=self.cutoff,
            session_reports=sessions, provenance_reports=sources)
        approved = approve_training_scope(
            proposal, reviewer_id="reviewer-1", reviewed_at=self.cutoff, hmac_key=self.key)
        self.assertTrue(verify_training_scope_approval(approved, {"reviewer-1": self.key}))
        self.assertFalse(verify_training_scope_approval(approved, {"reviewer-1": "different-key-minimum-32-bytes"}))
        self.assertFalse(verify_training_scope_approval(approved, {"unlisted-reviewer": self.key}))

    def test_scope_tampering_invalidates_signature(self):
        sessions, sources = self.inputs()
        proposal = build_training_scope_proposal(
            scope_id="scope-a", as_of=self.cutoff,
            session_reports=sessions, provenance_reports=sources)
        approved = approve_training_scope(
            proposal, reviewer_id="reviewer-1", reviewed_at=self.cutoff, hmac_key=self.key)
        approved["expected_session_dates"].append("2026-12-01")
        self.assertFalse(verify_training_scope_approval(approved, {"reviewer-1": self.key}))

    def test_boolean_review_flag_without_attestation_is_not_approval(self):
        sessions, sources = self.inputs()
        proposal = build_training_scope_proposal(
            scope_id="scope-a", as_of=self.cutoff,
            session_reports=sessions, provenance_reports=sources)
        forged = {**proposal, "reviewed": True, "review_status": "approved"}
        self.assertFalse(verify_training_scope_approval(forged, {"reviewer-1": self.key}))

    def test_review_cannot_precede_scope_as_of_cutoff(self):
        sessions, sources = self.inputs()
        proposal = build_training_scope_proposal(
            scope_id="scope-a", as_of=self.cutoff,
            session_reports=sessions, provenance_reports=sources)
        with self.assertRaisesRegex(ValueError, "cannot precede"):
            approve_training_scope(
                proposal, reviewer_id="reviewer-1",
                reviewed_at="2026-11-30T11:59:59+05:45", hmac_key=self.key)

    def test_future_available_evidence_is_rejected(self):
        sessions, sources = self.inputs()
        sessions[0]["available_at"] = "2026-12-01T00:00:00+05:45"
        with self.assertRaisesRegex(ValueError, "future-available"):
            build_training_scope_proposal(
                scope_id="scope-a", as_of=self.cutoff,
                session_reports=sessions, provenance_reports=sources)

    def test_duplicate_inventory_items_are_rejected(self):
        sessions, sources = self.inputs()
        sources[1]["capture"]["source_record_id"] = "record-1"
        with self.assertRaisesRegex(ValueError, "duplicate source"):
            build_training_scope_proposal(
                scope_id="scope-a", as_of=self.cutoff,
                session_reports=sessions, provenance_reports=sources)

    def test_missing_capture_identity_is_rejected(self):
        sessions, sources = self.inputs()
        sources[0]["capture"].pop("source_record_id")
        with self.assertRaisesRegex(ValueError, "source_record_id"):
            build_training_scope_proposal(
                scope_id="scope-a", as_of=self.cutoff,
                session_reports=sessions, provenance_reports=sources)


if __name__ == "__main__":
    unittest.main()
