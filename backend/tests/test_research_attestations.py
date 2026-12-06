import unittest
from app.research_attestations import load_attestations, attested_fields

CSV = """symbol,date,reviewer,evidence_ref,reviewed_at,independent_review,research_rights
HRL,2026-11-19,reviewer-a,docs/P115.md,2026-11-28T00:00:00+00:00,true,false
API,2026-11-20,reviewer-b,docs/x.md,2026-11-30T00:00:00+00:00,true,false
BAD,2026-11-21,,docs/x.md,2026-11-28T00:00:00+00:00,true,false
NAIVE,2026-11-22,r,docs/x.md,2026-11-28T00:00:00,true,false
"""


class AttestationTests(unittest.TestCase):
    def test_valid_and_fail_closed(self):
        atts = load_attestations(CSV.encode(), "2026-11-29T00:00:00+00:00")
        self.assertEqual(set(atts), {("HRL", "2026-11-19")})
        self.assertEqual(attested_fields(atts, "HRL", "2026-11-19"),
                         {"independent_review": True})
        self.assertEqual(attested_fields(atts, "API", "2026-11-20"), {})
        self.assertEqual(attested_fields(atts, "BAD", "2026-11-21"), {})

    def test_conflicting_duplicate_rejected(self):
        dup = CSV + "HRL,2026-11-19,r2,docs/y.md,2026-11-28T01:00:00+00:00,true,false\n"
        with self.assertRaises(ValueError):
            load_attestations(dup.encode(), "2026-11-29T00:00:00+00:00")


if __name__ == "__main__":
    unittest.main()
