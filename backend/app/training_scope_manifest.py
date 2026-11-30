"""Build and independently approve immutable training evidence scopes.

A generated scope is only a proposal. Approval requires an HMAC attestation
from a reviewer-controlled secret; a boolean reviewed flag is not trusted.
"""
from __future__ import annotations

from datetime import date, datetime
import hashlib
import hmac
import json


def _timestamp(value: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError("timestamp must be ISO-8601 text")
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("timestamp must include a timezone")
    return parsed


def _canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode()


def report_inventory_sha256(rows: list[dict], identity_field: str) -> str:
    """Hash complete report rows in deterministic identity order."""
    if not isinstance(rows, list) or not rows or not all(isinstance(row, dict) for row in rows):
        raise ValueError("non-empty report mapping list is required")
    if identity_field == "source_record_id":
        identities = [row.get("capture", {}).get("source_record_id")
                      if isinstance(row.get("capture"), dict) else None for row in rows]
    else:
        identities = [row.get(identity_field) for row in rows]
    if not all(isinstance(value, str) and value.strip() for value in identities):
        raise ValueError("report identity fields must be non-empty strings")
    if len(identities) != len(set(identities)):
        raise ValueError("duplicate report identities are not allowed")
    ordered = [row for _, row in sorted(zip(identities, rows), key=lambda pair: pair[0])]
    return hashlib.sha256(_canonical(ordered)).hexdigest()


def scope_payload(scope_id: str, as_of: str, session_dates: list[str],
                 source_ids: list[str], session_reports_sha256: str,
                 provenance_reports_sha256: str) -> dict:
    return {
        "as_of": as_of,
        "expected_session_dates": session_dates,
        "expected_source_record_ids": source_ids,
        "scope_id": scope_id,
        "session_reports_sha256": session_reports_sha256,
        "provenance_reports_sha256": provenance_reports_sha256,
    }


def scope_sha256(scope_id: str, as_of: str, session_dates: list[str],
                 source_ids: list[str], session_reports_sha256: str,
                 provenance_reports_sha256: str) -> str:
    return hashlib.sha256(_canonical(scope_payload(
        scope_id, as_of, session_dates, source_ids,
        session_reports_sha256, provenance_reports_sha256))).hexdigest()


def build_training_scope_proposal(*, scope_id: str, as_of: str,
                                  session_reports: list[dict],
                                  provenance_reports: list[dict]) -> dict:
    """Derive exact expected inventories from upstream verified reports.

    This function does not certify those reports or approve the resulting scope.
    """
    cutoff = _timestamp(as_of)
    if not isinstance(scope_id, str) or not scope_id.strip():
        raise ValueError("scope_id is required")
    if not isinstance(session_reports, list) or not session_reports:
        raise ValueError("verified session reports are required")
    if not isinstance(provenance_reports, list) or not provenance_reports:
        raise ValueError("provenance reports are required")

    sessions = []
    for row in session_reports:
        if not isinstance(row, dict) or row.get("status") != "verified":
            raise ValueError("every session row must be a verified mapping")
        if row.get("session_state") not in {
            "confirmed_trading_session", "confirmed_exchange_closure", "exceptional_session"
        }:
            raise ValueError("unsupported or unverified session state")
        day = row.get("session_date")
        if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
            raise ValueError("session_date must be a canonical ISO date")
        if _timestamp(row.get("available_at")) > cutoff:
            raise ValueError("future-available session evidence cannot enter the scope")
        sessions.append(day)

    sources = []
    for row in provenance_reports:
        if not isinstance(row, dict) or not isinstance(row.get("capture"), dict):
            raise ValueError("every provenance row must include capture metadata")
        source_id = row["capture"].get("source_record_id")
        if not isinstance(source_id, str) or not source_id.strip():
            raise ValueError("source_record_id is required")
        if _timestamp(row.get("available_at")) > cutoff:
            raise ValueError("future-available source evidence cannot enter the scope")
        sources.append(source_id)

    sessions = sorted(sessions)
    sources = sorted(sources)
    if len(sessions) != len(set(sessions)):
        raise ValueError("duplicate session dates are not allowed")
    if len(sources) != len(set(sources)):
        raise ValueError("duplicate source record IDs are not allowed")

    session_hash = report_inventory_sha256(session_reports, "session_date")
    provenance_hash = report_inventory_sha256(provenance_reports, "source_record_id")
    payload = scope_payload(scope_id, as_of, sessions, sources, session_hash, provenance_hash)
    return {
        **payload,
        "session_reports_sha256": session_hash,
        "provenance_reports_sha256": provenance_hash,
        "scope_sha256": hashlib.sha256(_canonical(payload)).hexdigest(),
        "review_status": "review_required",
        "reviewed": False,
        "proposal_policy": "derived_from_explicit_verified_reports_no_auto_approval",
    }


def _attestation_payload(manifest: dict, reviewer_id: str,
                         reviewed_at: str, decision: str) -> dict:
    return {
        "decision": decision,
        "reviewed_at": reviewed_at,
        "reviewer_id": reviewer_id,
        "scope_sha256": manifest["scope_sha256"],
    }


def approve_training_scope(manifest: dict, *, reviewer_id: str,
                           reviewed_at: str, hmac_key: str) -> dict:
    """Create a reviewer HMAC approval; caller must protect the key."""
    if not isinstance(manifest, dict) or manifest.get("review_status") != "review_required":
        raise ValueError("only a generated review-required scope can be approved")
    if not isinstance(reviewer_id, str) or not reviewer_id.strip():
        raise ValueError("reviewer_id is required")
    review_time = _timestamp(reviewed_at)
    try:
        scope_cutoff = _timestamp(manifest.get("as_of"))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("scope as_of cutoff must be timezone-aware") from exc
    if review_time < scope_cutoff:
        raise ValueError("reviewed_at cannot precede the scope as_of cutoff")
    if not isinstance(hmac_key, str) or len(hmac_key.encode()) < 32:
        raise ValueError("review HMAC key must contain at least 32 bytes")
    try:
        session_hash = manifest["session_reports_sha256"]
        provenance_hash = manifest["provenance_reports_sha256"]
        if (not isinstance(session_hash, str) or len(session_hash) != 64
                or not isinstance(provenance_hash, str) or len(provenance_hash) != 64):
            raise ValueError("report hashes are required")
        expected = scope_sha256(
            manifest["scope_id"], manifest["as_of"],
            manifest["expected_session_dates"], manifest["expected_source_record_ids"],
            session_hash, provenance_hash)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("scope digest mismatch") from exc
    if not hmac.compare_digest(str(manifest.get("scope_sha256", "")), expected):
        raise ValueError("scope digest mismatch")
    attested = _attestation_payload(manifest, reviewer_id, reviewed_at, "approve")
    signature = hmac.new(hmac_key.encode(), _canonical(attested), hashlib.sha256).hexdigest()
    return {
        **manifest,
        "reviewed": True,
        "review_status": "approved",
        "review_attestation": {
            **attested,
            "algorithm": "hmac-sha256",
            "signature": signature,
        },
    }


def verify_training_scope_approval(manifest: dict | None, reviewer_keys: dict[str, str] | None) -> bool:
    if not isinstance(manifest, dict) or not isinstance(reviewer_keys, dict):
        return False
    attestation = manifest.get("review_attestation")
    if not isinstance(attestation, dict):
        return False
    if (manifest.get("review_status") != "approved"
            or manifest.get("reviewed") is not True
            or attestation.get("algorithm") != "hmac-sha256"
            or attestation.get("decision") != "approve"):
        return False
    reviewer_id, reviewed_at = attestation.get("reviewer_id"), attestation.get("reviewed_at")
    if not isinstance(reviewer_id, str) or not reviewer_id.strip():
        return False
    hmac_key = reviewer_keys.get(reviewer_id)
    if not isinstance(hmac_key, str) or len(hmac_key.encode()) < 32:
        return False
    try:
        review_time = _timestamp(reviewed_at)
        scope_cutoff = _timestamp(manifest.get("as_of"))
        if review_time < scope_cutoff:
            return False
        expected_scope = scope_sha256(
            manifest.get("scope_id"), manifest.get("as_of"),
            manifest.get("expected_session_dates"), manifest.get("expected_source_record_ids"),
            manifest.get("session_reports_sha256"), manifest.get("provenance_reports_sha256"))
    except (TypeError, ValueError):
        return False
    if not hmac.compare_digest(str(manifest.get("scope_sha256", "")), expected_scope):
        return False
    try:
        payload = _attestation_payload(manifest, reviewer_id, reviewed_at, "approve")
        expected_signature = hmac.new(hmac_key.encode(), _canonical(payload), hashlib.sha256).hexdigest()
    except (KeyError, TypeError, ValueError):
        return False
    return hmac.compare_digest(str(attestation.get("signature", "")), expected_signature)
