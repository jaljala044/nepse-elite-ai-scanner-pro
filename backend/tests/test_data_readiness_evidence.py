import hashlib
import json
import unittest

from app.data_readiness_evidence import assemble_training_evidence
from app.training_scope_manifest import approve_training_scope


class DataReadinessEvidenceTests(unittest.TestCase):
    cutoff = "2026-11-30T12:00:00+05:45"
    dates = ["2026-11-27", "2026-11-30"]
    sources = ["floorsheet-1", "floorsheet-2"]
    review_key = "test-only-review-secret-key-at-least-32-bytes"

    def manifest(self):
        scope_id = "training-window-2026-11"
        payload = {
            "as_of": self.cutoff,
            "expected_session_dates": self.dates,
            "expected_source_record_ids": self.sources,
            "scope_id": scope_id,
        }
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        proposal = {**payload, "review_status": "review_required", "reviewed": False, "scope_sha256": digest}
        return approve_training_scope(proposal, reviewer_id="test-reviewer",
                                      reviewed_at=self.cutoff, hmac_key=self.review_key)

    def inputs(self, **overrides):
        manifest = self.manifest()
        digest = manifest["scope_sha256"]
        return {
            "universe_report": {"manifest_verified": True, "scope_sha256": digest},
            "scope_manifest": manifest,
            "session_reports": [
                {"session_date": date, "status": "verified",
                 "session_state": "confirmed_trading_session", "available_at": self.cutoff}
                for date in self.dates
            ],
            "provenance_reports": [
                {"training_eligibility": {"rights_clearance": True},
                 "capture": {"payload_sha256": "a" * 64, "source_record_id": source},
                 "provenance_sha256": "b" * 64, "available_at": self.cutoff}
                for source in self.sources
            ],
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

    def test_complete_scope_bound_evidence_can_pass(self):
        result = assemble_training_evidence(**self.inputs(), scope_review_keys={"test-reviewer": self.review_key})
        self.assertTrue(result["scope_valid"])
        self.assertTrue(result["training_readiness"]["training_ready"])

    def test_missing_inputs_blocks_every_gate(self):
        result = assemble_training_evidence(
            universe_report=None, scope_manifest=None, session_reports=None,
            provenance_reports=None, ohlcv_report=None, broker_report=None,
            point_in_time_report=None, scope_review_keys={"test-reviewer": self.review_key})
        self.assertFalse(result["scope_valid"])
        self.assertFalse(result["training_readiness"]["training_ready"])

    def test_one_session_subset_cannot_clear_two_session_scope(self):
        inputs = self.inputs()
        inputs["session_reports"] = inputs["session_reports"][:1]
        result = assemble_training_evidence(**inputs, scope_review_keys={"test-reviewer": self.review_key})
        self.assertFalse(result["session_calendar_verified"])
        self.assertFalse(result["training_readiness"]["training_ready"])

    def test_one_source_subset_cannot_clear_two_source_scope(self):
        inputs = self.inputs()
        inputs["provenance_reports"] = inputs["provenance_reports"][:1]
        result = assemble_training_evidence(**inputs, scope_review_keys={"test-reviewer": self.review_key})
        self.assertFalse(result["source_rights_cleared"])
        self.assertFalse(result["source_lineage_complete"])
        self.assertFalse(result["training_readiness"]["training_ready"])

    def test_naked_coverage_scalar_cannot_clear_historical_scope(self):
        inputs = self.inputs(historical_coverage=0.99)
        result = assemble_training_evidence(**inputs, scope_review_keys={"test-reviewer": self.review_key})
        self.assertFalse(result["historical_coverage_threshold_met"])

    def test_report_with_wrong_scope_digest_is_rejected(self):
        inputs = self.inputs()
        inputs["ohlcv_report"]["scope_sha256"] = "0" * 64
        result = assemble_training_evidence(**inputs, scope_review_keys={"test-reviewer": self.review_key})
        self.assertFalse(result["ohlcv_integrity_passed"])
        self.assertIsNone(result["ohlcv_coverage"])

    def test_future_available_session_evidence_is_rejected(self):
        inputs = self.inputs()
        inputs["session_reports"][0]["available_at"] = "2026-12-01T00:00:00+05:45"
        result = assemble_training_evidence(**inputs, scope_review_keys={"test-reviewer": self.review_key})
        self.assertFalse(result["session_calendar_verified"])

    def test_unreviewed_or_tampered_manifest_is_rejected(self):
        for mutation in ({"reviewed": False}, {"scope_sha256": "f" * 64}):
            with self.subTest(mutation=mutation):
                inputs = self.inputs()
                inputs["scope_manifest"] = {**inputs["scope_manifest"], **mutation}
                result = assemble_training_evidence(**inputs, scope_review_keys={"test-reviewer": self.review_key})
                self.assertFalse(result["scope_valid"])
                self.assertFalse(result["training_readiness"]["training_ready"])

    def test_impossible_calendar_date_invalidates_manifest(self):
        inputs = self.inputs()
        manifest = inputs["scope_manifest"]
        payload = {
            "as_of": manifest["as_of"],
            "expected_session_dates": ["2026-02-31", "2026-11-30"],
            "expected_source_record_ids": manifest["expected_source_record_ids"],
            "scope_id": manifest["scope_id"],
        }
        digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        inputs["scope_manifest"] = {**payload, "reviewed": True, "scope_sha256": digest}
        result = assemble_training_evidence(**inputs, scope_review_keys={"test-reviewer": self.review_key})
        self.assertFalse(result["scope_valid"])
        self.assertFalse(result["training_readiness"]["training_ready"])

    def test_malformed_nested_reports_fail_closed_without_raising(self):
        inputs = self.inputs()
        inputs["provenance_reports"][0]["training_eligibility"] = ["not", "a", "mapping"]
        inputs["point_in_time_report"] = ["not", "a", "mapping"]
        inputs["holdout_protocol_id"] = 123
        result = assemble_training_evidence(**inputs, scope_review_keys={"test-reviewer": self.review_key})
        self.assertFalse(result["source_rights_cleared"])
        self.assertFalse(result["point_in_time_leakage_checks_passed"])
        self.assertFalse(result["holdout_protocol_defined"])
        self.assertFalse(result["training_readiness"]["training_ready"])

    def test_malformed_identifiers_fail_closed_without_raising(self):
        inputs = self.inputs()
        inputs["session_reports"] = [{"session_date": ["not", "a", "date"]}]
        inputs["provenance_reports"] = [{"capture": {"source_record_id": {"bad": "id"}}}]
        result = assemble_training_evidence(**inputs, scope_review_keys={"test-reviewer": self.review_key})
        self.assertFalse(result["session_calendar_verified"])
        self.assertFalse(result["source_rights_cleared"])
        self.assertFalse(result["training_readiness"]["training_ready"])

    def test_incomplete_ohlcv_coverage_does_not_pass_integrity_gate(self):
        inputs = self.inputs()
        inputs["ohlcv_report"]["covered_session_dates"] = []
        result = assemble_training_evidence(**inputs, scope_review_keys={"test-reviewer": self.review_key})
        self.assertFalse(result["ohlcv_integrity_passed"])
        self.assertEqual(result["ohlcv_coverage"], 0.0)
        self.assertFalse(result["training_readiness"]["training_ready"])

    def test_empty_broker_inventory_does_not_pass_identity_gate(self):
        inputs = self.inputs()
        inputs["broker_report"]["covered_source_record_ids"] = []
        result = assemble_training_evidence(**inputs, scope_review_keys={"test-reviewer": self.review_key})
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
                result = assemble_training_evidence(**inputs, scope_review_keys={"test-reviewer": self.review_key})
                self.assertFalse(result["historical_coverage_threshold_met"])

    def test_false_counters_and_unknown_rights_still_block(self):
        inputs = self.inputs()
        inputs["ohlcv_report"]["unresolved_exception_count"] = False
        inputs["provenance_reports"][0]["training_eligibility"]["rights_clearance"] = False
        result = assemble_training_evidence(**inputs, scope_review_keys={"test-reviewer": self.review_key})
        self.assertFalse(result["ohlcv_integrity_passed"])
        self.assertFalse(result["source_rights_cleared"])
        self.assertFalse(result["training_readiness"]["training_ready"])


if __name__ == "__main__":
    unittest.main()
