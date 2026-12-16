import unittest

from app.p4_33_nepse_distributed_source_policy import (
    DEFAULT_PROVIDERS,
    classify_source_record,
)


class DistributedSourcePolicyTests(unittest.TestCase):
    def classify(self, **overrides):
        values = {
            "provider_id": "sharehub",
            "captured_at": "2026-11-28T10:00:00+05:45",
            "published_at": "2026-11-28T09:00:00+05:45",
            "raw_sha256": "a" * 64,
            "symbol": "BENH",
            "session_date": "2026-11-20",
            "fields_present": ["open", "high", "low", "close", "volume"],
            "expected_fields": ["open", "high", "low", "close", "volume"],
            "source_url": "https://sharehubnepal.com/history/BENH",
        }
        values.update(overrides)
        return classify_source_record(**values)

    def test_registered_distribution_is_research_only_pending_crosscheck(self):
        result = self.classify()
        self.assertEqual(result["status"], "TRUSTED_DISTRIBUTION_PENDING_CROSSCHECK")
        self.assertTrue(result["eligible_for_research"])
        self.assertFalse(result["eligible_for_production_signal"])
        self.assertEqual(result["publisher_id"], "sharehub-nepal")
        self.assertEqual(result["canonical_hosts"], ["sharehubnepal.com"])
        self.assertEqual(result["evidence_tier"], "unverified_secondary")

    def test_wrong_host_is_quarantined(self):
        result = self.classify(source_url="https://sharehubnepal.example/history/BENH")
        self.assertEqual(result["status"], "QUARANTINED")
        self.assertIn("provider_host_mismatch", result["errors"])

    def test_unknown_provider_is_quarantined(self):
        result = self.classify(provider_id="unknown")
        self.assertEqual(result["status"], "QUARANTINED")
        self.assertIn("provider_not_registered_or_disabled", result["errors"])

    def test_unverified_provider_domain_is_disabled(self):
        result = self.classify(
            provider_id="punji",
            source_url="https://unverified.example/BENH",
        )
        self.assertEqual(result["status"], "QUARANTINED")
        self.assertIn("provider_not_registered_or_disabled", result["errors"])
        self.assertIn("provider_canonical_host_unverified", result["errors"])

    def test_naive_capture_timestamp_is_quarantined(self):
        result = self.classify(captured_at="2026-11-28T10:00:00")
        self.assertEqual(result["status"], "QUARANTINED")
        self.assertIn("capture_timestamp_must_be_timezone_aware", result["errors"])

    def test_invalid_or_noncanonical_date_is_quarantined(self):
        result = self.classify(session_date="2026-11-20junk")
        self.assertEqual(result["status"], "QUARANTINED")
        self.assertIn("session_date_invalid", result["errors"])

    def test_same_upstream_lineage_cannot_corroborate(self):
        registry = {
            "sharehub": {
                **DEFAULT_PROVIDERS["sharehub"],
                "upstream_lineage_id": "feed-a",
                "upstream_lineage_verified": True,
            },
            "mirror": {
                **DEFAULT_PROVIDERS["sharehub"],
                "publisher_id": "mirror",
                "canonical_hosts": ["mirror.example"],
                "upstream_lineage_id": "feed-a",
                "upstream_lineage_verified": True,
            },
        }
        result = self.classify(
            independent_check_status="match",
            independent_check_provider_id="mirror",
            provider_registry=registry,
        )
        self.assertEqual(result["status"], "QUARANTINED")
        self.assertIn("independent_lineage_not_verified", result["errors"])

    def test_distinct_verified_lineage_may_be_corroborated_but_not_production(self):
        registry = {
            "sharehub": {
                **DEFAULT_PROVIDERS["sharehub"],
                "upstream_lineage_id": "feed-a",
                "upstream_lineage_verified": True,
            },
            "independent": {
                **DEFAULT_PROVIDERS["sharesansar"],
                "upstream_lineage_id": "feed-b",
                "upstream_lineage_verified": True,
            },
        }
        result = self.classify(
            independent_check_status="match",
            independent_check_provider_id="independent",
            provider_registry=registry,
        )
        self.assertEqual(result["status"], "CORROBORATED")
        self.assertTrue(result["eligible_for_research"])
        self.assertFalse(result["eligible_for_production_signal"])

    def test_future_publication_timestamp_is_quarantined(self):
        result = self.classify(
            published_at="2026-11-28T11:00:00+05:45",
        )
        self.assertEqual(result["status"], "QUARANTINED")
        self.assertIn("published_after_capture", result["errors"])


if __name__ == "__main__":
    unittest.main()
