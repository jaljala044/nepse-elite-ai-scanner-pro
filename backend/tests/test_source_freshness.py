from datetime import datetime, timezone
import unittest
from app.source_freshness import source_freshness

class SourceFreshnessTests(unittest.TestCase):
    NOW = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    ENVELOPE = {"source_id": "provider-a", "source_observed_at": "2026-12-24T11:55:00Z", "fetched_at": "2026-12-24T11:56:00Z", "payload_sha256": "a" * 64}

    def test_missing_provider_timestamp_is_unknown_not_calculation_time(self):
        result = source_freshness({"date": "2026-12-24"}, calculated_at=self.NOW)
        self.assertEqual(result, {"status": "UNKNOWN", "reason": "source_observation_provenance_missing"})

    def test_valid_provider_envelope_is_fresh_and_keeps_distinct_times(self):
        result = source_freshness(self.ENVELOPE, calculated_at=self.NOW)
        self.assertEqual(result["status"], "FRESH")
        self.assertEqual(result["source_observed_at_utc"], "2026-12-24T11:55:00Z")
        self.assertEqual(result["fetched_at_utc"], "2026-12-24T11:56:00Z")
        self.assertFalse(result["calculated_at_is_observation_time"])
        self.assertNotIn("observed_at_utc", result)

    def test_old_provider_observation_is_stale(self):
        row = dict(self.ENVELOPE, source_observed_at="2026-12-24T11:00:00Z", fetched_at="2026-12-24T11:01:00Z")
        self.assertEqual(source_freshness(row, calculated_at=self.NOW)["status"], "STALE")

    def test_naive_source_timestamp_is_invalid(self):
        row = dict(self.ENVELOPE, source_observed_at="2026-12-24T11:55:00")
        self.assertEqual(source_freshness(row, calculated_at=self.NOW), {"status": "INVALID", "reason": "source_observed_at_timezone_required"})

    def test_source_observation_after_fetch_is_invalid(self):
        row = dict(self.ENVELOPE, source_observed_at="2026-12-24T11:57:00Z")
        self.assertEqual(source_freshness(row, calculated_at=self.NOW), {"status": "INVALID", "reason": "source_observation_after_fetch"})

    def test_invalid_hash_is_rejected(self):
        row = dict(self.ENVELOPE, payload_sha256="not-a-hash")
        self.assertEqual(source_freshness(row, calculated_at=self.NOW), {"status": "INVALID", "reason": "payload_sha256_invalid"})

    def test_calculation_time_must_be_aware(self):
        with self.assertRaisesRegex(ValueError, "calculated_at_must_be_timezone_aware"):
            source_freshness(self.ENVELOPE, calculated_at=datetime(2026, 12, 24, 12))

    def test_future_observation_beyond_skew_is_invalid(self):
        row = dict(self.ENVELOPE, source_observed_at="2026-12-24T12:02:00Z", fetched_at="2026-12-24T12:03:00Z")
        self.assertEqual(source_freshness(row, calculated_at=self.NOW), {"status": "INVALID", "reason": "source_observation_in_future"})

if __name__ == "__main__":
    unittest.main()
