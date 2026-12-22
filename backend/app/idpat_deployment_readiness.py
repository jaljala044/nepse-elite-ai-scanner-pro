"""Load deployment-owned IDPAT evidence configuration for API readiness.

The HTTP caller supplies only a decision cutoff. Registry paths, registry hash,
and artifact root are deployment configuration; client JSON cannot attest data.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from .idpat_trusted_gate_bridge import derive_idpat_gates_from_trusted_store
from .trusted_artifact_store import TrustedArtifactStore, strict_json_loads, resolve_artifact_path, read_regular_artifact
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo


def validate_cutoff(decision_date: str, decision_time: str) -> None:
    day = date.fromisoformat(decision_date)
    cutoff = datetime.fromisoformat(decision_time.replace("Z", "+00:00"))
    if cutoff.tzinfo is None or cutoff.utcoffset() is None:
        raise ValueError("invalid_decision_cutoff")
    try:
        local_date = cutoff.astimezone(ZoneInfo("Asia/Kathmandu")).date()
        cutoff_utc = cutoff.astimezone(timezone.utc)
    except OverflowError:
        raise ValueError("decision_time_out_of_range") from None
    if local_date != day or cutoff_utc > datetime.now(timezone.utc):
        raise ValueError("invalid_decision_cutoff")


def load_deployment_idpat_gate_readiness(*, decision_date, decision_time, environ=None, offline_diagnostics=False):
    validate_cutoff(decision_date, decision_time)
    env = os.environ if environ is None else environ
    required = (
        "NEPSE_TRUSTED_ARTIFACT_ROOT",
        "NEPSE_TRUSTED_ARTIFACT_REGISTRY",
        "NEPSE_TRUSTED_ARTIFACT_REGISTRY_SHA256",
    )
    missing = [key for key in required if not str(env.get(key, "")).strip()]
    if missing:
        return {
            "status": "blocked",
            "reason": "trusted_artifact_deployment_configuration_missing",
            "missing_configuration": missing,
            "blocked_gates": ["all:trusted_deployment_configuration_unavailable"],
            "gates": {},
            "production_enabled": False,
        }
    try:
        root = resolve_artifact_path(Path(env["NEPSE_TRUSTED_ARTIFACT_ROOT"]))
        registry_path = resolve_artifact_path(Path(env["NEPSE_TRUSTED_ARTIFACT_REGISTRY"]))
        if not root.is_dir():
            raise ValueError("trusted_artifact_root_not_directory")
        if not registry_path.is_file():
            raise ValueError("trusted_artifact_registry_not_file")
        raw = read_regular_artifact(registry_path, max_bytes=1024 * 1024)
        expected = str(env["NEPSE_TRUSTED_ARTIFACT_REGISTRY_SHA256"]).lower()
        actual = hashlib.sha256(raw).hexdigest()
        if len(expected) != 64 or actual != expected:
            raise ValueError("trusted_artifact_registry_sha256_mismatch")
        registry = strict_json_loads(raw, exact_numbers=True)
        if not isinstance(registry, dict):
            raise ValueError("trusted_artifact_registry_must_be_object")
        max_age_days = int(env.get("NEPSE_TRUSTED_ARTIFACT_MAX_AGE_DAYS", "7"))
        if not 0 <= max_age_days <= 7:
            raise ValueError("trusted_artifact_max_age_invalid")
        store = TrustedArtifactStore(
            root, registry,
            max_age_days=max_age_days, max_payload_bytes=16 * 1024 * 1024,
        )
        result = derive_idpat_gates_from_trusted_store(
            store, decision_date=str(decision_date), decision_time=decision_time,
            offline_diagnostics=offline_diagnostics,
        )
        result["deployment_registry_sha256"] = actual
        result["deployment_configured"] = True
        return result
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError) as exc:
        safe_reasons = {
            "trusted_artifact_registry_sha256_mismatch",
            "trusted_artifact_registry_must_be_object",
            "trusted_artifact_max_age_invalid",
            "duplicate_json_key", "nonfinite_json_constant", "payload_nesting_too_deep",
        }
        if offline_diagnostics:
            safe_reasons.update({
                "artifact_path_unavailable", "artifact_not_regular_file",
                "artifact_size_limit_exceeded", "trusted_artifact_root_not_directory",
                "trusted_artifact_registry_not_file",
            })
        return {
            "status": "blocked",
            "reason": str(exc) if str(exc) in safe_reasons else "trusted_artifact_configuration_invalid",
            "blocked_gates": ["all:trusted_artifact_configuration_invalid"],
            "gates": {},
            "production_enabled": False,
            "deployment_configured": False,
        }
