import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.source_collector import collect_configured_provider, collect_public_archives, collect_sharesansar_public_chart_archive


class FakeResponse:
    content = b'{"ok": true}'
    headers = {"content-type": "application/json"}
    def raise_for_status(self): return None


class RecordingClient:
    def __init__(self): self.urls = []
    def get(self, url, **kwargs): self.urls.append(url); return FakeResponse()


class SourceCollectorPolicyTests(unittest.TestCase):
    def _manifest(self, directory, provider, **overrides):
        grant = {"status": "approved", "automated_access": True, "raw_retention": True,
                 "processing": True, "evidence_id": "PERMISSION-001",
                 "evidence_uri": "https://provider.example/permission"}
        grant.update(overrides)
        path = Path(directory) / "rights.json"
        path.write_text(json.dumps({"schema": "nepse_provider_rights.v1", "providers": {provider: grant}}), encoding="utf-8")
        return str(path)

    def test_sharesansar_public_archive_blocks_before_http_and_write(self):
        client = RecordingClient()
        with patch.dict(os.environ, {}, clear=True), patch("app.source_collector._save") as save:
            result = collect_public_archives(client, {"sharesansar_archive"})
        self.assertEqual(client.urls, [])
        save.assert_not_called()
        self.assertEqual(len(result), 3)
        self.assertTrue(all(x["status"] == "BLOCKED_RIGHTS" for x in result))

    def test_sharesansar_chart_archive_blocks_before_http_and_write(self):
        client = RecordingClient()
        with patch.dict(os.environ, {}, clear=True), patch("app.source_collector._save") as save:
            result = collect_sharesansar_public_chart_archive(client, [{"symbol": "AAA", "security_id": "1"}])
        self.assertEqual(client.urls, [])
        save.assert_not_called()
        self.assertEqual(result[0]["status"], "BLOCKED_RIGHTS")

    def test_configured_provider_blocks_before_http_and_write_without_artifact(self):
        client = RecordingClient()
        with patch.dict(os.environ, {"SHARESANSAR_CHART_URL_TEMPLATE": "https://provider.example/chart/{symbol}"}, clear=True), patch("app.source_collector._save") as save:
            result = collect_configured_provider(client, "sharesansar", "chart", equities=[{"symbol": "AAA", "security_id": "1"}])
        self.assertEqual(client.urls, [])
        save.assert_not_called()
        self.assertEqual(result[0]["status"], "BLOCKED_RIGHTS")

    def test_every_configured_provider_requires_rights_artifact(self):
        client = RecordingClient()
        with patch.dict(os.environ, {"CHUKUL_CHART_URL_TEMPLATE": "https://provider.example/chart/{symbol}"}, clear=True):
            result = collect_configured_provider(client, "chukul", "chart", equities=[{"symbol": "AAA", "security_id": "1"}])
        self.assertEqual(client.urls, [])
        self.assertEqual(result[0]["status"], "BLOCKED_RIGHTS")

    def test_valid_artifact_allows_capture_and_records_evidence(self):
        client = RecordingClient()
        with TemporaryDirectory() as tmp:
            manifest = self._manifest(tmp, "chukul")
            with patch.dict(os.environ, {"NEPSE_PROVIDER_RIGHTS_MANIFEST": manifest,
                    "CHUKUL_CHART_URL_TEMPLATE": "https://provider.example/chart/{symbol}"}, clear=True), patch(
                    "app.source_collector._save", return_value={"sha256": "a" * 64}):
                result = collect_configured_provider(client, "chukul", "chart", equities=[{"symbol": "AAA", "security_id": "1"}])
        self.assertEqual(len(client.urls), 1)
        self.assertEqual(result[0]["rights_evidence_id"], "PERMISSION-001")

    def test_incomplete_artifact_does_not_authorize_collection(self):
        client = RecordingClient()
        with TemporaryDirectory() as tmp:
            manifest = self._manifest(tmp, "chukul", raw_retention=False)
            with patch.dict(os.environ, {"NEPSE_PROVIDER_RIGHTS_MANIFEST": manifest,
                    "CHUKUL_CHART_URL_TEMPLATE": "https://provider.example/chart/{symbol}"}, clear=True):
                result = collect_configured_provider(client, "chukul", "chart", equities=[{"symbol": "AAA", "security_id": "1"}])
        self.assertEqual(client.urls, [])
        self.assertEqual(result[0]["status"], "BLOCKED_RIGHTS")

    def test_provider_calendar_dependency_still_applies_after_rights(self):
        client = RecordingClient()
        with TemporaryDirectory() as tmp:
            manifest = self._manifest(tmp, "sharehub")
            with patch.dict(os.environ, {"NEPSE_PROVIDER_RIGHTS_MANIFEST": manifest,
                    "SHAREHUB_FLOORSHEET_URL_TEMPLATE": "https://provider.example/floorsheet/{date}"}, clear=True):
                result = collect_configured_provider(client, "sharehub", "floorsheet", session_dates=None)
        self.assertEqual(result[0]["status"], "BLOCKED_DEPENDENCY")
        self.assertEqual(client.urls, [])

    def test_missing_endpoint_is_blocked_access_after_rights(self):
        client = RecordingClient()
        with TemporaryDirectory() as tmp:
            manifest = self._manifest(tmp, "sharehub")
            with patch.dict(os.environ, {"NEPSE_PROVIDER_RIGHTS_MANIFEST": manifest}, clear=True):
                result = collect_configured_provider(client, "sharehub", "chart",
                                                     equities=[{"symbol": "AAA", "security_id": "1"}])
        self.assertEqual(result[0]["status"], "BLOCKED_ACCESS")
        self.assertEqual(client.urls, [])

    def test_per_equity_chart_template_requires_complete_equity_universe(self):
        client = RecordingClient()
        with TemporaryDirectory() as tmp:
            manifest = self._manifest(tmp, "chukul")
            with patch.dict(os.environ, {"NEPSE_PROVIDER_RIGHTS_MANIFEST": manifest,
                    "CHUKUL_CHART_URL_TEMPLATE": "https://provider.example/chart/{symbol}?from={from}&to={to}"}, clear=True):
                result = collect_configured_provider(client, "chukul", "chart", equities=None)
        self.assertEqual(result[0]["status"], "BLOCKED_DEPENDENCY")
        self.assertIn("equity_universe", result[0]["error"])
        self.assertEqual(client.urls, [])

    def test_unsupported_template_placeholder_fails_closed_after_rights(self):
        client = RecordingClient()
        with TemporaryDirectory() as tmp:
            manifest = self._manifest(tmp, "nepsealpha")
            with patch.dict(os.environ, {"NEPSE_PROVIDER_RIGHTS_MANIFEST": manifest,
                    "NEPSEALPHA_CHART_URL_TEMPLATE": "https://provider.example/chart/{symbol}?token={unknown}"}, clear=True):
                result = collect_configured_provider(client, "nepsealpha", "chart",
                                                     equities=[{"symbol": "AAA", "security_id": "1"}])
        self.assertEqual(result[0]["status"], "BLOCKED_ACCESS")
        self.assertIn("unsupported_url_template_placeholder", result[0]["error"])
        self.assertEqual(client.urls, [])


if __name__ == "__main__":
    unittest.main()
