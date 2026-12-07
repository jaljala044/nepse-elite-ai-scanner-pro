import unittest
from app.pit_evidence_candidates import digest
from unittest.mock import patch
from app.pit_certification_boundary import enforce_certification
from app import canonical_history_consumer as consumer

class TrustBoundaryTests(unittest.TestCase):
    def test_registry_missing(self):
        with patch("app.pit_certification_boundary._active_registry",side_effect=ValueError("missing_trust_registry")):
            result=enforce_certification({"admission_allowed":True,"reasons":[]})
        self.assertFalse(result["admission_allowed"])
        self.assertIn("missing_trust_registry",result["reasons"])
    def test_registry_revoked(self):
        with patch("app.pit_certification_boundary._active_registry",side_effect=ValueError("registry_revoked")):
            result=enforce_certification({"admission_allowed":True,"reasons":[]})
        self.assertFalse(result["admission_allowed"])
        self.assertIn("registry_revoked",result["reasons"])
    def test_review_only_no_admission(self):
        with patch("app.pit_certification_boundary._active_registry",return_value=(b"{}",digest(b"{}"),2,({},"b"*64,"c"*64))):
            result=enforce_certification({"admission_allowed":True,"reasons":[]})
        self.assertFalse(result["admission_allowed"])
        self.assertEqual(result["pit_trust"]["active_registry_sha256"],digest(b"{}"))
        self.assertEqual(result["admitted_records"],0)
    def test_rotation_not_cached(self):
        with patch("app.pit_certification_boundary._active_registry",side_effect=[(b"{}",digest(b"{}"),1,({},"b"*64,"c"*64)),ValueError("registry_revoked")]):
            first=enforce_certification({"reasons":[]})
            second=enforce_certification({"reasons":[]})
        self.assertEqual(first["pit_trust"]["active_registry_version"],1)
        self.assertIn("registry_revoked",second["reasons"])
    def test_direct_loader_blocks(self):
        verdict=enforce_certification({"reasons":[]})
        with patch.object(consumer,"inspect_release_bundle",return_value=verdict):
            result=consumer.load_certified_ohlcv_bars("not-read.json",decision_cutoff="2024-01-01T00:00:00Z")
        self.assertEqual(result["status"],"BLOCKED")
        self.assertEqual(result["bars"],[])
