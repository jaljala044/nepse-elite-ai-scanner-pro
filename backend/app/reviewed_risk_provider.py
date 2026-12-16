"""Deployment-owned research provider; never authorizes recommendations.

Only an explicitly installed server configuration can read reviewed evidence.
No automatic environment discovery, credentials in HTTP, or bronze promotion.
"""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from typing import Any

from .v31_orchestrator import evaluate_reviewed_candidate


class ReviewedRiskProvider:
    """Own a private copy of trusted deployment configuration.

    Installation is an internal startup operation, not an HTTP action.
    The deployment operator must independently approve the pins and keys.
    """
    def __init__(self, *, manifest_path: Path, manifest_sha256: str,
                 database_path: Path, capture_root: Path,
                 registry: dict, registry_sha256: str,
                 ledger_path: Path, ledger_head: str, ledger_sha256: str,
                 reviewer_keys: dict[str, bytes], attestations: dict):
        self._config = deepcopy(dict(
            manifest_path=manifest_path, manifest_sha256=manifest_sha256,
            database_path=database_path, capture_root=capture_root,
            registry=registry, registry_sha256=registry_sha256,
            ledger_path=ledger_path, ledger_head=ledger_head,
            ledger_sha256=ledger_sha256, reviewer_keys=reviewer_keys,
            attestations=attestations,
        ))

    def evaluate(self, *, symbol: str, horizon: str, decision_cutoff: str,
                 record_ids: list[str]) -> dict[str, Any]:
        selected_ids = tuple(record_ids)
        # Keep the deployment-wide catalog private, but copy only attestations
        # used by this bounded evaluation. Missing IDs remain missing so the
        # snapshot evaluator denies them rather than silently substituting.
        selected = {
            record_id: self._config["attestations"][record_id]
            for record_id in selected_ids
            if record_id in self._config["attestations"]
        }
        request_config = {
            key: value for key, value in self._config.items()
            if key != "attestations"
        }
        request_config["attestations"] = deepcopy(selected)
        return evaluate_reviewed_candidate(
            symbol=symbol, horizon=horizon, decision_cutoff=decision_cutoff,
            record_ids=list(selected_ids), **request_config,
        )
