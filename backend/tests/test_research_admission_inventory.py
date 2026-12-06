import unittest
from app.research_admission_inventory import inventory, load_reference, valid_bar

EQUITIES = """symbol,security_id,instrument_type,status,observed_on
HRL,1,Equity,Active,2026-11-26
API,2,Equity,Active,2026-11-26
"""
CALENDAR = """date,status
2026-11-19,project_accepted_open
2026-11-20,project_accepted_open
2026-11-20,verified_closed
"""
BAR = dict(symbol="HRL", date="2026-11-19", open="483", high="490",
           low="480", close="485", volume="10")


class InventoryTests(unittest.TestCase):
    def test_reference_and_closure_precedence(self):
        equities, sessions = load_reference(EQUITIES, CALENDAR)
        self.assertEqual(set(equities), {"HRL", "API"})
        self.assertEqual(sessions["2026-11-20"], "verified_closed")

    def test_duplicate_identity_rejected(self):
        with self.assertRaises(ValueError):
            load_reference(EQUITIES + "OTHER,1,Equity,Active,2026-11-26\n", CALENDAR)

    def test_bad_bars(self):
        for change in [{"low":"484"}, {"high":"482"}, {"volume":"0"},
                       {"close":"NaN"}, {"volume":"1.5"}]:
            with self.subTest(change=change):
                self.assertFalse(valid_bar(dict(BAR, **change)))

    def test_inventory_quarantine_and_empty_equity(self):
        equities, sessions = load_reference(EQUITIES, CALENDAR)
        result = inventory(equities, sessions, [BAR, BAR],
                           conflicts={("HRL", "2026-11-19")})
        self.assertEqual(result["equities"]["API"], {})
        self.assertEqual(len(result["findings"]), 2)
        for row in result["findings"]:
            self.assertEqual(row["tier"], "QUARANTINED")
            self.assertIn("conflict_free", row["reasons"])
            self.assertIn("unique_key", row["reasons"])
            self.assertFalse(row["canonical_admission"])
        self.assertFalse(result["production_signals"])
        self.assertFalse(result["training_admission"])

    def test_closed_session_and_no_self_attestation(self):
        equities, sessions = load_reference(EQUITIES, CALENDAR)
        row = dict(BAR, symbol="API", date="2026-11-20", research_rights=True,
                   provenance=True, available_at_cutoff=True)
        finding = inventory(equities, sessions, [row])["findings"][0]
        for reason in ("explicit_closure", "research_rights", "provenance"):
            self.assertIn(reason, finding["reasons"])

    def test_evidence_factory_overrides_inline_defaults(self):
        from app.research_admission_tiers import Evidence, Tier
        equities, sessions = load_reference(EQUITIES, CALENDAR)

        def factory(row, **kw):
            return Evidence(provenance=True, research_rights=True,
                            valid_ohlcv=True, conflict_free=True,
                            unique_key=kw["unique_key"],
                            available_at_cutoff=True, project_open=True,
                            current_identity=kw["current_identity"],
                            verified_open=True, effective_lifecycle=True,
                            independent_corroboration=True,
                            official_fields=True, independent_review=True)

        finding = inventory(equities, sessions, [BAR],
                            evidence_factory=factory)["findings"][0]
        self.assertEqual(finding["tier"], Tier.A.value)
        self.assertEqual(finding["reasons"], ())
        self.assertFalse(finding["canonical_admission"])

    def test_evidence_factory_must_return_evidence(self):
        equities, sessions = load_reference(EQUITIES, CALENDAR)
        with self.assertRaises(ValueError):
            inventory(equities, sessions, [BAR],
                      evidence_factory=lambda row, **kw: None)
