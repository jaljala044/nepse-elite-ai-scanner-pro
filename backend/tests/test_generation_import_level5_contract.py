"""Agent 1 L5 T01 regression contract for generation import.

The tests call the FastAPI endpoint with deterministic in-memory fakes. They
do not replace Agent 9's typed persistence implementation or use an owner DB.
"""
from __future__ import annotations

import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from app import main


class GenerationImportLevel5ContractTests(unittest.TestCase):
    def setUp(self):
        self.release_id = "release-001"
        self.generation_id = "generation-001"
        self.bundle_id = "bundle-001"
        self.dataset_sha256 = "a" * 64
        self.loaded = {
            "status": "LOADED",
            "bars": [{
                "symbol": "AAA",
                "security_id": "000123",
                "date": "2026-12-04",
                "open": "100.000000000",
                "high": "105.000000000",
                "low": "99.000000000",
                "close": "103.000000000",
                "volume": "1000",
                "available_at": "2026-12-04T10:00:00+05:45",
                "evidence_id": "synthetic-evidence-1",
            }],
            "symbols": ["AAA"],
            "bundle_id": self.bundle_id,
            "dataset_sha256": self.dataset_sha256,
            "verdict": {
                "release_id": self.release_id,
                "generation_id": self.generation_id,
                "bundle_id": self.bundle_id,
                "admission_allowed": True,
            },
            "quarantined_rows": 0,
        }

    def invoke(self, persisted, request_release_id=None, loaded=None):
        request = main.GenerationImportRequest(
            bundle_json="/synthetic/bundle.json",
            release_id=request_release_id,
            decision_cutoff="2026-12-04T15:00:00+05:45",
        )
        persist_mock = MagicMock(return_value=persisted)
        with ExitStack() as stack:
            stack.enter_context(patch.object(main, "_operator_or_401"))
            stack.enter_context(patch("app.private_accounts.principal"))
            stack.enter_context(patch(
                "app.research_trust.resolve_confined_bundle_path",
                return_value=(Path("/synthetic/bundle.json"), None),
            ))
            stack.enter_context(patch.object(
                main, "_validated_decision_cutoff",
                return_value="2026-12-04T15:00:00+05:45",
            ))
            stack.enter_context(patch.object(
                main, "load_certified_ohlcv_bars",
                return_value=loaded or self.loaded,
            ))
            stack.enter_context(patch(
                "app.storage.persist_generation", persist_mock
            ))
            response = main.import_generation(
                request, MagicMock(), authorization="Bearer synthetic"
            )
        return response, persist_mock

    def valid_persisted(self):
        return {
            "status": "imported",
            "release_id": self.release_id,
            "generation_id": self.generation_id,
            "bundle_id": self.bundle_id,
            "batch_id": "batch-001",
            "records_count": 1,
            "rows_inserted": 1,
            "typed_readback_verified": True,
            "readback_count": 1,
            "readback_payload_sha256": self.dataset_sha256,
        }

    def test_request_release_id_must_match_verified_bundle_before_persist(self):
        persisted = self.valid_persisted()
        with self.assertRaises(HTTPException):
            self.invoke(persisted, request_release_id="release-attacker")
        # Binding must fail before any typed write can be attempted.

    def test_missing_request_release_id_fails_closed(self):
        with self.assertRaises(HTTPException):
            self.invoke(self.valid_persisted(), request_release_id=None)

    def test_unknown_persistence_status_is_never_reported_as_success(self):
        unknown = self.valid_persisted()
        unknown["status"] = "MAYBE_IMPORTED"
        with self.assertRaises(HTTPException):
            self.invoke(unknown, request_release_id=self.release_id)

    def test_imported_status_without_verified_typed_readback_is_rejected(self):
        no_readback = self.valid_persisted()
        no_readback["typed_readback_verified"] = False
        with self.assertRaises(HTTPException):
            self.invoke(no_readback, request_release_id=self.release_id)

    def test_readback_count_must_match_reported_records_count(self):
        wrong_count = self.valid_persisted()
        wrong_count["readback_count"] = 0
        with self.assertRaises(HTTPException):
            self.invoke(wrong_count, request_release_id=self.release_id)

    def test_persisted_release_and_generation_must_match_verified_bundle(self):
        mismatched = self.valid_persisted()
        mismatched["release_id"] = "release-other"
        with self.assertRaises(HTTPException):
            self.invoke(mismatched, request_release_id=self.release_id)

        mismatched_generation = self.valid_persisted()
        mismatched_generation["generation_id"] = "generation-other"
        with self.assertRaises(HTTPException):
            self.invoke(mismatched_generation, request_release_id=self.release_id)

    def test_success_response_requires_positive_verified_readback_and_bound_identity(self):
        response, persist_mock = self.invoke(
            self.valid_persisted(), request_release_id=self.release_id
        )
        persist_mock.assert_called_once()
        self.assertEqual(response.get("release_id"), self.release_id)
        self.assertEqual(response.get("generation_id"), self.generation_id)
        self.assertEqual(response.get("bundle_id"), self.bundle_id)
        self.assertEqual(response.get("records"), 1)
        self.assertTrue(response.get("typed_readback_verified"))
        self.assertEqual(response.get("readback_count"), 1)
        self.assertEqual(response.get("admitted_records"), 0)
        self.assertFalse(response.get("production_activation", True))


if __name__ == "__main__":
    unittest.main()
