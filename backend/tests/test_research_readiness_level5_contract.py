"""Agent 1 L5 regression contract for generation-bound research readiness.

These are API contract tests, not a replacement for Agent 9's DuckDB
integration. They replace the staging read model with deterministic snapshots
so the endpoint can be tested independently of an owner database.
"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

# Importing main triggers storage.load_state(); isolate its import-time
# schema initialization so focused tests never touch a caller/default DB.
_IMPORT_DB_TMP = tempfile.TemporaryDirectory(prefix="nepse-l5-import-")
_IMPORT_DB_PATH = Path(_IMPORT_DB_TMP.name) / "import-init.duckdb"
with patch.dict(os.environ, {
    "NEPSE_API_DATABASE": str(_IMPORT_DB_PATH),
    "NEPSE_STAGING_DB": str(_IMPORT_DB_PATH),
}):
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
            # The active generation contains 258 historical symbols, but
            # only two intersect the three-symbol candidate universe.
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
        reconciliation = data.get("universe_reconciliation", {})
        self.assertEqual(reconciliation.get("candidate_equities"), 3)
        self.assertEqual(data.get("symbols_with_price_history"), 2)
        self.assertEqual(reconciliation.get("symbols_with_loaded_price_history"), 2)
        self.assertEqual(reconciliation.get("without_price_history"), 1)
        self.assertEqual(data.get("record_counts", {}).get("history_symbols_total"), 258)
        self.assertEqual(
            data.get("record_counts", {}).get("history_symbols_outside_candidate_universe"), 256
        )

    def test_explanation_is_derived_not_hardcoded_to_old_universe_counts(self):
        data = self.call_readiness(self.snapshot)
        explanation = data.get("universe_reconciliation", {}).get("explanation", "")
        self.assertNotIn("281", explanation)
        self.assertNotIn("204", explanation)
        self.assertIn("3", explanation)
        self.assertIn("2", explanation)

    def test_active_generation_is_exposed_for_rollback_aware_readiness(self):
        data = self.call_readiness(self.snapshot)
        self.assertEqual(data.get("active_generation"), self.active_generation)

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
            data.get("active_generation", {}).get("generation_id"), "generation-previous"
        )

    def test_research_eligible_and_admitted_populations_remain_distinct(self):
        data = self.call_readiness(self.snapshot)
        counts = data.get("record_counts", {})
        self.assertEqual(counts.get("research_only_records"), 211_311)
        self.assertEqual(counts.get("eligible_records"), 4)
        self.assertEqual(counts.get("admitted_records"), 0)
        self.assertNotEqual(counts.get("research_only_records"), counts.get("eligible_records"))

    def test_missing_history_table_is_unknown_not_zero(self):
        unavailable = dict(self.snapshot)
        unavailable.update({
            "history_status": "UNAVAILABLE",
            "history_unavailable_reason": "active_generation_table_missing",
            "symbols_with_price_history": None,
            "latest_session": None,
        })
        data = self.call_readiness(unavailable)
        self.assertEqual(data.get("history_status"), "UNAVAILABLE")
        self.assertIsNone(data.get("symbols_with_price_history"))
        self.assertIsNone(data.get("universe_reconciliation", {}).get("without_price_history"))

    def test_latest_session_is_not_a_claim_of_eligible_rows(self):
        no_eligible = dict(self.snapshot)
        no_eligible.update({
            "eligible_records": 0,
            "research_only_records": 100,
            "latest_session": "2026-12-04",
        })
        data = self.call_readiness(no_eligible)
        self.assertEqual(data.get("latest_session"), "2026-12-04")
        self.assertEqual(data.get("record_counts", {}).get("eligible_records"), 0)
        self.assertEqual(data.get("record_counts", {}).get("admitted_records"), 0)

    def test_malformed_schema_exposes_sanitized_reason_without_path(self):
        malformed = dict(self.snapshot)
        malformed.update({
            "history_status": "UNAVAILABLE",
            "history_unavailable_reason": "required_date_column_missing",
            "diagnostic": "schema_invalid",
            "internal_error": "failed at /private/owner/staging.duckdb",  # must not be returned
        })
        data = self.call_readiness(malformed)
        self.assertEqual(data.get("history_status"), "UNAVAILABLE")
        self.assertEqual(data.get("history_unavailable_reason"), "required_date_column_missing")
        self.assertNotIn("internal_error", data)
        self.assertNotIn("/private/owner", str(data))

    def test_active_generation_date_column_variant_is_reported(self):
        for column in ("trade_date", "trading_date"):
            with self.subTest(column=column):
                snapshot = dict(self.snapshot)
                snapshot["historical_date_column"] = column
                data = self.call_readiness(snapshot)
                self.assertEqual(data.get("record_counts", {}).get("historical_date_column"), column)
                self.assertEqual(data.get("latest_session"), "2026-12-04")


    def test_invalid_population_counts_fail_closed(self):
        for candidate, total in ((True, 258), (-1, 258), (4, 258),
                                 (2, True), (2, -1), (2, 1), (2, None)):
            with self.subTest(candidate=candidate, total=total):
                snapshot = dict(self.snapshot,
                    candidate_symbols_with_price_history=candidate,
                    history_symbols_total=total)
                data = self.call_readiness(snapshot)
                self.assertEqual(data["history_status"], "UNAVAILABLE")
                self.assertIsNone(data["symbols_with_price_history"])
                self.assertIsNone(data["universe_reconciliation"]["without_price_history"])

    def test_generic_history_count_does_not_prove_membership(self):
        snapshot = dict(self.snapshot, symbols_with_price_history=2)
        snapshot.pop("candidate_symbols_with_price_history")
        data = self.call_readiness(snapshot)
        self.assertEqual(data["history_status"], "UNAVAILABLE")
        self.assertIsNone(data["symbols_with_price_history"])

    def test_session_types_do_not_imply_admission(self):
        data = self.call_readiness(self.snapshot)
        self.assertEqual(data["latest_loaded_session"], "2026-12-04")
        self.assertIsNone(data["latest_observed_session"])
        self.assertIsNone(data["latest_eligible_session"])
        self.assertIsNone(data["latest_admitted_session"])
        self.assertEqual(data["record_counts"]["admitted_records"], 0)


if __name__ == "__main__":
    unittest.main()
