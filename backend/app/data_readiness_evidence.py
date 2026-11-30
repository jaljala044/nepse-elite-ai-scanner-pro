"""Assemble scope-bound evidence for the fail-closed training gate."""
from __future__ import annotations

from datetime import date, datetime
import hashlib
import json
import re

from app.training_readiness import REQUIRED_GATES, coverage_passes, evaluate_training_readiness

_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _explicit_zero(value) -> bool:
    return type(value) is int and value == 0


def _aware_cutoff(value) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo is not None and parsed.utcoffset() is not None else None


def _valid_iso_date(value: str) -> bool:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _scope_digest(scope_id: str, as_of: str, session_dates: list[str],
                  source_ids: list[str]) -> str:
    payload = {
        "as_of": as_of,
        "expected_session_dates": session_dates,
        "expected_source_record_ids": source_ids,
        "scope_id": scope_id,
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(canonical).hexdigest()


def _validated_scope(manifest: dict | None) -> tuple[dict | None, str | None]:
    if not isinstance(manifest, dict) or manifest.get("reviewed") is not True:
        return None, None
    scope_id, as_of = manifest.get("scope_id"), manifest.get("as_of")
    sessions = manifest.get("expected_session_dates")
    sources = manifest.get("expected_source_record_ids")
    if not isinstance(scope_id, str) or not scope_id.strip() or _aware_cutoff(as_of) is None:
        return None, None
    if not isinstance(sessions, list) or not sessions or not all(_valid_iso_date(x) for x in sessions):
        return None, None
    if not isinstance(sources, list) or not sources or not all(
        isinstance(x, str) and x.strip() for x in sources
    ):
        return None, None
    if sessions != sorted(set(sessions)) or sources != sorted(set(sources)):
        return None, None
    digest = _scope_digest(scope_id, as_of, sessions, sources)
    if manifest.get("scope_sha256") != digest:
        return None, None
    return manifest, digest


def _available_by_cutoff(item: dict, cutoff: datetime) -> bool:
    if not isinstance(item, dict):
        return False
    available = _aware_cutoff(item.get("available_at"))
    return available is not None and available <= cutoff


def _nested_dict(item: dict, key: str) -> dict | None:
    value = item.get(key) if isinstance(item, dict) else None
    return value if isinstance(value, dict) else None


def _exact_ids(items: list[dict], field: str, expected: list[str]) -> bool:
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        return False
    values = []
    for item in items:
        value = item
        for part in field.split("."):
            value = value.get(part) if isinstance(value, dict) else None
        if not isinstance(value, str) or not value:
            return False
        values.append(value)
    return len(values) == len(set(values)) and sorted(values) == expected


def _covered_values(report: dict | None, field: str, expected: list[str]) -> list[str] | None:
    if not isinstance(report, dict):
        return None
    values = report.get(field)
    if not isinstance(values, list) or not all(isinstance(value, str) and value for value in values):
        return None
    if len(values) != len(set(values)) or not set(values).issubset(set(expected)):
        return None
    return values


def assemble_training_evidence(*, universe_report: dict | None,
                               session_reports: list[dict] | None,
                               provenance_reports: list[dict] | None,
                               ohlcv_report: dict | None,
                               broker_report: dict | None,
                               point_in_time_report: dict | None,
                               scope_manifest: dict | None = None,
                               corporate_action_reviewed: bool = False,
                               holdout_protocol_id: str | None = None,
                               historical_coverage: dict | None = None,
                               evidence_snapshot_id: str | None = None) -> dict:
    """Translate reports only when all inputs bind to one reviewed, point-in-time scope.

    A standalone percentage or non-empty subset can never establish coverage.
    The scope digest binds the exact expected sessions, source-record inventory
    and as-of cutoff. Every contributing report must echo that digest.
    """
    manifest, digest = _validated_scope(scope_manifest)
    cutoff = _aware_cutoff(manifest.get("as_of")) if manifest else None
    expected_sessions = manifest.get("expected_session_dates", []) if manifest else []
    expected_sources = manifest.get("expected_source_record_ids", []) if manifest else []

    universe_ok = bool(isinstance(universe_report, dict)
        and universe_report.get("manifest_verified") is True
        and universe_report.get("scope_sha256") == digest and digest)

    sessions = session_reports if isinstance(session_reports, list) else []
    sessions_ok = bool(manifest and _exact_ids(sessions, "session_date", expected_sessions)
        and all(item.get("status") == "verified"
                and item.get("session_state") in {"confirmed_trading_session",
                    "confirmed_exchange_closure", "exceptional_session"}
                and _available_by_cutoff(item, cutoff) for item in sessions))

    provenance = provenance_reports if isinstance(provenance_reports, list) else []
    provenance_ok = bool(manifest and _exact_ids(provenance, "capture.source_record_id", expected_sources)
        and all(_available_by_cutoff(item, cutoff) for item in provenance))
    rights_ok = provenance_ok and all(
        (_nested_dict(item, "training_eligibility") or {}).get("rights_clearance") is True
        for item in provenance
    )
    lineage_ok = provenance_ok and all(
        _SHA256.fullmatch(str((_nested_dict(item, "capture") or {}).get("payload_sha256", ""))) is not None
        and _SHA256.fullmatch(str(item.get("provenance_sha256", ""))) is not None
        for item in provenance
    )

    ohlcv_dates = _covered_values(ohlcv_report, "covered_session_dates", expected_sessions)
    ohlcv_scope_ok = bool(manifest and isinstance(ohlcv_report, dict)
        and ohlcv_report.get("scope_sha256") == digest and ohlcv_dates is not None)
    derived_ohlcv_coverage = (len(ohlcv_dates) / len(expected_sessions)) if ohlcv_scope_ok else None
    ohlcv_ok = bool(ohlcv_scope_ok and coverage_passes(derived_ohlcv_coverage, 0.98)
        and ohlcv_report.get("integrity_status") == "passed"
        and _explicit_zero(ohlcv_report.get("unresolved_exception_count")))

    broker_ids = _covered_values(broker_report, "covered_source_record_ids", expected_sources)
    broker_scope_ok = bool(manifest and isinstance(broker_report, dict)
        and broker_report.get("scope_sha256") == digest
        and broker_ids is not None and set(broker_ids) == set(expected_sources))
    broker_coverage = broker_report.get("verified_amount_coverage") if broker_scope_ok else None
    broker_ok = bool(broker_scope_ok and coverage_passes(broker_coverage, 0.95)
        and broker_report.get("identity_policy_status") == "passed"
        and _explicit_zero(broker_report.get("unresolved_identity_policy_violations")))

    pit_ok = bool(isinstance(point_in_time_report, dict) and digest
        and point_in_time_report.get("scope_sha256") == digest
        and point_in_time_report.get("leakage_status") == "passed"
        and _explicit_zero(point_in_time_report.get("future_input_count"))
        and _explicit_zero(point_in_time_report.get("premature_label_count"))
    )

    covered_history = _covered_values(historical_coverage, "covered_session_dates", expected_sessions)
    history_scope_ok = bool(manifest and isinstance(historical_coverage, dict)
        and historical_coverage.get("scope_sha256") == digest and covered_history is not None)
    history_ratio = len(covered_history) / len(expected_sessions) if history_scope_ok else None
    subset_coverage = history_ratio if history_ratio is not None else (
        historical_coverage if isinstance(historical_coverage, (int, float)) else None)

    # No authenticated scope inventory is wired into this assembler yet.
    # A caller-supplied coverage scalar or individually verified subset cannot
    # establish complete calendar or source coverage. Keep production closed.
    subset_checks = {"session_calendar_verified": sessions_ok,
                     "source_rights_cleared": rights_ok,
                     "source_lineage_complete": lineage_ok,
                     "historical_coverage_threshold_met": coverage_passes(subset_coverage, 0.98)}
    sessions_ok = rights_ok = lineage_ok = coverage_ok = False
    values = {
        "universe_verified": universe_ok,
        "session_calendar_verified": sessions_ok,
        "source_rights_cleared": rights_ok,
        "source_lineage_complete": lineage_ok,
        "ohlcv_integrity_passed": ohlcv_ok,
        "broker_identity_policy_passed": broker_ok,
        "point_in_time_leakage_checks_passed": pit_ok,
        "corporate_action_policy_reviewed": corporate_action_reviewed is True,
        "historical_coverage_threshold_met": coverage_ok,
        "holdout_protocol_defined": isinstance(holdout_protocol_id, str) and bool(holdout_protocol_id.strip()),
        "ohlcv_coverage": derived_ohlcv_coverage,
        "broker_identity_coverage": broker_coverage,
        "evidence_snapshot_id": evidence_snapshot_id,
    }
    return {
        **values,
        "scope_sha256": digest,
        "scope_valid": manifest is not None,
        "derived_gate_checks": {key: values[key] for key in REQUIRED_GATES},
        "training_readiness": evaluate_training_readiness(values),
        "unbound_subset_checks": subset_checks,
        "scope_binding_status": "BLOCKED_AUTHENTICATED_SCOPE_INVENTORY_REQUIRED",
        "policy": "unbound_evidence_is_diagnostic_only",
    }
