"""Agent 1 L5 residual T01 contract: real typed readback proof.

Request release binding, unknown status rejection, empty-bars rejection and
persisted identity/count matching are already covered by Agent 9's isolated
PR #584. This file intentionally tests only the remaining readback boundary
that #584 explicitly does not implement.
"""
from __future__ import annotations

import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from app import main


class GenerationReadbackLevel5ContractTests(unittest.TestCase):
    def setUp(self):
        self.release_id = "release-001"
        self.generation_id = "generation-001"
        self.bundle_id = "bundle-001"
        self.dataset_sha256 = "a" * 64
        self.loaded = {
            "status": "LOADED",
            "bars": [{
                "symbol": "AAA", "security_id": "000123",
                "date": "2026-12-04", "open": "100.000000000",
                "high": "105.000000000", "low": "99.000000000",
                "close": "103.000000000", "volume": "1000",
                "available_at": "2026-12-04T10:00:00+05:45",
                "evidence_id": "synthetic-evidence-1",
            }],
            "symbols": ["AAA"], "bundle_id": self.bundle_id,
            "dataset_sha256": self.dataset_sha256,
            "verdict": {
                "release_id": self.release_id,
                "generation_id": self.generation_id,
                "bundle_id": self.bundle_id,
                "admission_allowed": True,
            },
            "quarantined_rows": 0,
        }

    def valid_persistence(self):
        return {
            "status": "imported",
            "release_id": self.release_id,
            "generation_id": self.generation_id,
            "bundle_id": self.bundle_id,
            "batch_id": "batch-001",
            "records_count": 1,
            "rows_inserted": 1,
            "typed_readback_verified": True,
            "readback_release_id": self.release_id,
            "readback_generation_id": self.generation_id,
            "readback_bundle_id": self.bundle_id,
            "readback_count": 1,
            "readback_payload_sha256": self.dataset_sha256,
        }

    def invoke(self, persisted):
        request = main.GenerationImportRequest(
            bundle_json="/synthetic/bundle.json",
            release_id=self.release_id,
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
                return_value=self.loaded,
            ))
            stack.enter_context(patch("app.storage.persist_generation", persist_mock))
            response = main.import_generation(
                request, MagicMock(), authorization="Bearer synthetic"
            )
        return response, persist_mock

    def test_metadata_import_without_typed_readback_is_rejected(self):
        persisted = self.valid_persistence()
        persisted.pop("typed_readback_verified")
        persisted.pop("readback_release_id")
        persisted.pop("readback_generation_id")
        persisted.pop("readback_bundle_id")
        persisted.pop("readback_count")
        persisted.pop("readback_payload_sha256")
        with self.assertRaises(HTTPException):
            self.invoke(persisted)

    def test_readback_must_match_release_generation_bundle_count_and_digest(self):
        mutations = (
            ("readback_release_id", "release-other"),
            ("readback_generation_id", "generation-other"),
            ("readback_bundle_id", "bundle-other"),
            ("readback_count", 0),
            ("readback_payload_sha256", "0" * 64),
            ("typed_readback_verified", False),
        )
        for field, value in mutations:
            with self.subTest(field=field):
                persisted = self.valid_persistence()
                persisted[field] = value
                with self.assertRaises(HTTPException):
                    self.invoke(persisted)

    def test_boolean_readback_count_is_not_integer_proof(self):
        persisted = self.valid_persistence()
        persisted["readback_count"] = True
        with self.assertRaises(HTTPException):
            self.invoke(persisted)

    def test_idempotent_import_requires_same_readback_receipt(self):
        persisted = self.valid_persistence()
        persisted["status"] = "already_imported"
        response, _ = self.invoke(persisted)
        self.assertTrue(response["idempotent"])
        self.assertTrue(response["typed_readback_verified"])
        persisted["readback_bundle_id"] = "wrong"
        with self.assertRaises(HTTPException):
            self.invoke(persisted)

    def test_success_response_exposes_actual_typed_readback_receipt(self):
        response, persist_mock = self.invoke(self.valid_persistence())
        persist_mock.assert_called_once()
        self.assertTrue(response.get("typed_readback_verified"))
        self.assertEqual(response.get("readback_release_id"), self.release_id)
        self.assertEqual(response.get("readback_generation_id"), self.generation_id)
        self.assertEqual(response.get("readback_bundle_id"), self.bundle_id)
        self.assertEqual(response.get("readback_count"), 1)
        self.assertEqual(response.get("readback_payload_sha256"), self.dataset_sha256)
        self.assertEqual(response.get("admitted_records"), 0)
        self.assertFalse(response.get("production_activation", True))


if __name__ == "__main__":
    unittest.main()
