from __future__ import annotations

import csv
from datetime import datetime, timedelta, timezone
import tempfile
import unittest
from pathlib import Path

from build_scoped_history_manifest import build_manifest
from app.scoped_history_api import InvalidScopedCutoff, ScopedEvidenceUnavailable


class ScopedHistoryManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.universe = Path(self.temp.name) / "universe.csv"
        with self.universe.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(
                stream,
                fieldnames=["symbol", "security_id", "instrument_type",
                            "status", "observed_on"],
            )
            writer.writeheader()
            writer.writerow({"symbol": "NABIL", "security_id": "100",
                             "instrument_type": "Equity", "status": "Active",
                             "observed_on": "2026-11-26"})
            writer.writerow({"symbol": "NICA", "security_id": "200",
                             "instrument_type": "Equity", "status": "Active",
                             "observed_on": "2026-11-26"})
            writer.writerow({"symbol": "NABILMF", "security_id": "300",
                             "instrument_type": "Mutual Fund", "status": "Active",
                             "observed_on": "2026-11-26"})

    def test_builds_sorted_fail_closed_manifest_and_segment_projection(self):
        def evaluate(symbol, cutoff, years):
            if symbol == "NABIL":
                raise ScopedEvidenceUnavailable("private details are not exported")
            return {
                "status": "eligible_for_independent_review",
                "review_candidate": True,
                "symbol": symbol,
                "security_id": "200",
                "blockers": [],
                "scope": {"scope_start": "2023-11-26", "scope_end": "2026-11-26"},
                "coverage": {"canonical_reviewed_rows": 120},
                "evidence_sha256": {"calendar": "a" * 64},
                "review": {
                    "exploratory_replay_allowed": True,
                    "segment_review": {
                        "exploratory_replay_allowed": True,
                        "blockers": [],
                        "rows": [{
                            "session_date": "2026-11-26",
                            "classification": "traded",
                            "reasons": [],
                            "exploratory_replay_allowed": True,
                        }],
                    },
                },
            }

        manifest = build_manifest(
            self.universe, "2026-11-26T12:00:00Z", 3, evaluator=evaluate)
        self.assertEqual([row["symbol"] for row in manifest["records"]],
                         ["NABIL", "NICA"])
        self.assertEqual(manifest["summary"], {
            "total": 2, "eligible_for_independent_review": 1, "blocked": 1})
        self.assertEqual(manifest["universe"]["snapshot_date"], "2026-11-26")
        self.assertEqual(manifest["records"][0]["blockers"],
                         ["scoped_history_evidence_unavailable"])
        self.assertEqual(manifest["records"][1]["segment"]["rows"][0]["classification"],
                         "traded")
        self.assertNotIn("exploratory_replay_allowed",
                         manifest["records"][1]["segment"])
        self.assertEqual(manifest["promotion"], {
            "approved_backtest": False,
            "canonical_promotion_allowed": False,
            "training_allowed": False,
            "production_eligible": False,
            "buy_authorized": False,
            "decision": "NO_TRADE",
        })

    def test_blockers_override_eligible_status(self):
        def evaluator(symbol, cutoff, years):
            return {
                "status": "eligible_for_independent_review",
                "review_candidate": True,
                "symbol": symbol,
                "security_id": "100" if symbol == "NABIL" else "200",
                "blockers": ["evidence_incomplete"],
                "scope": None,
                "coverage": None,
                "evidence_sha256": None,
                "review": None,
            }

        manifest = build_manifest(
            self.universe, "2026-11-26T12:00:00Z", 3, evaluator=evaluator)
        self.assertEqual(manifest["summary"], {
            "total": 2, "eligible_for_independent_review": 0, "blocked": 2})
        self.assertTrue(all(row["status"] == "blocked"
                            for row in manifest["records"]))
        self.assertTrue(all(row["blockers"] == ["evidence_incomplete"]
                            for row in manifest["records"]))

    def test_missing_evaluator_identity_is_not_misreported_as_mismatch(self):
        def evaluator(symbol, cutoff, years):
            return {
                "status": "blocked",
                "review_candidate": False,
                "symbol": symbol,
                "security_id": None,
                "blockers": ["lifecycle_primary_evidence_or_event_coverage_unverified"],
                "scope": None,
                "coverage": None,
                "evidence_sha256": None,
                "review": None,
            }
        manifest = build_manifest(
            self.universe, "2026-11-26T12:00:00Z", 3, evaluator=evaluator)
        self.assertTrue(all(
            "evaluated_security_identity_unavailable" in row["blockers"]
            for row in manifest["records"]))
        self.assertTrue(all(
            "evaluated_security_identity_mismatch" not in row["blockers"]
            for row in manifest["records"]))

    def test_evaluator_symbol_mismatch_blocks_evidence(self):
        def evaluator(symbol, cutoff, years):
            return {
                "status": "eligible_for_independent_review",
                "review_candidate": True,
                "symbol": "OTHER",
                "security_id": "100" if symbol == "NABIL" else "200",
                "blockers": [],
                "scope": None,
                "coverage": None,
                "evidence_sha256": None,
                "review": None,
            }
        manifest = build_manifest(
            self.universe, "2026-11-26T12:00:00Z", 3, evaluator=evaluator)
        self.assertEqual(manifest["summary"]["eligible_for_independent_review"], 0)
        self.assertTrue(all(
            "evaluated_security_identity_mismatch" in row["blockers"]
            for row in manifest["records"]))

    def test_duplicate_headers_are_rejected(self):
        self.universe.write_text(
            "symbol,security_id,instrument_type,status,status,observed_on\n"
            "NABIL,100,equity,delisted,active,2026-11-26\n",
            encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate_headers"):
            build_manifest(self.universe, "2026-11-26T12:00:00Z", 3,
                           evaluator=lambda *args: {})

    def test_mixed_snapshot_dates_are_rejected(self):
        with self.universe.open("a", encoding="utf-8") as stream:
            stream.write("NEPSE,999,equity,active,2026-11-27" + chr(10))
        with self.assertRaisesRegex(ValueError, "snapshot_date_inconsistent"):
            build_manifest(self.universe, "2026-11-27T12:00:00Z", 3,
                           evaluator=lambda *args: {})

    def test_evaluator_identity_mismatch_blocks_evidence(self):
        def evaluator(symbol, cutoff, years):
            return {
                "status": "eligible_for_independent_review",
                "review_candidate": True,
                "symbol": symbol,
                "security_id": "999",
                "blockers": [],
                "scope": {"scope_start": "2023-11-26"},
                "coverage": {"canonical_reviewed_rows": 120},
                "evidence_sha256": {"calendar": "a" * 64},
                "review": None,
            }
        manifest = build_manifest(
            self.universe, "2026-11-26T12:00:00Z", 3, evaluator=evaluator)
        self.assertEqual(manifest["summary"]["eligible_for_independent_review"], 0)
        self.assertTrue(all(
            "evaluated_security_identity_mismatch" in row["blockers"]
            for row in manifest["records"]))
        self.assertTrue(all(
            row["scope"] is None
            and row["coverage"] is None
            and row["evidence_sha256"] is None
            and row["segment"] is None
            for row in manifest["records"]))

    def test_snapshot_after_evaluation_cutoff_is_rejected(self):
        self.universe.write_text(
            "symbol,security_id,instrument_type,status,observed_on\n"
            "NABIL,100,equity,active,2026-11-27\n",
            encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "snapshot_date_after_available_as_of"):
            build_manifest(self.universe, "2026-11-26T12:00:00Z", 3,
                           evaluator=lambda *args: {})

    def test_duplicate_symbol_or_security_id_is_rejected(self):
        with self.universe.open("a", encoding="utf-8") as stream:
            stream.write("NABIL,999,Equity,Active,2026-11-26\n")
        with self.assertRaisesRegex(ValueError, "universe_duplicate_identity"):
            build_manifest(self.universe, "2026-11-26T12:00:00Z", 3,
                           evaluator=lambda *args: {})

    def test_invalid_cutoff_is_rejected_before_evaluation(self):
        called = []
        with self.assertRaises(InvalidScopedCutoff):
            build_manifest(self.universe, "2026-11-26", 3,
                           evaluator=lambda *args: called.append(args))
        self.assertEqual(called, [])

    def test_retained_scope_cutoff_error_precedes_universe_snapshot_guard(self):
        called = []
        with self.assertRaisesRegex(InvalidScopedCutoff, "predates_retained_scope"):
            build_manifest(self.universe, "2014-12-31T12:00:00Z", 3,
                           evaluator=lambda *args: called.append(args))
        self.assertEqual(called, [])

    def test_future_cutoff_is_rejected_before_evaluation(self):
        called = []
        future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        with self.assertRaisesRegex(InvalidScopedCutoff, "cannot_be_in_future"):
            build_manifest(self.universe, future, 3,
                           evaluator=lambda *args: called.append(args))
        self.assertEqual(called, [])

    def test_recovered_review_does_not_change_security_eligibility(self):
        def evaluator(symbol, cutoff, years):
            return {"symbol": symbol, "security_id": "100" if symbol == "NABIL" else "200",
                    "status": "blocked", "review_candidate": False, "blockers": ["missing"]}
        cutoff = "2026-12-21T10:29:00Z"
        base = build_manifest(self.universe, cutoff, 3, evaluator=evaluator)
        attached = build_manifest(self.universe, cutoff, 3, evaluator=evaluator,
                                  include_recovered_session_review=True)
        overlay = attached.pop("recovered_session_review")
        self.assertEqual(attached, base)
        self.assertEqual(overlay["as_of_candidate_count"], 229)
        self.assertFalse(overlay["counts_toward_eligibility"])

    def test_invalid_year_window_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "years_must_be_3_or_5"):
            build_manifest(self.universe, "2026-11-26T12:00:00Z", 4,
                           evaluator=lambda *args: {})


if __name__ == "__main__":
    unittest.main()
