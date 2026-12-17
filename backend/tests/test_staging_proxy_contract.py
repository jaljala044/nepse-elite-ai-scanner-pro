"""Regression checks for route-scoped staging identity and research grants."""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


class StagingProxyContractTests(unittest.TestCase):
    def test_broker_and_horizon_routes_have_distinct_basic_auth_grants(self):
        caddy = (ROOT / "deploy/staging/Caddyfile.example").read_text()
        self.assertIn("basic_auth {", caddy)
        self.assertIn("handle @broker_research {", caddy)
        self.assertIn("handle @horizon_screen {", caddy)
        for route in (
            "/v1/research/scoped-history",
            "/v1/research/broker-dashboard",
            "/v1/research/broker-patterns",
            "/v1/research/sector-confluence",
            "/v1/broker/summary/*",
            "/v1/volume-profile/*",
        ):
            self.assertIn(route, caddy)

        broker_start = caddy.index("handle @broker_research {")
        horizon_start = caddy.index("handle @horizon_screen {")
        catchall_start = caddy.index("\n\thandle {", horizon_start)
        broker = caddy[broker_start:horizon_start]
        horizon = caddy[horizon_start:catchall_start]
        catchall = caddy[catchall_start:]

        self.assertIn("NEPSE_BROKER_STAGING_USER", broker)
        self.assertIn("NEPSE_BROKER_STAGING_PASSWORD_HASH", broker)
        self.assertIn("NEPSE_BROKER_STAGING_SUBJECT", broker)
        self.assertNotIn("NEPSE_STAGING_USER", broker)
        self.assertIn("NEPSE_STAGING_USER", horizon)
        self.assertIn(
            'header_up Authorization "Bearer {$NEPSE_BROKER_RESEARCH_TOKEN}"',
            broker,
        )
        self.assertIn(
            'header_up Authorization "Bearer {$NEPSE_BROKER_RESEARCH_TOKEN}"',
            horizon,
        )
        self.assertNotIn("header_up Authorization", catchall)
        self.assertIn("header_up X-Nepse-Proxy-Secret {$NEPSE_PROXY_SECRET}", broker)
        self.assertIn("header_up X-Nepse-Proxy-Secret {$NEPSE_PROXY_SECRET}", horizon)

    def test_staging_template_and_guide_provision_separate_server_side_credentials(self):
        env = (ROOT / "deploy/staging/env.staging.example").read_text()
        compose = (ROOT / "deploy/staging/compose.staging.yaml").read_text()
        guide = (ROOT / "docs/STAGING_DEPLOYMENT_GUIDE.md").read_text()
        self.assertIn("NEPSE_BROKER_RESEARCH_TOKEN=CHANGE_ME_", env)
        self.assertIn("NEPSE_BROKER_STAGING_USER", env)
        self.assertIn("NEPSE_BROKER_STAGING_PASSWORD_HASH", env)
        self.assertIn("NEPSE_BROKER_STAGING_SUBJECT", env)
        self.assertIn("NEPSE_STAGING_USER", env)
        self.assertIn("env_file:", compose)
        self.assertIn(".env.staging", compose)
        self.assertIn("NEPSE_BROKER_RESEARCH_TOKEN", guide)
        self.assertIn("Browser clients must not receive", guide)
        self.assertIn("NEPSE_BROKER_RESEARCH_TOKEN", guide)
        self.assertIn("NEPSE_BROKER_STAGING_USER", guide)


if __name__ == "__main__":
    unittest.main()
