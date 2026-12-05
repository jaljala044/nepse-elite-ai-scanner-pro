"""Agent 1 L5 regression contract for generation-bound research readiness.

These are API contract tests, not a replacement for Agent 9's DuckDB
integration. They replace the staging read model with deterministic snapshots
so the endpoint can be tested independently of an owner database.
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

from app import main


class ResearchReadinessLevel5ContractTests(unittest.TestCase):
    def setUp(self):
        self.candidates = {"symbols": ["AAA", "BBB", "CCC"]}
        self.active_generation = {
            "release_id": "release-active",
            "generation_id": "generation-active",
            "bundle_id": "bundle-active",
            "status": "ACTIVE",
        }
        self.snapshot = {
            "staging_db": "connected",
            "history_status": "OK",
            "active_generation": self.active_generation,
            # The active generation has 258 history symbols, but only two
            # intersect the three-symbol candidate equity universe.
            "symbols_with_price_history": 258,
            "candidate_symbols_with_price_history": 2,
            "history_symbols_total": 258,
            "history_symbols_outside_candidate_universe": 256,
            "historical_date_column": "trade_date",
            "latest_session": "2026-12-04",
            "research_only_records": 211_311,
            "eligible_records": 4,
            "admitted_records": 0,
        }

    def call_readiness(self, snapshot):
        with patch.object(main, "EQUITY_UNIVERSE", self.candidates), \
             patch.object(main, "_staging_db_counts", return_value=snapshot):
            return main.research_readiness()

    def test_candidate_history_count_is_membership_intersection(self):
        data = self.call_readiness(self.snapshot)
        reconciliation = data["universe_reconciliation"]
        self.assertEqual(reconciliation["candidate_equities"], 3)
        self.assertEqual(data["symbols_with_price_history"], 2)
        self.assertEqual(reconciliation["symbols_with_loaded_price_history"], 2)
        self.assertEqual(reconciliation["without_price_history"], 1)
        self.assertEqual(data["record_counts"]["history_symbols_total"], 258)
        self.assertEqual(
            data["record_counts"]["history_symbols_outside_candidate_universe"], 256
        )

    def test_explanation_is_derived_not_hardcoded_to_old_universe_counts(self):
        data = self.call_readiness(self.snapshot)
        explanation = data["universe_reconciliation"]["explanation"]
        self.assertNotIn("281", explanation)
        self.assertNotIn("204", explanation)
        self.assertIn("3", explanation)
        self.assertIn("2", explanation)

    def test_active_generation_is_exposed_for_rollback_aware_readiness(self):
        data = self.call_readiness(self.snapshot)
        self.assertEqual(data["active_generation"], self.active_generation)

    def test_previous_generation_becomes_readiness_source_after_rollback(self):
        rolled_back = dict(self.snapshot)
        rolled_back["active_generation"] = {
            "release_id": "release-previous",
            "generation_id": "generation-previous",
            "bundle_id": "bundle-previous",
            "status": "ACTIVE_AFTER_ROLLBACK",
        }
        data = self.call_readiness(rolled_back)
        self.assertEqual(
            data["active_generation"]["generation_id"], "generation-previous"
        )

    def test_research_eligible_and_admitted_populations_remain_distinct(self):
        data = self.call_readiness(self.snapshot)
        counts = data["record_counts"]
        self.assertEqual(counts["research_only_records"], 211_311)
        self.assertEqual(counts["eligible_records"], 4)
        self.assertEqual(counts["admitted_records"], 0)
        self.assertNotEqual(counts["research_only_records"], counts["eligible_records"])

    def test_missing_history_table_is_unknown_not_zero(self):
        unavailable = dict(self.snapshot)
        unavailable.update({
            "history_status": "UNAVAILABLE",
            "history_unavailable_reason": "active_generation_table_missing",
            "candidate_symbols_with_price_history": None,
            "latest_session": None,
        })
        data = self.call_readiness(unavailable)
        self.assertEqual(data["history_status"], "UNAVAILABLE")
        self.assertIsNone(data["symbols_with_price_history"])
        self.assertIsNone(data["universe_reconciliation"]["without_price_history"])

    def test_latest_session_is_not_a_claim_of_eligible_rows(self):
        no_eligible = dict(self.snapshot)
        no_eligible.update({
            "eligible_records": 0,
            "research_only_records": 100,
            "latest_session": "2026-12-04",
        })
        data = self.call_readiness(no_eligible)
        self.assertEqual(data["latest_session"], "2026-12-04")
        self.assertEqual(data["record_counts"]["eligible_records"], 0)
        self.assertEqual(data["record_counts"]["admitted_records"], 0)

    def test_malformed_schema_exposes_sanitized_reason_without_path(self):
        malformed = dict(self.snapshot)
        malformed.update({
            "history_status": "UNAVAILABLE",
            "history_unavailable_reason": "required_date_column_missing",
            "diagnostic": "schema_invalid",
            "internal_error": "failed at /private/owner/staging.duckdb",
        })
        data = self.call_readiness(malformed)
        self.assertEqual(data["history_status"], "UNAVAILABLE")
        self.assertEqual(data["history_unavailable_reason"], "required_date_column_missing")
        self.assertNotIn("internal_error", data)
        self.assertNotIn("/private/owner", str(data))

    def test_active_generation_date_column_variant_is_reported(self):
        for column in ("trade_date", "trading_date"):
            with self.subTest(column=column):
                snapshot = dict(self.snapshot)
                snapshot["historical_date_column"] = column
                data = self.call_readiness(snapshot)
                self.assertEqual(data["record_counts"]["historical_date_column"], column)
                self.assertEqual(data["latest_session"], "2026-12-04")


if __name__ == "__main__":
    unittest.main()
