"""Synthetic financial evidence security regressions; no source certification."""
import hashlib
import unittest
from datetime import datetime, timezone

from app.financial_report_evidence import build_fundamental_item
from app.fundamental_evidence import validate_fundamental_item

CUTOFF = datetime(2026, 1, 10, tzinfo=timezone.utc)


class FinancialEvidenceSecurityTests(unittest.TestCase):
    def artifact(self, **changes):
        payload = b"synthetic report"
        return dict({"source_url": "https://www.sebon.gov.np/report",
                     "payload_bytes": payload,
                     "sha256": hashlib.sha256(payload).hexdigest(),
                     "published_at": "2026-01-08T10:00:00Z",
                     "available_at": "2026-01-08T22:00:00Z",
                     "fetched_at": "2026-01-09T00:00:00Z",
                     "reporting_period": "FY2025",
                     "metrics": {"pe_ratio": "10"}}, **changes)

    def build(self, **changes):
        return build_fundamental_item(self.artifact(**changes),
                                      kind="valuation", cutoff=CUTOFF)

    def item(self):
        item, errors = self.build()
        self.assertEqual(errors, [])
        return item

    def test_caller_manifest_flag_cannot_elevate_trust(self):
        item, errors = self.build(manifest_verified=True)
        self.assertEqual(errors, [])
        self.assertEqual(item["trust_tier"], "caller_attested")

    def test_missing_payload_denied(self):
        item, errors = self.build(payload_bytes=None)
        self.assertIsNone(item)
        self.assertIn("payload_bytes_missing_or_invalid", errors)

    def test_empty_or_wrong_type_payload_denied(self):
        for value in (b"", "", [], {}, 123, True):
            with self.subTest(value=value):
                item, errors = self.build(payload_bytes=value)
                self.assertIsNone(item)
                self.assertIn("payload_bytes_missing_or_invalid", errors)

    def test_changed_payload_denied(self):
        item, errors = self.build(payload_bytes=b"modified")
        self.assertIsNone(item)
        self.assertIn("payload_sha256_mismatch", errors)

    def test_digest_trailing_newline_denied(self):
        item, errors = self.build(sha256=self.artifact()["sha256"] + "\n")
        self.assertIsNone(item)
        self.assertIn("payload_sha256_invalid", errors)

    def test_invalid_cutoffs_denied(self):
        for cutoff in (None, datetime(2026, 1, 10), "invalid",
                       "0001-01-01T00:00:00+01:00"):
            with self.subTest(cutoff=cutoff):
                self.assertIn("invalid_fundamental_cutoff",
                              validate_fundamental_item(self.item(), kind="valuation", cutoff=cutoff))

    def test_secondary_future_timestamp_denied(self):
        for field in ("published_at", "fetched_at"):
            item = self.item()
            item[field] = "2026-01-11T00:00:00Z"
            self.assertIn("valuation_published_after_cutoff",
                          validate_fundamental_item(item, kind="valuation", cutoff=CUTOFF))

    def test_malformed_secondary_timestamp_denied(self):
        item = self.item()
        item["published_at"] = "0001-01-01T00:00:00+01:00"
        self.assertIn("valuation_publication_timestamp_invalid",
                      validate_fundamental_item(item, kind="valuation", cutoff=CUTOFF))

    def test_recognized_multiple_requires_numeric_value(self):
        for value in (True, "NaN", "Infinity", "garbage"):
            item = self.item()
            item["metrics"] = {"pe_ratio": value, "unrelated_metric": 100}
            self.assertIn("valuation_metrics_missing_recognized_multiple",
                          validate_fundamental_item(item, kind="valuation", cutoff=CUTOFF))

    def test_digest_alias_conflict_denied(self):
        item = self.item()
        item["content_sha256"] = "0" * 64
        self.assertIn("valuation_payload_provenance_missing",
                      validate_fundamental_item(item, kind="valuation", cutoff=CUTOFF))

    def test_artifact_future_secondary_timestamps_denied(self):
        cases = (
            {
                "published_at": "2026-01-11T00:00:00Z",
                "available_at": "2026-01-11T00:05:00Z",
                "fetched_at": "2026-01-11T00:10:00Z",
            },
            {
                "available_at": "2026-01-11T00:00:00Z",
                "fetched_at": "2026-01-11T00:05:00Z",
            },
        )
        for changes in cases:
            with self.subTest(changes=changes):
                item, errors = self.build(**changes)
                self.assertIsNone(item)
                self.assertIn("valuation_published_after_cutoff", errors)

    def test_artifact_invalid_secondary_timestamps_denied(self):
        for value in (None, "invalid", "2026-01-09T00:00:00",
                      "0001-01-01T00:00:00+01:00"):
            with self.subTest(value=value):
                item, errors = self.build(published_at=value)
                self.assertIsNone(item)
                self.assertIn("acquisition_timestamp_invalid", errors)

    def test_artifact_preserves_explicit_availability_timestamp(self):
        item, errors = self.build(
            available_at="2026-01-09T12:00:00Z",
            published_at="2026-01-08T00:00:00Z",
            fetched_at="2026-01-09T12:30:00Z",
        )
        self.assertEqual(errors, [])
        self.assertEqual(item["available_at"], "2026-01-09T12:00:00+00:00")

    def test_required_source_timestamps_are_not_inferred_from_fetch_time(self):
        for field in ("published_at", "available_at", "fetched_at"):
            artifact = self.artifact()
            artifact.pop(field)
            item, errors = build_fundamental_item(
                artifact, kind="valuation", cutoff=CUTOFF
            )
            self.assertIsNone(item)
            self.assertIn("acquisition_timestamp_missing", errors)

    def test_availability_timeline_must_be_ordered(self):
        cases = (
            ({"available_at": "2026-01-08T09:00:00Z"}, "availability_before_publication"),
            ({"fetched_at": "2026-01-08T21:00:00Z"}, "fetched_before_availability"),
        )
        for changes, expected in cases:
            with self.subTest(expected=expected):
                item, errors = self.build(**changes)
                self.assertIsNone(item)
                self.assertIn(expected, errors)

    def test_consumer_requires_all_point_in_time_timestamps(self):
        for field in ("published_at", "available_at", "fetched_at"):
            item = self.item()
            item.pop(field)
            self.assertIn(
                "valuation_required_timestamps_missing",
                validate_fundamental_item(item, kind="valuation", cutoff=CUTOFF),
            )

    def test_consumer_rejects_invalid_timestamp_order(self):
        item = self.item()
        item["available_at"] = "2026-01-08T09:00:00Z"
        self.assertIn(
            "valuation_availability_timeline_invalid",
            validate_fundamental_item(item, kind="valuation", cutoff=CUTOFF),
        )

    def test_artifact_conflicting_digest_alias_denied(self):
        item, errors = self.build(payload_sha256="0" * 64)
        self.assertIsNone(item)
        self.assertIn("payload_sha256_conflict", errors)

    def test_artifact_insecure_or_credentialed_url_denied(self):
        for url in ("http://www.sebon.gov.np/report",
                    "https://user:password@www.sebon.gov.np/report"):
            with self.subTest(url=url):
                item, errors = self.build(source_url=url)
                self.assertIsNone(item)
                self.assertIn("source_url_invalid", errors)

    def test_unlisted_issuer_and_republisher_hosts_remain_caller_attested(self):
        for host in ("https://issuer.example/annual-report",
                     "https://merolagani.com/CompanyReports.aspx",
                     "https://www.sebon.gov.np.example.invalid/report"):
            with self.subTest(host=host):
                item, errors = self.build(source_url=host)
                self.assertEqual(errors, [])
                self.assertEqual(item["trust_tier"], "caller_attested")

    def test_artifact_unknown_kind_denied(self):
        item, errors = build_fundamental_item(self.artifact(), kind="unknown", cutoff=CUTOFF)
        self.assertIsNone(item)
        self.assertIn("unsupported_fundamental_kind", errors)
