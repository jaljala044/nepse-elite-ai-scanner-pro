import unittest
from audit_issue632_transcripts import audit, check_citation


class TranscriptAuditTests(unittest.TestCase):
    def test_preserved_corpus(self):
        result = audit()
        self.assertEqual(result["recorded_attempts"], 12)
        self.assertEqual(result["completed_cases"], 8)
        self.assertEqual(result["emitted_citations"], 48)
        self.assertEqual(result["verified_citations"], 48)
        self.assertEqual(result["citation_grounding_cases"], 5)
        self.assertEqual(result["zero_citation_cases"], 3)
        self.assertEqual(result["production_qualification"], "NOT_QUALIFIED")

    def test_field_identity_not_global_number_matching(self):
        context = {"chart": {"latest_close": 720}, "broker": {"id": "BROKER_22"}}
        for field, value, source in [
            ("chart.target", "720", "chart"),
            ("chart.win_probability", "22", "chart"),
            ("chart.latest_close", "720", "broker"),
        ]:
            self.assertFalse(check_citation(dict(field=field, value=value, source=source), context))
        self.assertTrue(check_citation(dict(field="chart.latest_close", value="720", source="chart"), context))


if __name__ == "__main__":
    unittest.main()
