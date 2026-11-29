import unittest
from hashlib import sha256
from dataclasses import replace
from app.research_review_boundary import ProviderCapture, compare_candidate_bars, review_rights_document

T = "2026-11-20T12:00:00Z"
BAR = dict(symbol="API", date="2026-11-19", open="10", high="12", low="9", close="11", volume="100")


def capture(provider, lineage, raw):
    return ProviderCapture(provider, lineage, raw, sha256(raw).hexdigest(), len(raw), T, T)


class BoundaryTests(unittest.TestCase):
    def test_matching_claims_do_not_authorize_scanner(self):
        a, b = capture("a", "one", b"one"), capture("b", "two", b"two")
        result = compare_candidate_bars(a, b, BAR, BAR, T)
        self.assertTrue(result["review_candidate"])
        for key in ("independent_corroboration_verified", "rights_verified",
                    "scanner_admission", "production_admission"):
            self.assertFalse(result[key])

    def test_same_lineage_or_mismatch(self):
        a, b = capture("a", "one", b"one"), capture("b", "two", b"two")
        self.assertFalse(compare_candidate_bars(a, replace(b, lineage="ONE"), BAR, BAR, T)["review_candidate"])
        self.assertFalse(compare_candidate_bars(a, b, BAR, dict(BAR, close="12"), T)["review_candidate"])

    def test_rights_document_is_not_permission(self):
        raw = b"document"
        result = review_rights_document(raw, sha256(raw).hexdigest())
        self.assertTrue(result["document_integrity"])
        self.assertFalse(result["rights_verified"])
        self.assertFalse(result["admission_allowed"])


class ConsensusKeysTests(unittest.TestCase):
    def test_consensus_review_keys(self):
        from app.research_review_boundary import consensus_review_keys
        csv_bytes = (b"symbol,date,chukul_all_ohlc_match,sharesansar_all_ohlc_match\n"
                     b"HRL,2026-11-19,false,true\n"
                     b"API,2026-11-20,true,false\n"
                     b"BAD,2026-11-21,false,false\n"
                     b",2026-11-22,true,true\n")
        self.assertEqual(consensus_review_keys(csv_bytes),
                         {("HRL", "2026-11-19"), ("API", "2026-11-20")})
