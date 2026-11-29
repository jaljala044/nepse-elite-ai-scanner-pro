import unittest
from app.research_evidence_adapter import verify_capture
from app.research_manifest_evidence import evidence_for_bar

RAW = b"raw-bytes"
import hashlib
DIGEST = hashlib.sha256(RAW).hexdigest()
CAP = verify_capture(RAW, DIGEST, len(RAW),
                     "2026-11-28T00:00:00+00:00",
                     "2026-11-28T01:00:00+00:00",
                     "2026-11-29T00:00:00+00:00")
BAR = dict(symbol="HRL", date="2026-11-19", open="483", high="490",
           low="480", close="485", volume="10")
LIFE = [{"effective_from": "2020-01-01", "effective_to": "",
         "review_status": "VERIFIED"}]


class EvidenceForBarTests(unittest.TestCase):
    def test_full_evidence_reaches_tier_a_shape(self):
        e = evidence_for_bar(BAR, capture=CAP, session_status="verified_open",
                             current_identity=True, lifecycle_intervals=LIFE,
                             unique_key=True, corroborated=True,
                             official_fields=True, independent_review=True,
                             research_rights=True)
        self.assertTrue(all([e.provenance, e.research_rights, e.valid_ohlcv,
                             e.conflict_free, e.unique_key,
                             e.available_at_cutoff, e.verified_open,
                             e.current_identity, e.effective_lifecycle,
                             e.independent_corroboration, e.official_fields,
                             e.independent_review]))

    def test_defaults_fail_closed(self):
        e = evidence_for_bar(BAR)
        self.assertFalse(e.provenance)
        self.assertFalse(e.available_at_cutoff)
        self.assertFalse(e.research_rights)
        self.assertFalse(e.independent_review)
        self.assertFalse(e.effective_lifecycle)

    def test_conflict_and_bad_capture(self):
        bad = verify_capture(RAW, "0" * 64, len(RAW),
                             "2026-11-28T00:00:00+00:00",
                             "2026-11-28T01:00:00+00:00",
                             "2026-11-29T00:00:00+00:00")
        e = evidence_for_bar(BAR, capture=bad, session_status="verified_closed",
                             conflicts={("HRL", "2026-11-19")})
        self.assertFalse(e.provenance)
        self.assertTrue(e.available_at_cutoff)  # causal timestamps still valid
        self.assertTrue(e.explicit_closure)
        self.assertFalse(e.conflict_free)

    def test_invalid_inputs_rejected(self):
        with self.assertRaises(ValueError):
            evidence_for_bar(dict(BAR, date="2026-13-01"))
        with self.assertRaises(ValueError):
            evidence_for_bar(BAR, conflicts={("HRL", "not-a-date")})


if __name__ == "__main__":
    unittest.main()
