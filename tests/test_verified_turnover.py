import hashlib
import tempfile
import unittest
from pathlib import Path

from scripts.verified_turnover import VerifiedTurnover


class VerifiedTurnoverDigestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "turnover.csv"
        self.raw = (b"symbol,security_id,trade_date,turnover\n"
                    b"NABIL,SEC-1,2026-11-28,1234.50\n")
        self.path.write_bytes(self.raw)
        self.digest = hashlib.sha256(self.raw).hexdigest()

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_expected_digest_is_not_verified(self):
        with self.assertRaisesRegex(ValueError,
                                    "expected_sha256_required_or_malformed"):
            VerifiedTurnover(self.path)

    def test_malformed_expected_digest_is_not_verified(self):
        for value in ("", "abc", "g" * 64):
            with self.subTest(value=value):
                with self.assertRaisesRegex(
                        ValueError, "expected_sha256_required_or_malformed"):
                    VerifiedTurnover(self.path, value)

    def test_matching_independent_digest_verifies(self):
        reader = VerifiedTurnover(self.path, self.digest)
        self.assertEqual(reader.require("NABIL", "SEC-1", "2026-11-28"),
                         __import__("decimal").Decimal("1234.50"))

    def test_mismatched_digest_rejected(self):
        with self.assertRaisesRegex(ValueError, "sidecar_sha256_mismatch"):
            VerifiedTurnover(self.path, "0" * 64)


if __name__ == "__main__":
    unittest.main()
