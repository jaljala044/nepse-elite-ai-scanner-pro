"""Regression checks for the staging proxy's dual research-auth contract."""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


class StagingProxyContractTests(unittest.TestCase):
    def test_caddy_injects_identity_and_research_bearer_after_basic_auth(self):
        caddy = (ROOT / "deploy/staging/Caddyfile.example").read_text()
        self.assertIn("basic_auth {", caddy)
        self.assertIn("header_up X-Nepse-Proxy-Secret {$NEPSE_PROXY_SECRET}", caddy)
        self.assertIn("header_up X-Nepse-Subject {$NEPSE_STAGING_SUBJECT:staging-reviewer}", caddy)
        self.assertIn(
            'header_up Authorization "Bearer {$NEPSE_BROKER_RESEARCH_TOKEN}"',
            caddy,
        )

    def test_staging_template_and_guide_provision_same_server_side_token(self):
        env = (ROOT / "deploy/staging/env.staging.example").read_text()
        compose = (ROOT / "deploy/staging/compose.staging.yaml").read_text()
        guide = (ROOT / "docs/STAGING_DEPLOYMENT_GUIDE.md").read_text()
        self.assertIn("NEPSE_BROKER_RESEARCH_TOKEN=CHANGE_ME_", env)
        self.assertIn("env_file:", compose)
        self.assertIn(".env.staging", compose)
        self.assertIn("NEPSE_BROKER_RESEARCH_TOKEN", guide)
        self.assertIn("browser clients must not receive the token", guide)


if __name__ == "__main__":
    unittest.main()
