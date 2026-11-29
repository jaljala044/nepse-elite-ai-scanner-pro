import unittest
from hashlib import sha256
from app.research_evidence_adapter import verify_capture

RAW = b"sample"
DIGEST = sha256(RAW).hexdigest()
T = "2026-11-20T12:00:00Z"


class CaptureTests(unittest.TestCase):
    def test_integrity_is_not_permission(self):
        result = verify_capture(RAW, DIGEST, len(RAW), T, T, T)
        self.assertTrue(result.integrity_valid)
        self.assertTrue(result.causal)
        self.assertFalse(result.rights_verified)
        self.assertFalse(result.admission_allowed)

    def test_tampering(self):
        result = verify_capture(b"altered", DIGEST, len(RAW), T, T, T)
        self.assertFalse(result.integrity_valid)
        self.assertIn("hash_mismatch", result.reasons)

    def test_future_and_naive_timestamps(self):
        for available in ("2026-11-21T12:00:00Z", "2026-11-20T12:00:00"):
            with self.subTest(available=available):
                self.assertFalse(verify_capture(RAW, DIGEST, len(RAW), T,
                                                available, T).causal)

    def test_size_mismatch(self):
        self.assertFalse(verify_capture(RAW, DIGEST, 1, T, T, T).integrity_valid)
