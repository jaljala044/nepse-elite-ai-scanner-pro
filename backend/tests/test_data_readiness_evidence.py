import unittest

from app.data_readiness_evidence import assemble_training_evidence
from app.training_scope_manifest import approve_training_scope, build_training_scope_proposal


class DataReadinessEvidenceTests(unittest.TestCase):
    cutoff = "2026-11-30T12:00:00+05:45"
    dates = ["2026-11-27", "2026-11-30"]
    sources = ["floorsheet-1", "floorsheet-2"]
    review_key = "test-only-review-secret-key-at-least-32-bytes"
    reviewer_keys = {"test-reviewer": review_key}

    def inputs(self, **overrides):
        sessions = [
            {"session_date": day, "status": "verified",
             "session_state": "confirmed_trading_session", "available_at": self.cutoff}
            for day in self.dates
        ]
        provenance = [
            {"training_eligibility": {"rights_clearance": True},
             "capture": {"payload_sha256": "a" * 64, "source_record_id": source},
             "provenance_sha256": "b" * 64, "available_at": self.cutoff}
            for source in self.sources
        ]
        proposal = build_training_scope_proposal(
            scope_id="training-window-2026-11", as_of=self.cutoff,
            session_reports=sessions, provenance_reports=provenance)
        manifest = approve_training_scope(
            proposal, reviewer_id="test-reviewer", reviewed_at=self.cutoff,
            hmac_key=self.review_key)
        digest = manifest["scope_sha256"]
        return {
            "universe_report": {"manifest_verified": True, "scope_sha256": digest},
            "scope_manifest": manifest,
            "session_reports": sessions,
            "provenance_reports": provenance,
            "ohlcv_report": {"scope_sha256": digest, "covered_session_dates": self.dates,
                             "integrity_status": "passed", "unresolved_exception_count": 0},
            "broker_report": {"scope_sha256": digest, "covered_source_record_ids": self.sources,
                              "identity_policy_status": "passed",
                              "unresolved_identity_policy_violations": 0,
                              "verified_amount_coverage": 0.97},
            "point_in_time_report": {"scope_sha256": digest, "leakage_status": "passed",
                                     "future_input_count": 0, "premature_label_count": 0},
            "corporate_action_reviewed": True,
            "holdout_protocol_id": "walk-forward-v1",
            "historical_coverage": {"scope_sha256": digest, "covered_session_dates": self.dates},
            "evidence_snapshot_id": "snapshot-1",
        } | overrides

    def evaluate(self, inputs):
        return assemble_training_evidence(**inputs, scope_review_keys=self.reviewer_keys)

    def test_complete_scope_bound_evidence_can_pass(self):
        result = self.evaluate(self.inputs())
        self.assertTrue(result["scope_valid"])
        self.assertTrue(result["training_readiness"]["training_ready"])

    def test_missing_inputs_blocks_every_gate(self):
        result = assemble_training_evidence(
            universe_report=None, scope_manifest=None, session_reports=None,
            provenance_reports=None, ohlcv_report=None, broker_report=None,
            point_in_time_report=None, scope_review_keys=self.reviewer_keys)
        self.assertFalse(result["scope_valid"])
        self.assertFalse(result["training_readiness"]["training_ready"])

    def test_one_session_subset_cannot_clear_two_session_scope(self):
        inputs = self.inputs()
        inputs["session_reports"] = inputs["session_reports"][:1]
        result = self.evaluate(inputs)
        self.assertFalse(result["session_calendar_verified"])
        self.assertFalse(result["training_readiness"]["training_ready"])

    def test_one_source_subset_cannot_clear_two_source_scope(self):
        inputs = self.inputs()
        inputs["provenance_reports"] = inputs["provenance_reports"][:1]
        result = self.evaluate(inputs)
        self.assertFalse(result["source_rights_cleared"])
        self.assertFalse(result["source_lineage_complete"])
        self.assertFalse(result["training_readiness"]["training_ready"])

    def test_naked_coverage_scalar_cannot_clear_historical_scope(self):
        result = self.evaluate(self.inputs(historical_coverage=0.99))
        self.assertFalse(result["historical_coverage_threshold_met"])

    def test_report_with_wrong_scope_digest_is_rejected(self):
        inputs = self.inputs()
        inputs["ohlcv_report"]["scope_sha256"] = "0" * 64
        result = self.evaluate(inputs)
        self.assertFalse(result["ohlcv_integrity_passed"])
        self.assertIsNone(result["ohlcv_coverage"])

    def test_future_available_session_evidence_is_rejected(self):
        inputs = self.inputs()
        inputs["session_reports"][0]["available_at"] = "2026-12-01T00:00:00+05:45"
        result = self.evaluate(inputs)
        self.assertFalse(result["session_calendar_verified"])

    def test_unreviewed_or_tampered_manifest_is_rejected(self):
        for mutation in ({"reviewed": False}, {"scope_sha256": "f" * 64}):
            with self.subTest(mutation=mutation):
                inputs = self.inputs()
                inputs["scope_manifest"] = {**inputs["scope_manifest"], **mutation}
                result = self.evaluate(inputs)
                self.assertFalse(result["scope_valid"])
                self.assertFalse(result["training_readiness"]["training_ready"])

    def test_impossible_calendar_date_invalidates_signed_scope(self):
        inputs = self.inputs()
        inputs["scope_manifest"] = {
            **inputs["scope_manifest"],
            "expected_session_dates": ["2026-02-31", "2026-11-30"],
        }
        result = self.evaluate(inputs)
        self.assertFalse(result["scope_valid"])
        self.assertFalse(result["training_readiness"]["training_ready"])

    def test_malformed_nested_reports_fail_closed_without_raising(self):
        inputs = self.inputs()
        inputs["provenance_reports"][0]["training_eligibility"] = ["not", "a", "mapping"]
        inputs["point_in_time_report"] = ["not", "a", "mapping"]
        inputs["holdout_protocol_id"] = 123
        result = self.evaluate(inputs)
        self.assertFalse(result["source_rights_cleared"])
        self.assertFalse(result["point_in_time_leakage_checks_passed"])
        self.assertFalse(result["holdout_protocol_defined"])
        self.assertFalse(result["training_readiness"]["training_ready"])

    def test_malformed_identifiers_fail_closed_without_raising(self):
        inputs = self.inputs()
        inputs["session_reports"] = [{"session_date": ["not", "a", "date"]}]
        inputs["provenance_reports"] = [{"capture": {"source_record_id": {"bad": "id"}}}]
        result = self.evaluate(inputs)
        self.assertFalse(result["session_calendar_verified"])
        self.assertFalse(result["source_rights_cleared"])
        self.assertFalse(result["training_readiness"]["training_ready"])

    def test_incomplete_ohlcv_coverage_does_not_pass_integrity_gate(self):
        inputs = self.inputs()
        inputs["ohlcv_report"]["covered_session_dates"] = []
        result = self.evaluate(inputs)
        self.assertFalse(result["ohlcv_integrity_passed"])
        self.assertEqual(result["ohlcv_coverage"], 0.0)
        self.assertFalse(result["training_readiness"]["training_ready"])

    def test_empty_broker_inventory_does_not_pass_identity_gate(self):
        inputs = self.inputs()
        inputs["broker_report"]["covered_source_record_ids"] = []
        result = self.evaluate(inputs)
        self.assertFalse(result["broker_identity_policy_passed"])
        self.assertFalse(result["training_readiness"]["training_ready"])

    def test_duplicate_or_out_of_scope_coverage_dates_are_rejected(self):
        for dates in ([self.dates[0], self.dates[0]], ["2015-01-01"], [{"bad": "date"}]):
            with self.subTest(dates=dates):
                inputs = self.inputs()
                inputs["historical_coverage"] = {
                    "scope_sha256": inputs["scope_manifest"]["scope_sha256"],
                    "covered_session_dates": dates,
                }
                result = self.evaluate(inputs)
                self.assertFalse(result["historical_coverage_threshold_met"])

    def test_false_counters_and_unknown_rights_still_block(self):
        inputs = self.inputs()
        inputs["ohlcv_report"]["unresolved_exception_count"] = False
        inputs["provenance_reports"][0]["training_eligibility"]["rights_clearance"] = False
        result = self.evaluate(inputs)
        self.assertFalse(result["ohlcv_integrity_passed"])
        self.assertFalse(result["source_rights_cleared"])
        self.assertFalse(result["training_readiness"]["training_ready"])

    def test_report_mutation_after_review_invalidates_session_and_rights_gates(self):
        inputs = self.inputs()
        inputs["session_reports"][0]["session_state"] = "confirmed_exchange_closure"
        inputs["provenance_reports"][0]["capture"]["payload_sha256"] = "c" * 64
        result = self.evaluate(inputs)
        self.assertFalse(result["session_calendar_verified"])
        self.assertFalse(result["source_rights_cleared"])
        self.assertFalse(result["source_lineage_complete"])
        self.assertFalse(result["training_readiness"]["training_ready"])

    def test_report_order_does_not_change_signed_inventory(self):
        inputs = self.inputs()
        inputs["session_reports"].reverse()
        inputs["provenance_reports"].reverse()
        result = self.evaluate(inputs)
        self.assertTrue(result["session_calendar_verified"])
        self.assertTrue(result["source_rights_cleared"])
        self.assertTrue(result["training_readiness"]["training_ready"])


if __name__ == "__main__":
    unittest.main()
