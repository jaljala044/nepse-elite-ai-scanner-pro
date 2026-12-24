"""Authenticated scoped-history API boundary tests; all records are synthetic."""
import csv
import json
from datetime import date, datetime, timezone
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import scoped_history_api as api
from app.main import app


class ScopedHistoryApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The global app middleware has a shared process-local budget; this
        # suite tests the route contract, not the production rate-limit value.
        cls._research_limit_patch = patch("app.broker_research_security.LIMIT", 1000)
        cls._research_limit_patch.start()
        cls.addClassCleanup(cls._research_limit_patch.stop)
        cls._research_global_limit_patch = patch(
            "app.broker_research_security.GLOBAL_LIMIT", 1000
        )
        cls._research_global_limit_patch.start()
        cls.addClassCleanup(cls._research_global_limit_patch.stop)

    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.calendar = root / "calendar.csv"
        self.lifecycle = root / "lifecycle.csv"
        self.canonical = root / "canonical.json"
        with self.calendar.open("w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow([
                "date", "status", "source_id", "evidence_uri",
                "raw_evidence_sha256", "published_at", "retrieved_at_utc",
                "verified_at_utc", "scope", "notes",
            ])
            writer.writerow([
                "2026-11-30", "project_accepted_open", "SS_ARCHIVE",
                "https://example.invalid/archive", "", "", "", "",
                "project_baseline", "synthetic project-only fixture",
            ])
        with self.lifecycle.open("w", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow([
                "security_id", "symbol", "instrument_type", "valid_from",
                "valid_to", "target_in_scope", "valid_from_evidence_status",
                "valid_from_evidence_uri", "valid_from_evidence_note",
            ])
            writer.writerow([
                "999", "NABIL", "equity", "", "", "true", "unverified",
                "", "Synthetic fixture has no reviewed first-trade evidence",
            ])
        self.canonical.write_text(json.dumps({
            "schema_version": 1, "records": [],
            "notes": "No canonical promotion authorized",
        }))
        self.paths = patch.multiple(
            api, CALENDAR_PATH=self.calendar, LIFECYCLE_PATH=self.lifecycle,
            CANONICAL_ROWS_PATH=self.canonical,
        )
        self.paths.start()
        self.addCleanup(self.paths.stop)

    def test_warmup_boundary_uses_200_pre_window_verified_sessions(self):
        from app.scoped_history_api import _warmup_start
        calendar = {}
        first = date(2025, 1, 1)
        for offset in range(230):
            day = first.fromordinal(first.toordinal() + offset)
            calendar[day.isoformat()] = {
                "status": "verified_open",
                "verified_at_utc": "2026-11-30T10:00:00Z",
            }
        self.assertEqual(
            _warmup_start(calendar, "2025-08-19", "2026-11-30T12:00:00Z", 200),
            date.fromisoformat("2025-01-31"))
        typed_calendar = {date.fromisoformat(day): row for day, row in calendar.items()}
        self.assertEqual(
            _warmup_start(typed_calendar, "2025-08-19", "2026-11-30T12:00:00Z", 200),
            date.fromisoformat("2025-01-31"))
        self.assertIsNone(
            _warmup_start(calendar, "2025-01-10", "2026-11-30T12:00:00Z", 200))

    def test_warmup_boundary_excludes_future_verifications(self):
        from app.scoped_history_api import _warmup_start
        calendar = {
            f"2025-01-{day:02d}": {
                "status": "verified_open",
                "verified_at_utc": "2026-12-01T00:00:00Z",
            }
            for day in range(1, 29)
        }
        self.assertIsNone(
            _warmup_start(calendar, "2025-02-01", "2026-11-30T12:00:00Z", 1))

    def test_legacy_dates_do_not_satisfy_warmup(self):
        calendar = {
            day: {"status": "verified_open", "verified_at_utc": day + "T08:00:00Z"}
            for day in ("2014-12-31", "2015-01-01")
        }
        cutoff = "2018-01-02T00:00:00Z"
        self.assertIsNone(api._warmup_start(calendar, "2015-01-02", cutoff, 2))
        self.assertEqual(api._warmup_start(calendar, "2015-01-02", cutoff, 1),
                         date(2015, 1, 1))

    def test_early_cutoffs_respect_exchange_local_scope(self):
        with patch.object(api, "_load_inputs") as load:
            with self.assertRaisesRegex(api.InvalidScopedCutoff, "predates_retained_scope"):
                api.evaluate_scoped_history("NABIL", "2014-12-31T18:14:59Z")
            load.assert_not_called()
        result = api.evaluate_scoped_history("NABIL", "2014-12-31T18:15:00Z")
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["scope"]["scope_start"], "2015-01-01")
        self.assertIn("rolling_window_predates_retained_scope", result["blockers"])

    def test_point_in_time_availability_rejects_naive_and_late_evidence(self):
        from app.scoped_history_api import _available_at_not_after
        cutoff = datetime.fromisoformat("2026-11-30T12:00:00+00:00")
        self.assertTrue(_available_at_not_after("2026-11-30T11:59:00Z", cutoff))
        self.assertFalse(_available_at_not_after("2026-11-30T12:01:00Z", cutoff))
        self.assertFalse(_available_at_not_after("2026-11-30T11:00:00", cutoff))
        self.assertFalse(_available_at_not_after("", cutoff))

    def test_symbol_rows_exclude_future_and_out_of_warmup_history(self):
        from app.scoped_history_api import _select_symbol_rows
        rows = {
            ("NABIL", "2023-01-01"): {"date": "2023-01-01"},
            ("NABIL", "2023-11-30"): {"date": "2023-11-30"},
            ("NABIL", "2026-12-01"): {"date": "2026-12-01"},
            ("NICA", "2026-11-30"): {"date": "2026-11-30"},
        }
        selected = _select_symbol_rows(rows, "NABIL", "2023-11-01", "2026-11-30")
        self.assertEqual([row["date"] for row in selected], ["2023-11-30"])
        typed_rows = {(symbol, date.fromisoformat(day)): row
                      for (symbol, day), row in rows.items()}
        self.assertEqual(
            [row["date"] for row in _select_symbol_rows(
                typed_rows, "NABIL", "2023-11-01", "2026-11-30")],
            ["2023-11-30"])

    def test_current_server_evidence_returns_blocked_not_a_signal(self):
        result = api.evaluate_scoped_history(
            "NABIL", "2026-11-30T12:00:00Z", years=3)
        self.assertEqual(result["status"], "blocked")
        self.assertFalse(result["review_candidate"])
        self.assertEqual(result["security_id"], "999")
        self.assertEqual(result["coverage"]["active_session_coverage_status"], "lifecycle_unverified")
        self.assertIsNone(result["coverage"]["in_window_expected_active_sessions"])
        self.assertIsNone(result["coverage"]["in_window_classified_active_sessions"])
        self.assertIsNone(result["coverage"]["in_window_classified_coverage"])
        self.assertIn("no_exchange_verified_open_sessions", result["blockers"])
        self.assertIn("unresolved_calendar_dates", result["blockers"])
        self.assertIn("lifecycle_manifest_missing_required_evidence_fields",
                      result["blockers"])
        self.assertIn("canonical_reviewed_ohlcv_unavailable", result["blockers"])
        self.assertFalse(result["approved_backtest"])
        self.assertFalse(result["canonical_promotion_allowed"])
        self.assertFalse(result["training_allowed"])
        self.assertFalse(result["production_eligible"])
        self.assertFalse(result["buy_authorized"])
        self.assertEqual(result["decision"], "NO_TRADE")

    def test_adapter_is_not_called_when_server_evidence_is_incomplete(self):
        with patch.object(api, "review_scoped_history",
                          side_effect=AssertionError("must not use incomplete evidence")) as review:
            result = api.evaluate_scoped_history(
                "NABIL", "2026-11-30T12:00:00Z", years=5)
        review.assert_not_called()
        self.assertEqual(result["status"], "blocked")

    def test_lifecycle_review_reports_session_coverage_when_ohlcv_is_missing(self):
        inputs = {
            "calendar": {}, "calendar_sha256": "a" * 64,
            "lifecycle_sha256": "b" * 64, "canonical_rows_sha256": "c" * 64,
            "security_id": "999",
            "lifecycle": {"listing_date": "2020-01-01", "delisting_date": None,
                          "suspensions": []},
            "records": [],
            "scope": {"audit_start": "2023-01-01", "scope_start": "2023-11-30",
                      "scope_end": "2026-11-30",
                      "groups": {"verified_open": [], "verified_closed": [], "unresolved": []}},
            "blockers": ["canonical_reviewed_ohlcv_unavailable"],
            "coverage": {"canonical_reviewed_rows": 0,
                         "exchange_verified_open_sessions": 0},
        }
        adapter = {
            "review_candidate": False, "blockers": ["no_verified_open_sessions"],
            "in_window_expected_active_sessions": 0,
            "in_window_classified_active_sessions": 0,
            "in_window_classified_coverage": None, "segment_review": None,
        }
        with patch.object(api, "_load_inputs", return_value=inputs), \
             patch.object(api, "review_scoped_history", return_value=adapter) as review:
            result = api.evaluate_scoped_history(
                "NABIL", "2026-11-30T12:00:00Z", years=3)
        review.assert_called_once()
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["security_id"], "999")
        self.assertEqual(result["coverage"]["in_window_expected_active_sessions"], 0)
        self.assertEqual(result["coverage"]["in_window_classified_active_sessions"], 0)
        self.assertIsNone(result["coverage"]["in_window_classified_coverage"])
        self.assertEqual(result["coverage"]["active_session_coverage_status"], "no_verified_open_sessions")
        self.assertFalse(result["approved_backtest"])
        self.assertFalse(result["canonical_promotion_allowed"])
        self.assertFalse(result["training_allowed"])
        self.assertFalse(result["buy_authorized"])

    def test_real_adapter_keeps_partial_calendar_diagnostics_blocked(self):
        cutoff = "2026-11-30T12:00:00Z"
        calendar = {date(2026, 11, 30): {
            "status": "verified_open", "verified_at_utc": "2026-11-30T10:00:00Z",
        }}
        scope = api.audit_scope(calendar, available_as_of=cutoff, years=3)
        inputs = {
            "calendar": calendar, "calendar_sha256": "a" * 64,
            "lifecycle_sha256": "b" * 64, "canonical_rows_sha256": "c" * 64,
            "security_id": "999",
            "lifecycle": {"listing_date": "2020-01-01", "delisting_date": None,
                          "suspensions": []},
            "records": [], "scope": scope,
            "blockers": ["canonical_reviewed_ohlcv_unavailable",
                         "unresolved_calendar_dates"],
            "coverage": {"canonical_reviewed_rows": 0},
        }
        with patch.object(api, "_load_inputs", return_value=inputs):
            result = api.evaluate_scoped_history("NABIL", cutoff)
        coverage = result["coverage"]
        self.assertEqual(coverage["in_window_expected_active_sessions"], 1)
        self.assertEqual(coverage["in_window_classified_active_sessions"], 0)
        self.assertEqual(coverage["in_window_classified_coverage"], 0.0)
        self.assertEqual(coverage["active_session_coverage_status"], "verified_open_subset")
        self.assertIn("canonical_reviewed_ohlcv_unavailable", result["blockers"])
        self.assertFalse(result["review_candidate"])
        self.assertFalse(result["approved_backtest"])
        self.assertFalse(result["training_allowed"])
        self.assertFalse(result["buy_authorized"])

    def test_invalid_or_future_cutoff_is_rejected(self):
        for cutoff in ("2026-11-30", "2026-11-30T12:00:00", "9999-01-01T00:00:00Z"):
            with self.subTest(cutoff=cutoff):
                with self.assertRaises(api.InvalidScopedCutoff):
                    api.evaluate_scoped_history("NABIL", cutoff)

    def test_evidence_mutation_during_load_fails_closed(self):
        original = self.calendar.read_bytes()
        real_loader = api.load_calendar
        def mutate_after_load(path):
            result = real_loader(path)
            self.calendar.write_bytes(original + b"\n")
            return result
        try:
            with patch.object(api, "load_calendar", side_effect=mutate_after_load):
                with self.assertRaises(api.ScopedEvidenceUnavailable):
                    api.evaluate_scoped_history("NABIL", "2026-11-30T12:00:00Z")
        finally:
            self.calendar.write_bytes(original)

    def test_validated_server_inputs_reach_adapter_without_client_overrides(self):
        inputs = {
            "calendar": {"2026-11-30": {"status": "verified_open"}},
            "calendar_sha256": "a" * 64,
            "lifecycle_sha256": "b" * 64,
            "canonical_rows_sha256": "c" * 64,
            "security_id": "999",
            "lifecycle": {"listing_date": "2020-01-01",
                          "delisting_date": None, "suspensions": []},
            "records": [{"session_date": "2026-11-30"}],
            "scope": {"scope_start": "2023-11-30", "scope_end": "2026-11-30",
                      "audit_start": "2023-01-01",
                      "groups": {"verified_open": ["2026-11-30"]}},
            "blockers": [],
            "coverage": {"canonical_reviewed_rows": 1},
        }
        adapter_result = {
            "review_candidate": True, "exploratory_replay_allowed": True,
            "blockers": [], "scope": {"scope_start": "2023-11-30"},
            "segment_review": {
                "exploratory_replay_allowed": True,
                "rows": [{"classification": "traded",
                          "reasons": [],
                          "nested": {"exploratory_replay_allowed": True}}],
            },
        }
        with patch.object(api, "_load_inputs", return_value=inputs), \
             patch.object(api, "review_scoped_history",
                          return_value=adapter_result) as review:
            result = api.evaluate_scoped_history(
                "NABIL", "2026-11-30T12:00:00Z", years=5)
        kwargs = review.call_args.kwargs
        self.assertEqual(review.call_args.args[0], inputs["records"])
        self.assertIs(kwargs["calendar"], inputs["calendar"])
        self.assertEqual(kwargs["lifecycle"], inputs["lifecycle"])
        self.assertEqual(kwargs["warmup_start"], date(2023, 1, 1))
        self.assertEqual(kwargs["required_warmup_sessions"], 200)
        self.assertEqual(kwargs["minimum_sessions"], 120)
        self.assertEqual(kwargs["years"], 5)
        self.assertEqual(result["status"], "eligible_for_independent_review")
        self.assertFalse(result["exploratory_replay_allowed"])
        self.assertNotIn("exploratory_replay_allowed", result["review"])
        self.assertNotIn(
            "exploratory_replay_allowed", result["review"]["segment_review"])
        self.assertNotIn(
            "exploratory_replay_allowed",
            result["review"]["segment_review"]["rows"][0]["nested"])
        self.assertFalse(result["approved_backtest"])
        self.assertFalse(result["training_allowed"])
        self.assertFalse(result["canonical_promotion_allowed"])
        self.assertFalse(result["buy_authorized"])
        self.assertEqual(result["decision"], "NO_TRADE")

    def test_repository_artifact_verification_binds_bytes_and_rejects_escape(self):
        root = Path(self.temp.name) / "artifact-root"
        root.mkdir()
        artifact = root / "source.pdf"
        artifact.write_bytes(b"synthetic source artifact")
        digest = api._sha256(artifact.read_bytes())
        with patch.object(api, "ROOT", root):
            self.assertEqual(api._verify_repository_artifact(
                "source.pdf", digest), b"synthetic source artifact")
            with self.assertRaisesRegex(ValueError, "digest_mismatch"):
                api._verify_repository_artifact("source.pdf", "0" * 64)
            with self.assertRaisesRegex(ValueError, "path_invalid"):
                api._verify_repository_artifact("../outside.pdf", digest)
            link = root / "source-link.pdf"
            link.symlink_to(artifact)
            with self.assertRaisesRegex(ValueError, "symlink_denied"):
                api._verify_repository_artifact("source-link.pdf", digest)

    def test_http_requires_bearer_token_and_never_accepts_client_evidence(self):
        token = "synthetic-scoped-history-token"
        payload = {
            "symbol": "NABIL", "available_as_of": "2026-11-30T12:00:00Z",
            "years": 3,
        }
        with patch.dict(os.environ, {"NEPSE_BROKER_RESEARCH_TOKEN": token}):
            with TestClient(app) as client:
                unauthorized = client.post("/v1/research/scoped-history", json=payload)
                self.assertEqual(unauthorized.status_code, 401)
                success = client.post(
                    "/v1/research/scoped-history", json=payload,
                    headers={"Authorization": "Bearer " + token})
                self.assertEqual(success.status_code, 200, success.text)
                self.assertIn("no-store", success.headers["cache-control"])
                self.assertEqual(success.json()["decision"], "NO_TRADE")
                self.assertIn("no_exchange_verified_open_sessions",
                              success.json()["blockers"])
                forged = client.post(
                    "/v1/research/scoped-history",
                    json={**payload, "calendar": {}, "lifecycle": {},
                          "records": [], "approved_backtest": True},
                    headers={"Authorization": "Bearer " + token})
                self.assertEqual(forged.status_code, 422)


