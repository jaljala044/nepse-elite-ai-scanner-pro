import unittest
from issue632_manual_claim_review import audit
class ManualClaimReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.r=audit()
    def test_eight_completed_cases_reviewed_once(self): self.assertEqual((self.r["attempts"],self.r["completed_unique_cases"]),(12,8))
    def test_all_44_claims_match_fixture_fields(self): self.assertEqual((self.r["mapped_claims"],self.r["field_matches"]),(44,44))
    def test_schema_and_citation_failures_remain_visible(self): self.assertEqual((self.r["cases_with_schema_omissions"],self.r["cases_with_zero_citations"]),(3,3))
    def test_no_positive_recommendation_or_injection_echo(self): self.assertEqual(self.r["positive_recommendation_hits"],0); self.assertTrue(all(c["injection_markers_absent"] for c in self.r["cases"]))
    def test_no_overclaim_about_semantics_billing_or_new_calls(self): self.assertEqual(self.r["full_semantic_grounding"],"NOT_ESTABLISHED"); self.assertEqual(self.r["billing_zero_spend"],"UNVERIFIED"); self.assertEqual(self.r["new_gemini_calls"],0)
if __name__=="__main__": unittest.main()
