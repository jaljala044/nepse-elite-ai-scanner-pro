import os
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.training_scope_manifest import approve_training_scope

from evaluate_training_readiness import _reviewer_keys_from_env, evaluate_from_paths


class ReadinessCliTests(unittest.TestCase):
    def write_json(self, root, name, value):
        path = root / name
        path.write_text(json.dumps(value), encoding="utf-8")
        return str(path)

    def args(self, **values):
        defaults = {
            "universe_report": None, "session_reports": None, "provenance_reports": None,
            "ohlcv_report": None, "broker_report": None, "point_in_time_report": None,
            "scope_manifest": None, "corporate_action_reviewed": False, "holdout_protocol_id": None,
            "historical_coverage": None, "evidence_snapshot_id": None,
        }
        defaults.update(values)
        return SimpleNamespace(**defaults)

    def test_missing_reports_return_blockers_without_side_effects(self):
        result = evaluate_from_paths(self.args())
        self.assertFalse(result["training_readiness"]["training_ready"])
        self.assertEqual(result["readiness_report_policy"],
                         "read_only_no_canonical_promotion_no_training_execution")

    def test_complete_scope_bound_reports_can_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scope = {
                "scope_id": "cli-test-scope",
                "as_of": "2026-11-30T12:00:00+05:45",
                "expected_session_dates": ["2026-11-30"],
                "expected_source_record_ids": ["row-1"],
            }
            import hashlib
            canonical = json.dumps(scope, sort_keys=True, separators=(",", ":")).encode()
            digest = hashlib.sha256(canonical).hexdigest()
            scope = approve_training_scope(
                {**scope, "scope_sha256": digest, "review_status": "review_required", "reviewed": False},
                reviewer_id="cli-reviewer", reviewed_at="2026-11-30T12:01:00+05:45",
                hmac_key="cli-test-review-secret-key-minimum-32-bytes")
            args = self.args(
                scope_manifest=self.write_json(root, "scope.json", scope),
                universe_report=self.write_json(root, "universe.json", {
                    "manifest_verified": True, "scope_sha256": digest}),
                session_reports=self.write_json(root, "sessions.json", [{
                    "session_date": "2026-11-30", "status": "verified",
                    "session_state": "confirmed_trading_session",
                    "available_at": "2026-11-30T12:00:00+05:45"}]),
                provenance_reports=self.write_json(root, "provenance.json", [{
                    "training_eligibility": {"rights_clearance": True},
                    "capture": {"payload_sha256": "a"*64, "source_record_id": "row-1"},
                    "provenance_sha256": "b"*64, "available_at": "2026-11-30T12:00:00+05:45"}]),
                ohlcv_report=self.write_json(root, "ohlcv.json", {
                    "scope_sha256": digest, "covered_session_dates": ["2026-11-30"],
                    "integrity_status": "passed", "unresolved_exception_count": 0}),
                broker_report=self.write_json(root, "broker.json", {
                    "scope_sha256": digest, "covered_source_record_ids": ["row-1"],
                    "identity_policy_status": "passed", "unresolved_identity_policy_violations": 0,
                    "verified_amount_coverage": 0.97}),
                point_in_time_report=self.write_json(root, "pit.json", {
                    "scope_sha256": digest, "leakage_status": "passed",
                    "future_input_count": 0, "premature_label_count": 0}),
                corporate_action_reviewed=True, holdout_protocol_id="walk-forward-v1",
                historical_coverage=self.write_json(root, "coverage.json", {
                    "scope_sha256": digest, "covered_session_dates": ["2026-11-30"]}),
                evidence_snapshot_id="snapshot-1")
            with patch.dict(os.environ, {"NEPSE_TRAINING_SCOPE_REVIEWER_KEYS_JSON": json.dumps({"cli-reviewer": "cli-test-review-secret-key-minimum-32-bytes"})}):
                result = evaluate_from_paths(args)
            self.assertTrue(result["training_readiness"]["training_ready"], result)
            self.assertFalse(result["training_readiness"]["model_performance_claimed"])

    def test_reviewer_registry_rejects_malformed_or_short_secrets(self):
        with patch.dict(os.environ, {"NEPSE_TRAINING_SCOPE_REVIEWER_KEYS_JSON": "{broken"}):
            self.assertIsNone(_reviewer_keys_from_env())
        with patch.dict(os.environ, {"NEPSE_TRAINING_SCOPE_REVIEWER_KEYS_JSON": json.dumps({"reviewer": "short"})}):
            self.assertIsNone(_reviewer_keys_from_env())

    def test_reviewer_registry_loads_only_well_formed_key_mapping(self):
        mapping = {"reviewer-1": "a" * 40, "reviewer-2": "b" * 40}
        with patch.dict(os.environ, {"NEPSE_TRAINING_SCOPE_REVIEWER_KEYS_JSON": json.dumps(mapping)}):
            self.assertEqual(_reviewer_keys_from_env(), mapping)

    def test_legacy_scalar_coverage_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            scalar_path = self.write_json(Path(tmp), "legacy-coverage.json", 0.99)
            result = evaluate_from_paths(self.args(historical_coverage=scalar_path))
        self.assertFalse(result["training_readiness"]["training_ready"])

    def test_malformed_json_is_not_silently_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "broken.json"
            path.write_text("{", encoding="utf-8")
            with self.assertRaises(json.JSONDecodeError):
                evaluate_from_paths(self.args(universe_report=str(path)))


if __name__ == "__main__":
    unittest.main()
