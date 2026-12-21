import csv
import io
import unittest
from scripts.validate_two_source_dispositions import violations, source_authorities

FIELDS = ["symbol", "trade_date", "disposition", "source_repository",
          "resolution_evidence", "exception_id", "exception_type"]


def row(disposition="resolved_with_user_authoritative_evidence",
        repos="jaljala044/nepse-history-starter|jaljala044/nepse-smc-data",
        authority="explicit_user_designation_as_final_and_authoritative"):
    return {"symbol": "X", "trade_date": "2025-01-01", "disposition": disposition,
            "source_repository": repos,
            "resolution_evidence": '{"authority": "%s"}' % authority,
            "exception_id": "e1", "exception_type": "cross_source_ohlcv_conflict"}


class TwoSourceGateTests(unittest.TestCase):
    def test_two_archives_pass(self):
        self.assertEqual(violations([row()]), [])

    def test_single_source_fails(self):
        r = row(repos="jaljala044/nepse-smc-data", authority="")
        self.assertEqual(len(violations([r])), 1)

    def test_quarantined_exempt(self):
        r = row(disposition="quarantined_unresolved", repos="only/repo", authority="")
        self.assertEqual(violations([r]), [])

    def test_authority_does_not_count_as_second_source(self):
        # An owner designation or NEPSE field-scope label is not a second
        # independent archive/evidence source.
        r = row(repos="jaljala044/nepse-smc-data",
                authority="captured_nepse_source_field_scoped")
        self.assertEqual(len(violations([r])), 1)

    def test_malformed_resolution_evidence_not_crash(self):
        r = row(repos="a/b|c/d", authority="")
        r["resolution_evidence"] = "not-json{"
        self.assertEqual(violations([r]), [])


if __name__ == "__main__":
    unittest.main()
