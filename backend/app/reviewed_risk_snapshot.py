"""Research-only bridge from signed capture review to the existing risk evaluator.

Maps all ten named qualification gates to signed risk-input and reviewed OHLCV
evidence. It never activates BUY: bronze records remain provisional until
independently verified and final, and deployment activation is a separate gate.
Configuration and attestations must be provided by the server, never HTTP.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping
import re
import hashlib
import json

from .buy_qualification import (
    _ACTIVE_POLICY_VERSION, _ALLOWED_HORIZONS, _POLICY_FRESHNESS, _REQUIRED_GATES,
    QualificationError, create_qualification_envelope,
)
from .instrument_manifest import load_pinned_security_lookup
from .reviewed_capture_readback import read_reviewed_capture
from .reviewed_capture_verification import (
    VerifiedPayloadCache, normalized_record_sha256, load_verified_ledger_snapshot,
    _read_bounded_regular_file, MAX_PROMOTION_LEDGER_BYTES, _MAX_IDENTITY_MANIFEST_BYTES,
)
from .risk_gates import evaluate_risk_gates
from .reviewed_price_features import reviewed_price_features
from .source_trust_registry import _utc

_HEX = re.compile(r"[0-9a-f]{64}")
_MAX_EVALUATION_PAYLOAD_BYTES = 128 * 1024 * 1024
_BASE_SLOTS = frozenset({
    "market_regime", "sector_participation", "candidate_classification",
    "late_stage_advance", "false_breakout", "relative_strength", "reward_risk",
    "position_concentration_pct", "corporate_action_status", "data_freshness",
    "chronology_status", "quarantine_status", "broker_identity_status",
    "execution_constraints", "liquidity",
})
_INPUT_FIELDS = frozenset({"value", "alignment", "excess_return", "metrics",
                           "reward_risk", "as_of", "turnover", "spread_pct"})


# Map only equivalent legacy checks here. Trend/structure and volume are
# separately derived from the signed, reviewed OHLCV history below; distribution
# and false-breakout flags are not substitutes for those price-derived gates.
_RESEARCH_GATE_GROUPS = {
    "data_quality": ("stale_or_invalid_data", "unresolved_chronology", "quarantined_records"),
    "market_regime": ("market_regime",),
    "sector_strength": ("sector_participation",),
    "relative_strength": ("relative_strength",),
    "broker_trust": ("unsupported_broker_identity",),
    "liquidity_execution": ("illiquidity", "execution_settlement"),
    "corporate_action": ("corporate_action_uncertainty",),
    "reward_risk": ("reward_risk",),
}
# Preserve risk checks that have no equivalent named gate. They must not
# disappear merely because the qualification vocabulary is narrower.
_UNMAPPED_RISK_CHECKS = ("distribution_risk", "late_stage_advance",
                         "false_breakout", "position_concentration",
                         "fundamental_valuation_evidence")

# Bind every BUY prerequisite to the exact signed capture slots that support it.
# The legacy evaluator remains authoritative for its existing checks; price-only
# gates are derived from the verified OHLCV history and its reviewed session calendar.
_GATE_LEGACY_GROUPS = {
    "data_quality": ("stale_or_invalid_data", "unresolved_chronology",
                     "quarantined_records"),
    "market_regime": ("market_regime",),
    "sector_strength": ("sector_participation",),
    "relative_strength": ("relative_strength",),
    "broker_trust": ("unsupported_broker_identity",),
    "liquidity_execution": ("illiquidity", "execution_settlement"),
    "corporate_action": ("corporate_action_uncertainty",),
    "reward_risk": ("reward_risk",),
}
_GATE_SOURCE_SLOTS = {
    "data_quality": ("data_freshness", "chronology_status",
                     "quarantine_status", "price_history"),
    "market_regime": ("market_regime",),
    "sector_strength": ("sector_participation",),
    "trend_structure": ("price_history",),
    "relative_strength": ("relative_strength",),
    "volume_confirmation": ("price_history",),
    "broker_trust": ("broker_identity_status",),
    "liquidity_execution": ("liquidity", "execution_constraints"),
    "corporate_action": ("corporate_action_status",),
    "reward_risk": ("reward_risk",),
}
_PRICE_HISTORY_GATES = frozenset({
    "data_quality", "trend_structure", "volume_confirmation",
})


def _combine_gate_statuses(statuses: list[str]) -> str:
    """Combine source checks without turning missing or invalid checks into passes."""
    allowed = {"pass", "warn", "block", "unavailable"}
    if not statuses or any(status not in allowed for status in statuses):
        return "unavailable"
    if "block" in statuses:
        return "block"
    if "unavailable" in statuses:
        return "unavailable"
    if "warn" in statuses:
        return "warn"
    return "pass"


def _map_bound_named_gates(legacy: dict, price_features: dict | None,
                           refs: list[dict]) -> dict:
    """Map signed source checks into the exact qualification gate vocabulary.

    A gate can be trusted only when its source records passed signed readback,
    every legacy prerequisite is authenticated, and history-derived gates have
    current, complete, independently verified session coverage. This maps
    evidence; it does not activate production or authorize a recommendation.
    """
    legacy_gates = legacy.get("gates", {}) if isinstance(legacy, dict) else {}
    refs_by_slot = {
        ref.get("slot"): ref for ref in refs if isinstance(ref, dict)
    }
    price_checks = (
        price_features.get("research_checks", {})
        if isinstance(price_features, dict) else {}
    )
    history_ref = refs_by_slot.get("price_history")
    history_verified = (
        isinstance(price_features, dict)
        and price_features.get("session_coverage_status") == "current"
        and isinstance(history_ref, dict)
        and isinstance(history_ref.get("record_id"), str)
        and _HEX.fullmatch(history_ref["record_id"]) is not None
        and isinstance(history_ref.get("raw_sha256"), str)
        and _HEX.fullmatch(history_ref["raw_sha256"]) is not None
        and isinstance(history_ref.get("normalized_sha256"), str)
        and _HEX.fullmatch(history_ref["normalized_sha256"]) is not None
    )
    global_eligible = legacy.get("eligible") is True
    global_trusted = legacy.get("trusted_eligible") is True
    mapped = {}

    for name in _REQUIRED_GATES:
        legacy_names = _GATE_LEGACY_GROUPS.get(name, ())
        supporting = {}
        statuses = []
        for legacy_name in legacy_names:
            item = legacy_gates.get(legacy_name)
            status = item.get("status") if isinstance(item, dict) else "unavailable"
            supporting[legacy_name] = status
            statuses.append(status)
        if name in _PRICE_HISTORY_GATES:
            status = price_checks.get(name, "unavailable")
            supporting["price_history:" + name] = status
            statuses.append(status)
            if not history_verified:
                supporting["price_history:coverage"] = "unavailable"
                statuses.append("unavailable")

        source_slots = _GATE_SOURCE_SLOTS[name]
        source_refs = [refs_by_slot[slot] for slot in source_slots
                       if slot in refs_by_slot]
        if len(source_refs) != len(source_slots):
            statuses.append("unavailable")
        research_status = _combine_gate_statuses(statuses)

        # Sector participation may warn when alignment is improving but excess
        # return is not yet positive; the risk evaluator treats that as a warning.
        # Trend, structure, volume and data-quality gates require an explicit pass.
        status_eligible = (
            research_status == "pass"
            or (name == "sector_strength" and research_status == "warn")
        )
        eligible = status_eligible and global_eligible
        trusted_eligible = (
            eligible and global_trusted
            and (name not in _PRICE_HISTORY_GATES or history_verified)
        )
        gate = {
            "status": research_status,
            "research_status": research_status,
            "production_status": "not_activated",
            "eligible": eligible,
            "trusted_eligible": trusted_eligible,
            "source_slots": list(source_slots),
            "source_record_ids": [ref["record_id"] for ref in source_refs],
            "source_sha256s": [ref["raw_sha256"] for ref in source_refs],
            "supporting_checks": supporting,
            "global_risk_eligible": global_eligible,
            "global_risk_trusted_eligible": global_trusted,
        }
        if name in _PRICE_HISTORY_GATES and history_ref is not None:
            gate["price_history_record_id"] = history_ref["record_id"]
            gate["price_history_normalized_sha256"] = history_ref["normalized_sha256"]
        mapped[name] = gate
    return mapped


def _describe_named_gates(legacy: dict) -> dict:
    """Explain legacy coverage without setting any production eligibility."""
    checks = legacy.get("gates", {})
    out = {}
    for name in _REQUIRED_GATES:
        group = _RESEARCH_GATE_GROUPS.get(name, ())
        states = {key: checks.get(key, {}).get("status", "unavailable") for key in group}
        if not group:
            status = "unavailable"
        elif "block" in states.values():
            status = "block"
        elif any(value not in {"pass", "warn"} for value in states.values()):
            status = "unavailable"
        elif "warn" in states.values():
            status = "warn"
        else:
            status = "pass"
        out[name] = {
            "research_status": status, "legacy_checks": states,
            "production_status": "unavailable",
            "eligible": False, "trusted_eligible": False,
        }
    return out


def _denied(reason: str) -> dict:
    return {
        "decision": "NO_TRADE", "production_eligible": False,
        "buy_authorized": False, "research_only": True,
        "reason": reason, "legacy_risk_result": None, "evidence": [],
        "named_gate_status": {name: "unavailable" for name in _REQUIRED_GATES},
        "named_gate_research": _describe_named_gates({}),
        "unmapped_risk_checks": {},
    }


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _verified_open_session_days(session_calendar: Mapping | None,
                                  cutoff: datetime) -> set[str]:
    if not isinstance(session_calendar, Mapping):
        return set()
    nepal_day = cutoff.astimezone(
        timezone(timedelta(hours=5, minutes=45))).date()
    eligible: set[str] = set()
    for raw_day, evidence in session_calendar.items():
        if not isinstance(evidence, Mapping) or evidence.get("status") not in {
            "verified_open", "verified_exceptional_open",
        }:
            continue
        day = None
        try:
            if isinstance(raw_day, datetime):
                day = raw_day.date()
            elif isinstance(raw_day, date):
                day = raw_day
            elif isinstance(raw_day, str):
                day = date.fromisoformat(raw_day)
                if day.isoformat() != raw_day:
                    continue
            else:
                continue
            source_id = evidence.get("source_id")
            raw_digest = evidence.get("raw_evidence_sha256")
            verified_at = _utc(evidence.get("verified_at_utc"), "verified_at_utc")
            if (not isinstance(source_id, str) or not source_id.strip()
                    or not isinstance(raw_digest, str) or not _HEX.fullmatch(raw_digest)
                    or verified_at > cutoff):
                continue
        except (TypeError, ValueError, OverflowError):
            continue
        # Same-day sessions are not assumed complete without a trusted
        # exchange close timestamp; only prior verified sessions qualify.
        if day < nepal_day:
            eligible.add(day.isoformat())
    return eligible



def _unresolved_open_session_days(session_calendar: Mapping | None,
                                  cutoff: datetime) -> set[str]:
    """Keep an open date unresolved when its evidence was not verified by cutoff."""
    if not isinstance(session_calendar, Mapping):
        return set()
    nepal_day = cutoff.astimezone(
        timezone(timedelta(hours=5, minutes=45))).date()
    unresolved: set[str] = set()
    open_statuses = {
        "verified_open", "verified_exceptional_open", "project_accepted_open",
    }
    for raw_day, evidence in session_calendar.items():
        if not isinstance(evidence, Mapping) or evidence.get("status") not in open_statuses:
            continue
        try:
            if isinstance(raw_day, datetime):
                day = raw_day.date()
            elif isinstance(raw_day, date):
                day = raw_day
            elif isinstance(raw_day, str):
                day = date.fromisoformat(raw_day)
                if day.isoformat() != raw_day:
                    continue
            else:
                continue
            if day >= nepal_day:
                continue
            if evidence.get("status") == "project_accepted_open":
                unresolved.add(day.isoformat())
                continue
            verified_at = _utc(evidence.get("verified_at_utc"), "verified_at_utc")
            if verified_at > cutoff:
                unresolved.add(day.isoformat())
        except (TypeError, ValueError, OverflowError):
            if day is not None:
                unresolved.add(day.isoformat())
    return unresolved


def _latest_verified_open_session(session_calendar: Mapping | None,
                                   cutoff: datetime) -> str | None:
    eligible = _verified_open_session_days(session_calendar, cutoff)
    return max(eligible) if eligible else None

def evaluate_reviewed_risk_snapshot(
    *, symbol: str, horizon: str, decision_cutoff: str, record_ids: list[str],
    manifest_path: str | Path, manifest_sha256: str,
    database_path: str | Path, capture_root: str | Path,
    registry: dict[str, Any], registry_sha256: str,
    ledger_path: str | Path, ledger_head: str, ledger_sha256: str,
    reviewer_keys: dict[str, bytes],
    attestations: Mapping[str, Mapping[str, Any]],
    session_calendar: Mapping | None = None,
) -> dict:
    """Resolve signed, explicitly named evidence and reuse existing gate math.

    A record ID selects a stored reviewed row, not its slot or trust tier.
    The signed validation must expressly attest the slot and its review status.
    A verified raw capture is not itself a production recommendation input.
    """
    try:
        if horizon not in _ALLOWED_HORIZONS:
            return _denied("unsupported_horizon")
        cutoff = _utc(decision_cutoff, "decision_cutoff")
        now = _utc_now()
        if cutoff > now:
            return _denied("future_cutoff")
        latest_verified_session = _latest_verified_open_session(session_calendar, cutoff)
        if not isinstance(symbol, str) or not symbol.strip():
            return _denied("invalid_symbol")
        if (not isinstance(record_ids, list) or not record_ids
                or any(not isinstance(rid, str) or not _HEX.fullmatch(rid)
                       for rid in record_ids)
                or len(set(record_ids)) != len(record_ids)):
            return _denied("invalid_or_duplicate_record_ids")
        record_ids = tuple(record_ids)
        # Freeze selected attestations before invoking any external reader.
        attestations = {rid: deepcopy(attestations.get(rid)) for rid in record_ids}
        allowed_slots = _BASE_SLOTS | (
            {"fundamental_evidence"} if horizon == "investment" else set()
        )
        if len(record_ids) not in (len(allowed_slots), len(allowed_slots) + 1):
            return _denied("incomplete_gate_inputs")
        identity = load_pinned_security_lookup(
            manifest_path, trusted_sha256=manifest_sha256,
            decision_cutoff=decision_cutoff,
        )(symbol.strip().upper())
        if not identity:
            return _denied("canonical_identity_unavailable")
        canonical_symbol = identity["symbol"]
        security_id = identity["security_id"]
        inputs = {}
        refs = []
        envelope_records = {}
        # One digest-verified immutable raw buffer per physical capture for
        # this evaluation; distinct objects are bounded to 128 MiB aggregate.
        payload_cache = VerifiedPayloadCache()
        price_features = None
        # Copy server-held context to avoid aliasing mutable caller objects.
        registry = deepcopy(registry)
        reviewer_keys = dict(reviewer_keys)
        try:
            ledger_snapshot = load_verified_ledger_snapshot(
                ledger_path, trusted_ledger_sha256=ledger_sha256,
                trusted_ledger_head=ledger_head,
            )
        except (OSError, ValueError, TypeError, AttributeError):
            return _denied("reviewed_capture_unavailable")
        for rid in record_ids:
            attestation = deepcopy(attestations.get(rid))
            if not isinstance(attestation, dict):
                return _denied("review_attestation_missing")
            validation = attestation.get("validation")
            if not isinstance(validation, dict):
                return _denied("review_attestation_invalid")
            slot = validation.get("risk_gate_slot")
            if (not isinstance(slot, str) or slot not in (allowed_slots | {"price_history"})
                    or slot in inputs or (slot == "price_history" and price_features is not None)
                    or validation.get("risk_gate_input_status") != "verified"):
                return _denied("gate_slot_not_uniquely_reviewed")
            capture = read_reviewed_capture(
                rid, database_path=database_path, capture_root=capture_root,
                validation=validation, registry=registry,
                trusted_registry_sha256=registry_sha256,
                ledger_path=ledger_path, trusted_ledger_head=ledger_head,
                trusted_ledger_sha256=ledger_sha256, reviewer_keys=reviewer_keys,
                expected_symbol=canonical_symbol, expected_security_id=security_id,
                expected_horizon=horizon, expected_cutoff=decision_cutoff,
                expected_policy_version=_ACTIVE_POLICY_VERSION,
                decision_id=attestation.get("decision_id"),
                _ledger_snapshot=ledger_snapshot,
                _payload_cache=payload_cache,
                _max_total_payload_bytes=_MAX_EVALUATION_PAYLOAD_BYTES,
            )
            if capture is None:
                return _denied("reviewed_capture_unavailable")
            record, raw_payload = capture
            normalized_bytes = json.dumps(
                record, sort_keys=True, separators=(",", ":"),
                ensure_ascii=False, allow_nan=False,
            ).encode("utf-8")
            normalized_digest = normalized_record_sha256(record)
            envelope_records[rid] = {
                **deepcopy(record),
                "payload_bytes": raw_payload,
                "normalized_record_bytes": normalized_bytes,
                "normalized_record_sha256": normalized_digest,
            }
            if record.get("risk_gate_slot") != slot:
                return _denied("signed_slot_mismatch")
            if slot == "price_history" and record.get("record_type") != "ohlcv":
                return _denied("price_history_requires_ohlcv_record")
            available = _utc(record["available_at"], "available_at")
            raw_session_date = record.get("session_date")
            try:
                signed_session_date = date.fromisoformat(raw_session_date)
                if signed_session_date.isoformat() != raw_session_date:
                    raise ValueError
            except (TypeError, ValueError, OverflowError):
                return _denied("invalid_signed_session_date")
            cutoff_local_day = cutoff.astimezone(
                timezone(timedelta(hours=5, minutes=45))).date()
            if signed_session_date > cutoff_local_day:
                return _denied("signed_session_date_after_cutoff")
            if (available > cutoff or available > now
                    or now - available > _POLICY_FRESHNESS[_ACTIVE_POLICY_VERSION]):
                return _denied("stale_or_future_gate_input")
            if slot == "price_history":
                price_features = reviewed_price_features(
                    record, symbol=canonical_symbol, security_id=security_id,
                    cutoff=decision_cutoff,
                    latest_verified_session=latest_verified_session,
                    verified_sessions=_verified_open_session_days(
                        session_calendar, cutoff),
                    unresolved_open_sessions=_unresolved_open_session_days(
                        session_calendar, cutoff),
                )
            data = record.get("risk_gate_input")
            if slot != "price_history" and (not isinstance(data, dict) or not data
                    or not set(data) <= _INPUT_FIELDS):
                return _denied("invalid_gate_input_schema")
            # Only the verified bridge stamps trust. Never copy inline
            # status, eligibility, or trust-tier labels from evidence inputs.
            if slot != "price_history":
                inputs[slot] = {
                    **deepcopy(data), "status": "verified",
                    "trust_tier": "authenticated_store",
                    "available_at": record["available_at"],
                    "session_date": signed_session_date.isoformat(),
                }
            refs.append({
                "slot": slot, "record_id": rid,
                "session_date": signed_session_date.isoformat(),
                "raw_sha256": record["source_payload_sha256"],
                "normalized_sha256": normalized_record_sha256(record),
                "promotion_decision_id": validation["decision_id"],
                "validation_id": validation["validation_id"],
                "reviewer": validation["reviewer"],
                "validated_at": validation["validated_at"],
            })
        if set(inputs) != allowed_slots:
            return _denied("incomplete_gate_inputs")
        legacy = evaluate_risk_gates(
            inputs, horizon=horizon, as_of=decision_cutoff,
            require_authenticated=True, requires_broker_evidence=True,
        )
        # Recheck the pinned ledger after all reads; do not return a mixed
        # snapshot if a promotion/revocation arrived during evaluation.
        if hashlib.sha256(_read_bounded_regular_file(ledger_path, limit=MAX_PROMOTION_LEDGER_BYTES)).hexdigest() != ledger_sha256:
            return _denied("promotion_snapshot_changed")
        if hashlib.sha256(_read_bounded_regular_file(manifest_path, limit=_MAX_IDENTITY_MANIFEST_BYTES)).hexdigest() != manifest_sha256:
            return _denied("identity_snapshot_changed")
        # Map every required qualification gate to its exact signed evidence
        # slots. The map remains research-only; canonical finality and production
        # activation are separate gates and are not inferred here.
        named = _map_bound_named_gates(legacy, price_features, refs)
        # Exercise the real qualification boundary using original stored
        # bytes and unchanged authoritative statuses. Research review is
        # NOT final certification; no envelope should issue from bronze.
        def resolve_gates(symbol, security_id, horizon, records):
            binding = {
                "symbol": symbol, "security_id": security_id, "horizon": horizon,
                "decision_cutoff": decision_cutoff, "policy_version": _ACTIVE_POLICY_VERSION,
                "evidence_record_ids": tuple(record_ids),
                "evidence_sha256s": tuple(r["source_payload_sha256"] for r in records),
                "evidence_normalized_sha256s": tuple(
                    r["normalized_record_sha256"] for r in records
                ),
            }
            return {name: {**gate, **binding} for name, gate in named.items()}

        try:
            create_qualification_envelope(
                requested_symbol=canonical_symbol, requested_horizon=horizon,
                decision_cutoff=decision_cutoff, evidence_record_ids=list(record_ids),
                canonical_security_lookup=lambda symbol: identity if symbol == canonical_symbol else None,
                evidence_record_lookup=envelope_records.get, resolve_named_gates=resolve_gates,
            )
            qualification_reason = "unexpected_envelope_withheld"
        except QualificationError as exc:
            qualification_reason = str(exc)
        # The envelope check can itself take time: verify the pinned ledger
        # again after it returns, before publishing any research results.
        if hashlib.sha256(_read_bounded_regular_file(
                ledger_path, limit=MAX_PROMOTION_LEDGER_BYTES)).hexdigest() != ledger_sha256:
            return _denied("promotion_snapshot_changed")
        if hashlib.sha256(_read_bounded_regular_file(
                manifest_path, limit=_MAX_IDENTITY_MANIFEST_BYTES)).hexdigest() != manifest_sha256:
            return _denied("identity_snapshot_changed")
        # No descriptive status can confer production authorization.
        return {
            **_denied("production_gate_mapping_not_qualified"),
            "symbol": canonical_symbol, "security_id": security_id,
            "horizon": horizon, "decision_cutoff": decision_cutoff,
            "policy_version": _ACTIVE_POLICY_VERSION,
            "manifest_sha256": manifest_sha256,
            "registry_sha256": registry_sha256,
            "ledger_head": ledger_head, "ledger_sha256": ledger_sha256,
            "legacy_risk_result": legacy, "evidence": refs,
            "reviewed_price_features": price_features,
            "latest_verified_session": latest_verified_session,
            # The HTTP boundary accepts a bounded status map only. Keep richer
            # evidence bindings private to the internal snapshot result.
            "named_gate_research": {
                name: gate["research_status"] for name, gate in named.items()
            },
            "named_gate_details": named,
            "qualification_status": "withheld",
            "qualification_reason": qualification_reason,
            "unmapped_risk_checks": {
                name: legacy["gates"][name] for name in _UNMAPPED_RISK_CHECKS
                if name in legacy["gates"]
            },
        }
    except (AttributeError, KeyError, OSError, TypeError, ValueError, OverflowError, RecursionError):
        return _denied("invalid_review_configuration_or_evidence")
