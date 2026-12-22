import os
import unittest
from unittest.mock import patch

from app.source_collector import (
    collect_configured_provider, collect_public_archives,
    collect_sharesansar_public_chart_archive,
)


class FakeResponse:
    content = b'{"ok": true}'
    headers = {"content-type": "application/json"}

    def raise_for_status(self):
        return None


class RecordingClient:
    def __init__(self):
        self.urls = []

    def get(self, url, **kwargs):
        self.urls.append(url)
        return FakeResponse()


class SourceCollectorPolicyTests(unittest.TestCase):
    def test_missing_provider_endpoint_is_blocked_access(self):
        with patch.dict(os.environ, {}, clear=True):
            result = collect_configured_provider(
                RecordingClient(), "sharehub", "chart",
                equities=[{"symbol": "AAA", "security_id": "1"}])
        self.assertEqual(result[0]["status"], "BLOCKED_ACCESS")

    def test_daily_floorsheet_template_requires_verified_session_calendar(self):
        with patch.dict(os.environ, {
            "SHAREHUB_FLOORSHEET_URL_TEMPLATE":
                "https://provider.example/floorsheet/{date}"
        }, clear=True):
            result = collect_configured_provider(
                RecordingClient(), "sharehub", "floorsheet",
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
                RecordingClient(), "chukul", "chart", equities=None)
        self.assertEqual(result[0]["status"], "BLOCKED_DEPENDENCY")
        self.assertIn("equity_universe", result[0]["error"])

    def test_public_sharesansar_archive_is_blocked_before_network_or_storage(self):
        client = RecordingClient()
        with patch.dict(os.environ, {}, clear=True), patch(
            "app.source_collector._save") as save:
            result = collect_public_archives(client, {"sharesansar_archive"})
        self.assertEqual(client.urls, [])
        save.assert_not_called()
        self.assertEqual(result[0]["status"], "BLOCKED_RIGHTS")
        self.assertEqual(result[0]["rights_state"], "unknown")

    def test_sharesansar_chart_archive_is_blocked_before_network_or_storage(self):
        client = RecordingClient()
        with patch.dict(os.environ, {}, clear=True), patch(
            "app.source_collector._save") as save:
            result = collect_sharesansar_public_chart_archive(
                client, [{"symbol": "AAA", "security_id": "1"}])
        self.assertEqual(client.urls, [])
        save.assert_not_called()
        self.assertEqual(result[0]["status"], "BLOCKED_RIGHTS")
        self.assertEqual(result[0]["rights_state"], "unknown")

    def test_configured_sharesansar_endpoint_is_blocked_before_network_or_storage(self):
        client = RecordingClient()
        with patch.dict(os.environ, {
            "SHARESANSAR_CHART_URL_TEMPLATE": "https://provider.example/chart/{symbol}"
        }, clear=True), patch(
            "app.source_collector._save") as save:
            result = collect_configured_provider(
                client, "sharesansar", "chart",
                equities=[{"symbol": "AAA", "security_id": "1"}])
        self.assertEqual(client.urls, [])
        save.assert_not_called()
        self.assertEqual(result[0]["status"], "BLOCKED_RIGHTS")
        self.assertEqual(result[0]["rights_state"], "unknown")

    def test_unsupported_template_placeholder_fails_closed(self):
        with patch.dict(os.environ, {
            "NEPSEALPHA_CHART_URL_TEMPLATE":
                "https://provider.example/chart/{symbol}?token={unknown}"
        }, clear=True):
            result = collect_configured_provider(
                RecordingClient(), "nepsealpha", "chart",
                equities=[{"symbol": "AAA", "security_id": "1"}])
        self.assertEqual(result[0]["status"], "BLOCKED_ACCESS")
        self.assertIn("unsupported_url_template_placeholder", result[0]["error"])


if __name__ == "__main__":
    unittest.main()
