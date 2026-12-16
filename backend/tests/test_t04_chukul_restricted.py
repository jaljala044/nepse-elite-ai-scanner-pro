"""Regression tests for the isolated Chukul qualification contract."""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import qualify_t04_chukul_restricted as q


class ChukulQualificationTests(unittest.TestCase):
    def setUp(self):
        self.chukul = ("ABC", "1", "2023-11-29")
        self.corrected = ("DEF", "2", "2023-11-29")
        self.prior = ("CYCL", "8065", "2022-06-22")
        self.held = ("XYZ", "3", "2023-11-29")
        self.policy = {
            self.chukul: self.policy_row(q.SELECTED, "12.50", "OWNER_SELECTED_CHUKUL"),
            self.corrected: self.policy_row(q.CORRECTED, "20", "APPROVED_BY_OWNER_DIRECTIVE_2026_12_14"),
            self.prior: self.policy_row(q.PRIOR + "OWNER_DECISION", "30", ""),
            self.held: self.policy_row(q.UNRESOLVED, "40", ""),
        }
        self.overlay = {self.chukul: {
            "amount": "12.50", "provider": "Chukul", "owner_disposition": q.SELECTED,
            "independently_certified": "false", "admitted": "false"}}
        self.corrections = {self.corrected: {"amount": "20"}}
        self.ledger = {k: {"eligible": "BLOCKED", "ca_clearance": "HOLD"} for k in self.policy}
        self.counts = {q.SELECTED: 1, q.CORRECTED: 1, q.UNRESOLVED: 1, q.PRIOR + "OWNER_DECISION": 1}

    @staticmethod
    def policy_row(disposition, amount, approval):
        return dict(final_disposition=disposition, effective_turnover_npr=amount,
                    owner_approval_status=approval, independently_certified="false", admitted="false")

    def validate(self):
        with patch.object(q, "COUNTS", self.counts), patch.object(q, "LEDGER_ROWS", 4):
            return q.validate(self.policy, self.overlay, self.corrections, self.ledger)

    def test_exact_tuple_and_absent_raw_lineage(self):
        rows = self.validate()
        self.assertEqual(rows, [(*self.chukul, None, None, None, "12.50", None, None,
                                 None, None, None, None, q.SELECTED, "HOLD", "NOT_ADMITTED")])

    def test_decimal_fail_closed(self):
        for value in ("NaN", "Infinity", "0", "-1", "", "abc", None):
            with self.subTest(value=value), self.assertRaises(ValueError):
                q.amount(value)

    def test_orphan_rejected(self):
        del self.ledger[self.chukul]
        self.ledger[("OTHER", "1", "2023-11-29")] = {"eligible": "BLOCKED"}
        with self.assertRaises(ValueError):
            self.validate()

    def test_provider_rejected(self):
        self.overlay[self.chukul]["provider"] = "Other"
        with self.assertRaises(ValueError):
            self.validate()

    def test_amount_mismatch_rejected(self):
        self.overlay[self.chukul]["amount"] = "12.51"
        with self.assertRaises(ValueError):
            self.validate()

    def test_admission_rejected(self):
        self.overlay[self.chukul]["admitted"] = "true"
        with self.assertRaises(ValueError):
            self.validate()

    def test_certification_rejected(self):
        self.policy[self.chukul]["independently_certified"] = "true"
        with self.assertRaises(ValueError):
            self.validate()

    def test_overlapping_cohort_rejected(self):
        self.overlay[self.corrected] = dict(self.overlay[self.chukul])
        with self.assertRaises(ValueError):
            self.validate()

    def test_previous_correction_mismatch_rejected(self):
        self.corrections[self.corrected]["amount"] = "99"
        with self.assertRaises(ValueError):
            self.validate()

    def test_ledger_promotion_rejected(self):
        self.ledger[self.chukul]["eligible"] = "ADMITTED"
        with self.assertRaises(ValueError):
            self.validate()

    def test_protected_decision_rejected(self):
        self.policy[self.prior]["final_disposition"] = q.UNRESOLVED
        with self.assertRaises(ValueError):
            self.validate()
