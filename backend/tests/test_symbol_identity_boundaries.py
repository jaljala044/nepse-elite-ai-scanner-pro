import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from app.symbol_identity_boundaries import (
    CLEAN, CONTAMINATION, TRANSITION_GAP,
    classify_bar, is_contaminated, load_identity_boundaries,
)

ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "data/reference/nepse_ticker_reuse_boundaries.json"


class TestRegistryLoad(unittest.TestCase):
    def test_default_registry_loads_nimb(self):
        records = load_identity_boundaries()
        nimb = [r for r in records if r["symbol"] == "NIMB"]
        self.assertEqual(len(nimb), 1)
        r = nimb[0]
        self.assertEqual(r["security_id"], "132")
        self.assertEqual(r["successor_valid_from"], "2023-02-23")
        self.assertEqual(r["predecessor_last_bar"], "2023-01-10")
        self.assertTrue(r["evidence"])

    def test_malformed_registry_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.json"
            bad.write_text(json.dumps({"records": [{"symbol": "X"}]}))
            with self.assertRaises(ValueError):
                load_identity_boundaries(bad)
            bad.write_text(json.dumps({"records": "nope"}))
            with self.assertRaises(ValueError):
                load_identity_boundaries(bad)


class TestNimbBoundary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bounds = load_identity_boundaries()

    def classify(self, day):
        return classify_bar("NIMB", day, self.bounds)

    def test_predecessor_bars_are_contamination(self):
        # P137: predecessor bars end 2023-01-10 — all earlier NIMB bars
        # belong to the predecessor security, not security_id 132.
        for day in ("2012-01-01", "2017-07-23", "2023-01-10"):
            with self.subTest(day=day):
                r = self.classify(day)
                self.assertEqual(r["status"], CONTAMINATION)
                self.assertEqual(r["security_id"], "132")
                self.assertTrue(is_contaminated("NIMB", day, self.bounds))

    def test_transition_window_is_gap_not_contamination(self):
        # 44-day merger window: no bars expected; any bar here is suspect.
        for day in ("2023-01-11", "2023-01-15", "2023-02-22"):
            with self.subTest(day=day):
                self.assertEqual(self.classify(day)["status"], TRANSITION_GAP)
                self.assertFalse(is_contaminated("NIMB", day, self.bounds))

    def test_successor_bars_are_clean(self):
        # Successor first trade 2023-02-23 (four-archive agreement, P137/P122).
        for day in ("2023-02-23", "2023-02-26", "2026-11-27"):
            with self.subTest(day=day):
                r = self.classify(day)
                self.assertEqual(r["status"], CLEAN)
                self.assertEqual(r["security_id"], "132")

    def test_boundary_is_inclusive_at_successor_start(self):
        self.assertEqual(self.classify("2023-02-23")["status"], CLEAN)
        self.assertEqual(self.classify("2023-02-22")["status"], TRANSITION_GAP)

    def test_unrelated_symbol_unaffected(self):
        self.assertIsNone(classify_bar("NABIL", "2012-01-01", self.bounds))
        # symbol matching is case-insensitive
        self.assertEqual(classify_bar("nimb", "2015-01-01", self.bounds)["status"], CONTAMINATION)

    def test_date_objects_accepted(self):
        r = classify_bar("NIMB", date(2023, 1, 10), self.bounds)
        self.assertEqual(r["status"], CONTAMINATION)


if __name__ == "__main__":
    unittest.main()
