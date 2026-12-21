import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from app import research_trust as trust


class OperatorScopeCeilingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.repo_root = base / "checkout"
        self.repo_root.mkdir()
        self.keyring = base / "operator-keys.json"
        self.key = bytes.fromhex("71" * 32)
        self.key_id = "operator-test"
        self.now = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)

    def tearDown(self):
        self.tmp.cleanup()

    def write_keyring(self, scopes):
        self.keyring.write_text(json.dumps({"keys": [{
            "key_id": self.key_id, "key_hex": self.key.hex(),
            "usage": "operator", "scopes": scopes}]}))

    def verify(self, token):
        return trust.verify_operator_token(
            "Bearer " + token, required_scope="read:status",
            keyring_path=str(self.keyring), repo_root=self.repo_root,
            now=self.now)

    def test_wildcard_token_scope_exceeds_narrow_key_ceiling(self):
        self.write_keyring(["read:status"])
        token = trust.issue_operator_token(
            self.key, self.key_id, ["*"], now=self.now)
        result = self.verify(token)
        self.assertFalse(result["ok"])
        self.assertIn("scope_exceeds_key", result["reasons"])

    def test_key_with_wildcard_ceiling_can_mint_wildcard_token(self):
        self.write_keyring(["*"])
        token = trust.issue_operator_token(
            self.key, self.key_id, ["*"], now=self.now)
        result = self.verify(token)
        self.assertTrue(result["ok"], result["reasons"])


if __name__ == "__main__":
    unittest.main()
