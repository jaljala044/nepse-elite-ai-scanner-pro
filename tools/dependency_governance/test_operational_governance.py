"""Regression tests for C206/C207/C209/C210 operational governance.

These validate policy boundaries only; they do not grant data rights, authorize
spending, enable scheduled maintenance, or approve a release.
"""
import csv
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GOV = ROOT / "docs" / "dependency-governance"


class OperationalGovernanceTests(unittest.TestCase):
    def test_market_data_register_never_infers_unrecorded_rights(self):
        with (GOV / "market-data-usage-policy.csv").open(
            newline="", encoding="utf-8"
        ) as handle:
            rows = list(csv.DictReader(handle))
        expected = {
            "NEPSE Official", "CDSC", "ShareSansar", "Chukul",
            "NepseAlpha", "ShareHub Nepal", "Merolagani",
            "ChartNepali", "Bullhouse Investment",
        }
        self.assertEqual({row["source"] for row in rows}, expected)
        fields = (
            "automated_collection_permission", "storage_permission",
            "redistribution_permission", "commercial_publication_permission",
        )
        blanket_grants = {"YES", "TRUE", "ALLOWED", "AUTHORIZED", "PERMITTED"}
        for row in rows:
            for field in fields:
                self.assertNotIn(row[field].strip().upper(), blanket_grants,
                                 f"unsupported blanket grant: {row['source']} {field}")
        by_source = {row["source"]: row for row in rows}
        self.assertEqual(by_source["NEPSE Official"]["redistribution_permission"],
                         "UNKNOWN")
        self.assertEqual(by_source["ShareHub Nepal"]["redistribution_permission"],
                         "UNKNOWN")
        self.assertEqual(by_source["ShareSansar"]["redistribution_permission"],
                         "NOT_AUTHORIZED_BY_EVIDENCE")

    def test_live_zero_expenditure_policy_is_fail_closed(self):
        from verify_cost import check, FLAGS
        policy = json.loads(
            (GOV / "zero-expenditure-policy.json").read_text(encoding="utf-8")
        )
        self.assertEqual(check(policy, []), [])
        self.assertTrue(all(policy.get(flag) is False for flag in FLAGS))
        self.assertEqual(policy["admitted_records"], 0)
        self.assertTrue(check(policy, [{
            "name": "unpriced-provider", "enabled": True,
            "additional_cost": 0, "cost_status": "UNKNOWN",
            "evidence": "public landing page", "metered": False,
        }]))

    def test_cost_register_does_not_claim_hosted_ci_is_free(self):
        with (GOV / "external-service-cost-register.csv").open(
            newline="", encoding="utf-8"
        ) as handle:
            rows = list(csv.DictReader(handle))
        ci = next(row for row in rows if row["service_class"] == "CI/CD")
        self.assertIn("quota not inspected", ci["cost_evidence"].lower())
        self.assertIn("may consume plan quota", ci["zero_expenditure_control"].lower())

    def test_supply_chain_maintenance_remains_manual_and_pr_driven(self):
        policy = (GOV / "supply-chain-maintenance.md").read_text(encoding="utf-8")
        lower = policy.lower()
        self.assertIn("pr-only checks", lower)
        self.assertIn("no cron", lower)
        self.assertIn("no automatic dependency upgrades", lower)
        self.assertIn("no secrets or paid-service activation", lower)
        self.assertNotIn("schedule: ", lower)

    def test_release_gate_template_cannot_be_mistaken_for_approval(self):
        gate = json.loads(
            (ROOT / "evidence" / "release_gate_approval.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(gate["status"], "PENDING_HUMAN_APPROVAL")
        self.assertIs(gate["approved"], False)
        self.assertEqual(gate["release_gate"], "human_review")
        self.assertTrue(gate["conditions"]["human_review_required"])
        self.assertIs(
            gate["conditions"]["automated_checks_substitute_for_human_approval"],
            False,
        )
        self.assertTrue(gate["conditions"]["approval_applies_only_to_target_commit"])
        self.assertIsNone(gate["review"]["reviewer"])
        self.assertIsNone(gate["review"]["decision"])
        self.assertIsNone(gate["review"]["approval_reference"])


if __name__ == "__main__":
    unittest.main()
