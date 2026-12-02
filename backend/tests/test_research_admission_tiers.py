import unittest
from dataclasses import replace
from app.research_admission_tiers import Assessment, Evidence, Tier, classify

BASE = Evidence(provenance=True, research_rights=True, valid_ohlcv=True,
                conflict_free=True, unique_key=True, available_at_cutoff=True)


class TierTests(unittest.TestCase):
    def test_missing_evidence(self):
        self.assertEqual(classify(Evidence()).tier, Tier.D)

    def test_exploratory(self):
        self.assertEqual(classify(BASE).tier, Tier.C)

    def test_corroborated(self):
        e = replace(BASE, project_open=True, current_identity=True,
                    independent_corroboration=True)
        self.assertEqual(classify(e).tier, Tier.B)

    def test_verified_no_promotion(self):
        e = replace(BASE, project_open=True, current_identity=True,
                    independent_corroboration=True, verified_open=True,
                    effective_lifecycle=True, official_fields=True,
                    independent_review=True)
        self.assertEqual(classify(e), Assessment(Tier.A, ()))

    def test_hard_gates(self):
        for key in ("provenance", "research_rights", "valid_ohlcv",
                    "conflict_free", "unique_key", "available_at_cutoff"):
            with self.subTest(key=key):
                self.assertEqual(classify(replace(BASE, **{key: False})).tier, Tier.D)
        self.assertEqual(classify(replace(BASE, explicit_closure=True)).tier, Tier.D)
