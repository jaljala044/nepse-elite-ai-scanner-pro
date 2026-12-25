"""Standard-library regression tests for the historical generation contract."""
import unittest

from app.historical_generation_contract import validate_generation_manifest


def manifest(**overrides):
    value = {
        "generation_id": "gen-fixture-001",
        "release_id": "release-fixture-001",
        "source_id": "fixture-provider",
        "source_observed_at_utc": "2026-12-23T15:00:00Z",
        "decision_cutoff_utc": "2026-12-23T15:05:00+00:00",
        "generated_at_utc": "2026-12-23T15:06:00Z",
        "artifact_sha256": "a" * 64,
        "provider_rights_status": "qualified",
        "rights_evidence_sha256": "b" * 64,
        "source_lineage": ["fixture-provider:archive-001"],
    }
    value.update(overrides)
    return value


class HistoricalGenerationContractTests(unittest.TestCase):
    def test_accepts_complete_utc_generation(self):
        result = validate_generation_manifest(manifest())
        self.assertEqual(result.generation_id, "gen-fixture-001")
        self.assertEqual(result.source_observed_at_utc.utcoffset().total_seconds(), 0)
        self.assertEqual(result.source_lineage, ("fixture-provider:archive-001",))

    def test_rejects_local_capture_time_substituted_for_observation(self):
        value = manifest()
        value.pop("source_observed_at_utc")
        value["captured_at"] = "2026-12-23T15:00:00Z"
        with self.assertRaisesRegex(ValueError, "source_observed_at_utc is required"):
            validate_generation_manifest(value)

    def test_rejects_unqualified_provider_rights(self):
        with self.assertRaisesRegex(ValueError, "rights are not qualified"):
            validate_generation_manifest(manifest(provider_rights_status="pending"))

    def test_rejects_missing_rights_evidence_pin(self):
        with self.assertRaisesRegex(ValueError, "rights_evidence_sha256"):
            validate_generation_manifest(manifest(rights_evidence_sha256=None))

    def test_rejects_bad_artifact_digest(self):
        with self.assertRaisesRegex(ValueError, "artifact_sha256"):
            validate_generation_manifest(manifest(artifact_sha256="not-a-hash"))

    def test_rejects_naive_timestamp(self):
        with self.assertRaisesRegex(ValueError, "explicit UTC offset"):
            validate_generation_manifest(manifest(source_observed_at_utc="2026-12-23T15:00:00"))

    def test_rejects_non_utc_timestamp(self):
        with self.assertRaisesRegex(ValueError, "must be UTC"):
            validate_generation_manifest(manifest(source_observed_at_utc="2026-12-23T19:00:00+04:00"))

    def test_rejects_cutoff_before_observation(self):
        with self.assertRaisesRegex(ValueError, "cannot precede source observation"):
            validate_generation_manifest(manifest(decision_cutoff_utc="2026-12-23T14:59:00Z"))

    def test_rejects_generation_time_before_observation(self):
        with self.assertRaisesRegex(ValueError, "cannot precede source observation"):
            validate_generation_manifest(manifest(generated_at_utc="2026-12-23T14:59:00Z"))

    def test_rejects_generation_time_before_decision_cutoff(self):
        with self.assertRaisesRegex(ValueError, "cannot precede decision cutoff"):
            validate_generation_manifest(manifest(generated_at_utc="2026-12-23T15:04:00Z"))

    def test_rejects_empty_or_duplicate_lineage(self):
        with self.assertRaisesRegex(ValueError, "at least one"):
            validate_generation_manifest(manifest(source_lineage=[]))
        with self.assertRaisesRegex(ValueError, "must be unique"):
            validate_generation_manifest(manifest(source_lineage=["same", "same"]))


if __name__ == "__main__":
    unittest.main()
