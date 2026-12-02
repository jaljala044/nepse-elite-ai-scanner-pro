import unittest
from unittest.mock import patch

from app.walk_forward_report import build_walk_forward_report


class CausalLabelTests(unittest.TestCase):
    def rows(self):
        return [
            {"observation_date": f"2026-01-0{i}", "actual": i % 2,
             "probability": 0.6, "outcome_available_date": day}
            for i, day in enumerate(["2026-01-03", "2026-01-02",
                                     "2026-01-03", "2026-01-05",
                                     "2026-01-05"], 1)
        ]

    @patch("app.walk_forward_report.runtime_quarantine_keys", return_value=None)
    def test_same_day_labels_purged_and_minimum_coverage_enforced(self, _):
        report = build_walk_forward_report(self.rows(), 2, 1)
        self.assertTrue(report["label_availability_checked"])
        self.assertFalse(report["production_approved"])
        self.assertEqual(report["skipped_folds"][0]["fold"], 1)
        self.assertEqual(report["skipped_folds"][0]["excluded_training_rows"], 1)
        self.assertEqual(report["folds"][0]["test_start"], "2026-01-04")
        self.assertEqual(report["folds"][0]["train_rows"], 3)
        self.assertEqual(report["folds"][1]["excluded_training_rows"], 1)
        self.assertAlmostEqual(report["folds"][1]["train_prevalence_baseline"], 2/3)

    @patch("app.walk_forward_report.runtime_quarantine_keys", return_value=None)
    def test_strict_missing_label_rejected(self, _):
        rows = self.rows()
        del rows[0]["outcome_available_date"]
        with self.assertRaisesRegex(ValueError, "outcome availability date required"):
            build_walk_forward_report(rows, 2, 1, require_ledger=True)
        report = build_walk_forward_report(rows, 2, 1)
        self.assertFalse(report["label_availability_checked"])
        self.assertEqual(report["evaluation_classification"], "legacy_unverified_label_research")

    @patch("app.walk_forward_report.runtime_quarantine_keys", return_value=None)
    def test_invalid_or_pre_forecast_availability_rejected(self, _):
        for invalid in ("2025-12-31", "20260103", "not-a-date", True):
            rows = self.rows()
            rows[0]["outcome_available_date"] = invalid
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                build_walk_forward_report(rows, 2, 1)


if __name__ == "__main__":
    unittest.main()
