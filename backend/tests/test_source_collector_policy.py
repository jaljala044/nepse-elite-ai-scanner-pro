import os
import unittest
from unittest.mock import patch

from app.source_collector import (
    collect_configured_provider, collect_public_archives,
    collect_sharesansar_public_chart_archive,
)


class NoNetworkClient:
    def get(self, *args, **kwargs):
        raise AssertionError("network must not be called in configuration-gate tests")


class SourceCollectorPolicyTests(unittest.TestCase):
    def test_missing_provider_endpoint_is_blocked_access(self):
        with patch.dict(os.environ, {}, clear=True):
            result = collect_configured_provider(
                NoNetworkClient(), "sharehub", "chart",
                equities=[{"symbol": "AAA", "security_id": "1"}])
        self.assertEqual(result[0]["status"], "BLOCKED_ACCESS")

    def test_daily_floorsheet_template_requires_verified_session_calendar(self):
        with patch.dict(os.environ, {
            "SHAREHUB_FLOORSHEET_URL_TEMPLATE":
                "https://provider.example/floorsheet/{date}"
        }, clear=True):
            result = collect_configured_provider(
                NoNetworkClient(), "sharehub", "floorsheet",
                equities=[{"symbol": "AAA", "security_id": "1"}],
                session_dates=None)
        self.assertEqual(result[0]["status"], "BLOCKED_DEPENDENCY")
        self.assertIn("session_calendar", result[0]["error"])

    def test_per_equity_chart_template_requires_complete_equity_universe(self):
        with patch.dict(os.environ, {
            "CHUKUL_CHART_URL_TEMPLATE":
                "https://provider.example/chart/{symbol}?from={from}&to={to}"
        }, clear=True):
            result = collect_configured_provider(
                NoNetworkClient(), "chukul", "chart", equities=None)
        self.assertEqual(result[0]["status"], "BLOCKED_DEPENDENCY")
        self.assertIn("equity_universe", result[0]["error"])


    def test_sharesansar_archive_is_blocked_without_written_rights(self):
        with patch.dict(os.environ, {}, clear=True):
            result = collect_public_archives(NoNetworkClient(), {"sharesansar_archive"})
        self.assertEqual(len(result), 3)
        self.assertTrue(all(item["status"] == "BLOCKED_RIGHTS" for item in result))

    def test_sharesansar_chart_archive_is_blocked_before_network(self):
        with patch.dict(os.environ, {}, clear=True):
            result = collect_sharesansar_public_chart_archive(
                NoNetworkClient(), [{"symbol": "AAA", "security_id": "1"}])
        self.assertEqual(result[0]["status"], "BLOCKED_RIGHTS")

    def test_configured_sharesansar_endpoint_is_blocked_even_when_url_exists(self):
        with patch.dict(os.environ, {
            "SHARESANSAR_CHART_URL_TEMPLATE": "https://provider.example/chart/{symbol}"
        }, clear=True):
            result = collect_configured_provider(
                NoNetworkClient(), "sharesansar", "chart",
                equities=[{"symbol": "AAA", "security_id": "1"}])
        self.assertEqual(result[0]["status"], "BLOCKED_RIGHTS")

    def test_sharesansar_rights_requires_all_scopes_and_evidence(self):
        approved_but_incomplete = {
            "SHARESANSAR_DATA_RIGHTS_STATUS": "approved",
            "SHARESANSAR_STORAGE_ALLOWED": "true",
            "SHARESANSAR_PROCESSING_ALLOWED": "true",
            "SHARESANSAR_DATA_RIGHTS_EVIDENCE_ID": "PERMISSION-1",
        }
        with patch.dict(os.environ, approved_but_incomplete, clear=True):
            result = collect_sharesansar_public_chart_archive(
                NoNetworkClient(), [{"symbol": "AAA", "security_id": "1"}])
        self.assertEqual(result[0]["status"], "BLOCKED_RIGHTS")

    def test_unsupported_template_placeholder_fails_closed(self):
        with patch.dict(os.environ, {
            "NEPSEALPHA_CHART_URL_TEMPLATE":
                "https://provider.example/chart/{symbol}?token={unknown}"
        }, clear=True):
            result = collect_configured_provider(
                NoNetworkClient(), "nepsealpha", "chart",
                equities=[{"symbol": "AAA", "security_id": "1"}])
        self.assertEqual(result[0]["status"], "BLOCKED_ACCESS")
        self.assertIn("unsupported_url_template_placeholder", result[0]["error"])


if __name__ == "__main__":
    unittest.main()
