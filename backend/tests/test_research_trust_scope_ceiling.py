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

    def test_non_ascii_token_body_is_rejected_without_raising(self):
        self.write_keyring(["read:status"])
        token = trust.issue_operator_token(
            self.key, self.key_id, ["read:status"], now=self.now)
        kid, _body, sig = token.split(".")
        result = self.verify(f"{kid}.é.{sig}")
        self.assertFalse(result["ok"])
        self.assertIn("malformed_token_encoding", result["reasons"])

    def test_invalid_utf8_keyring_is_reported_unreadable(self):
        self.keyring.write_bytes(b"\\xff\\xfe")
        entries, error = trust._load_operator_keys(
            str(self.keyring), self.repo_root)
        self.assertEqual(entries, {})
        self.assertEqual(error, "keyring_unreadable")

    def test_absolute_symlink_alias_prefix_is_rejected(self):
        self.write_keyring(["read:status"])
        bundle_root = self.repo_root / "bundles"
        bundle_root.mkdir()
        target = bundle_root / "manifest.json"
        target.write_text("{}")
        alias = self.repo_root / "alias"
        alias.symlink_to(bundle_root, target_is_directory=True)
        resolved, reason = trust.resolve_confined_bundle_path(
            alias / "manifest.json",
            env={trust.BUNDLE_ROOT_ENV: str(bundle_root)})
        self.assertIsNone(resolved)
        self.assertEqual(reason, "bundle_path_escape")

    def test_key_with_wildcard_ceiling_can_mint_wildcard_token(self):
        self.write_keyring(["*"])
        token = trust.issue_operator_token(
            self.key, self.key_id, ["*"], now=self.now)
        result = self.verify(token)
        self.assertTrue(result["ok"], result["reasons"])


if __name__ == "__main__":
    unittest.main()
