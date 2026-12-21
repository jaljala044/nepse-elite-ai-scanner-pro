"""Regression coverage for the exact generation-bound NABIL staging route."""
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
import qualify_nabil_staging_auth as probe


class NabilProbeRouteTests(unittest.TestCase):
    def test_daily_chart_path_binds_cutoff_generation_and_release(self):
        with patch.dict(os.environ, {
            "NEPSE_STAGING_GENERATION_ID": "generation-2026-12-16",
            "NEPSE_STAGING_RELEASE_ID": "release-2026-12-16",
        }):
            paths = probe.route_paths("2026-12-16T00:00:00Z")
        parsed = urlsplit(paths["daily_chart"])
        self.assertEqual(parsed.path, "/v1/research/historical/NABIL")
        query = parse_qs(parsed.query)
        self.assertEqual(query["decision_cutoff"], ["2026-12-16T00:00:00Z"])
        self.assertEqual(query["generation_id"], ["generation-2026-12-16"])
        self.assertEqual(query["release_id"], ["release-2026-12-16"])

    def test_empty_generation_and_release_values_use_fail_closed_defaults(self):
        with patch.dict(os.environ, {
            "NEPSE_STAGING_GENERATION_ID": "",
            "NEPSE_STAGING_RELEASE_ID": "",
        }):
            query = parse_qs(urlsplit(
                probe.route_paths("2026-12-16T00:00:00Z")["daily_chart"]).query)
        self.assertEqual(query["generation_id"], ["probe-generation"])
        self.assertEqual(query["release_id"], ["probe-release"])

    def test_daily_chart_uses_nonempty_fail_closed_identity_defaults(self):
        with patch.dict(os.environ, {}, clear=True):
            query = parse_qs(urlsplit(probe.route_paths("2026-12-16T00:00:00Z")["daily_chart"]).query)
        self.assertEqual(query["generation_id"], ["probe-generation"])
        self.assertEqual(query["release_id"], ["probe-release"])


if __name__ == "__main__":
    unittest.main()