class GenerationBoundHistoryProjectionTests(unittest.TestCase):
    def setUp(self):
        self.cutoff = datetime.fromisoformat("2026-11-30T12:00:00+00:00")
        self.inputs = {
            "calendar_sha256": "a" * 64, "lifecycle_sha256": "b" * 64,
            "canonical_rows_sha256": "c" * 64,
            "scope": {"scope_start": "2023-11-30", "scope_end": "2026-11-30"},
            "records": [{
                "session_date": "2026-11-30", "observation_status": "traded",
                "rights_status": "approved", "adjustment_basis": "raw_unadjusted",
                "price_basis_status": "verified_unadjusted_no_actions",
                "corporate_action_status": "clear", "available_at": "2026-11-30T10:00:00Z",
                "source_sha256": "d" * 64, "evidence_id": "evidence-1",
                "ohlcv": {"open": 10, "high": 12, "low": 9, "close": 11, "volume": 100},
            }],
        }
        self.readiness = {"review_candidate": True, "blockers": [], "scope": self.inputs["scope"]}

    def test_generation_is_content_addressed_and_carries_source_availability(self):
        first = api._generation_bound_history_projection("NABIL", self.cutoff, self.inputs, self.readiness)
        second = api._generation_bound_history_projection("NABIL", self.cutoff, self.inputs, self.readiness)
        self.assertEqual(first["generation_id"], second["generation_id"])
        self.assertTrue(first["generation_id"].startswith("gh1-"))
        self.assertEqual(first["release_id"], "canonical-reviewed-rows-sha256:" + "c" * 64)
        self.assertEqual(first["source_availability"]["latest_session"], "2026-11-30")
        self.assertEqual(first["source_availability"]["latest_source_available_at"], "2026-11-30T10:00:00+00:00")
        self.assertEqual(first["freshness"]["status"], "FRESH")
        self.assertEqual(first["freshness"]["age_calendar_days"], 0)
        self.assertEqual(first["calculation"]["input_generation_id"], first["generation_id"])
        self.assertTrue(first["calculation"]["calculation_id"].startswith("calc1-"))
        self.assertEqual(first["bars"][0]["close"], 11)
        self.assertFalse(first["buy_authorized"])
        self.assertEqual(first["decision"], "NO_TRADE")

    def test_generation_changes_when_evidence_or_observation_changes(self):
        first = api._generation_bound_history_projection("NABIL", self.cutoff, self.inputs, self.readiness)
        changed = json.loads(json.dumps(self.inputs))
        changed["records"][0]["ohlcv"]["close"] = 11.5
        changed["records"][0]["source_sha256"] = "f" * 64
        second = api._generation_bound_history_projection("NABIL", self.cutoff, changed, self.readiness)
        self.assertNotEqual(first["generation_id"], second["generation_id"])

    def test_rejects_adjusted_or_unreviewed_rows(self):
        for field, value in (("adjustment_basis", "split_adjusted"),
                             ("price_basis_status", "verified_adjusted"),
                             ("corporate_action_status", "adjusted_verified"),
                             ("rights_status", "unverified")):
            changed = json.loads(json.dumps(self.inputs))
            changed["records"][0][field] = value
            with self.subTest(field=field):
                with self.assertRaises(api.ScopedEvidenceUnavailable):
                    api._generation_bound_history_projection("NABIL", self.cutoff, changed, self.readiness)

    def test_rejects_blocked_empty_and_duplicate_generations(self):
        with self.assertRaises(api.ScopedEvidenceUnavailable):
            api._generation_bound_history_projection(
                "NABIL", self.cutoff, self.inputs, {"review_candidate": False, "blockers": ["blocked"]})
        empty = {**self.inputs, "records": []}
        with self.assertRaises(api.ScopedEvidenceUnavailable):
            api._generation_bound_history_projection("NABIL", self.cutoff, empty, self.readiness)
        duplicate = json.loads(json.dumps(self.inputs))
        duplicate["records"].append(dict(duplicate["records"][0]))
        with self.assertRaises(api.ScopedEvidenceUnavailable):
            api._generation_bound_history_projection("NABIL", self.cutoff, duplicate, self.readiness)


    def test_freshness_is_calculated_against_the_decision_cutoff(self):
        self.assertEqual(api._classify_history_freshness("2026-11-30", self.cutoff), "FRESH")
        self.assertEqual(api._classify_history_freshness("2026-11-01", self.cutoff), "STALE")
        self.assertEqual(api._classify_history_freshness("2026-12-01", self.cutoff), "FUTURE")
        self.assertEqual(api._classify_history_freshness("not-a-date", self.cutoff), "INVALID")


class GenerationBoundHistoryHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._limit_patch = patch("app.broker_research_security.LIMIT", 1000)
        cls._limit_patch.start()
        cls._global_limit_patch = patch("app.broker_research_security.GLOBAL_LIMIT", 1000)
        cls._global_limit_patch.start()
        cls.addClassCleanup(cls._limit_patch.stop)
        cls.addClassCleanup(cls._global_limit_patch.stop)

    def test_generation_route_requires_bearer_and_sets_private_no_store(self):
        token = "synthetic-generation-history-token"
        cutoff = "2026-11-30T12:00:00Z"
        inputs = {
            "calendar_sha256": "a" * 64, "lifecycle_sha256": "b" * 64,
            "canonical_rows_sha256": "c" * 64,
            "scope": {"scope_start": "2023-11-30", "scope_end": "2026-11-30"},
            "records": [{
                "session_date": "2026-11-30", "observation_status": "traded",
                "rights_status": "approved", "adjustment_basis": "raw_unadjusted",
                "price_basis_status": "verified_unadjusted_no_actions",
                "corporate_action_status": "clear", "available_at": "2026-11-30T10:00:00Z",
                "source_sha256": "d" * 64, "evidence_id": "evidence-1",
                "ohlcv": {"open": 10, "high": 12, "low": 9, "close": 11, "volume": 100},
            }],
        }
        readiness = {"review_candidate": True, "blockers": [], "scope": inputs["scope"]}
        with (\n            patch.dict(os.environ, {"NEPSE_BROKER_RESEARCH_TOKEN": token}),\n            patch.object(api, "_load_inputs", return_value=inputs),\n            patch.object(api, "evaluate_scoped_history", return_value=readiness),\n        ):
            with TestClient(app) as client:
                payload = {"available_as_of": cutoff, "years": 3}
                denied = client.post("/v1/research/historical/NABIL", json=payload)
                self.assertEqual(denied.status_code, 401)
                success = client.post(
                    "/v1/research/historical/NABIL", json=payload,
                    headers={"Authorization": "Bearer " + token})
                self.assertEqual(success.status_code, 200, success.text)
                self.assertIn("no-store", success.headers["cache-control"])
                self.assertTrue(success.json()["generation_id"].startswith("gh1-"))
                forged = client.post(
                    "/v1/research/historical/NABIL",
                    json={**payload, "bars": [{"close": 999}], "release_id": "forged"},
                    headers={"Authorization": "Bearer " + token})
                self.assertEqual(forged.status_code, 422)



if __name__ == "__main__":
    unittest.main()
