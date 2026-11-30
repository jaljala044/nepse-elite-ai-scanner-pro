"""Validate point-in-time evidence for every exchange session in a calendar."""
from __future__ import annotations

from datetime import date, datetime
import re


def validate_verified_session_calendar(session_dates, evidence_records, decision_time, calendar_manifest):
    """Require date-matched, reviewed primary-exchange evidence available by cutoff."""
    unavailable = {
        "status": "unavailable_or_invalid",
        "date_count": 0,
        "evidence_count": 0,
        "reason": "verified_session_calendar_evidence_missing",
    }
    if not isinstance(session_dates, list) or not session_dates:
        return False, set(), unavailable
    if not isinstance(evidence_records, list) or not evidence_records:
        return False, set(), unavailable
    if not isinstance(calendar_manifest, dict):
        return False, set(), {**unavailable, "reason": "complete_session_calendar_manifest_missing"}
    try:
        cutoff = datetime.fromisoformat(str(decision_time).replace("Z", "+00:00"))
        if cutoff.tzinfo is None or cutoff.utcoffset() is None:
            return False, set(), {**unavailable, "reason": "decision_time_must_be_timezone_aware"}
        normalized = []
        for value in session_dates:
            if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
                return False, set(), {**unavailable, "reason": "session_dates_must_be_canonical_iso_dates"}
            normalized.append(value)
        if normalized != sorted(normalized) or len(normalized) != len(set(normalized)):
            return False, set(), {**unavailable, "reason": "session_dates_must_be_sorted_and_unique"}
        manifest_digest = str(calendar_manifest.get("source_payload_sha256") or "").lower()
        expected_count = calendar_manifest.get("expected_session_count")
        if (calendar_manifest.get("status") != "verified_complete"
                or calendar_manifest.get("evidence_tier") != "primary_exchange"
                or calendar_manifest.get("reviewed") is not True
                or not isinstance(calendar_manifest.get("manifest_id"), str) or not calendar_manifest["manifest_id"].strip()
                or not isinstance(calendar_manifest.get("source_id"), str) or not calendar_manifest["source_id"].strip()
                or not re.fullmatch(r"[0-9a-f]{64}", manifest_digest)
                or isinstance(expected_count, bool) or not isinstance(expected_count, int)
                or expected_count != len(normalized)
                or calendar_manifest.get("first_session_date") != normalized[0]
                or calendar_manifest.get("last_session_date") != normalized[-1]):
            return False, set(), {**unavailable, "reason": "session_calendar_manifest_incomplete_or_unverified"}
        manifest_available_at = calendar_manifest.get("available_at")
        if not isinstance(manifest_available_at, str):
            return False, set(), {**unavailable, "reason": "session_calendar_manifest_availability_missing"}
        manifest_available = datetime.fromisoformat(manifest_available_at.replace("Z", "+00:00"))
        if manifest_available.tzinfo is None or manifest_available.utcoffset() is None or manifest_available > cutoff:
            return False, set(), {**unavailable, "reason": "session_calendar_manifest_not_available_as_of_cutoff"}
        evidence_by_date = {}
        for index, item in enumerate(evidence_records):
            if not isinstance(item, dict):
                return False, set(), {**unavailable, "reason": f"session_evidence_{index}_not_object"}
            day = item.get("date")
            if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day or day in evidence_by_date:
                return False, set(), {**unavailable, "reason": f"session_evidence_{index}_invalid_or_duplicate_date"}
            digest = str(item.get("source_payload_sha256") or "").lower()
            if (item.get("status") != "verified"
                    or item.get("session_status") not in {"confirmed_open", "exceptional_open"}
                    or item.get("evidence_tier") != "primary_exchange"
                    or item.get("reviewed") is not True
                    or not isinstance(item.get("evidence_id"), str) or not item["evidence_id"].strip()
                    or not isinstance(item.get("source_id"), str) or not item["source_id"].strip()
                    or not re.fullmatch(r"[0-9a-f]{64}", digest)):
                return False, set(), {**unavailable, "reason": f"session_evidence_{index}_not_reviewed_primary_exchange"}
            available_at = item.get("available_at")
            if not isinstance(available_at, str):
                return False, set(), {**unavailable, "reason": f"session_evidence_{index}_availability_missing"}
            available = datetime.fromisoformat(available_at.replace("Z", "+00:00"))
            if available.tzinfo is None or available.utcoffset() is None or available > cutoff:
                return False, set(), {**unavailable, "reason": f"session_evidence_{index}_not_available_as_of_cutoff"}
            evidence_by_date[day] = item
        if set(evidence_by_date) != set(normalized):
            return False, set(), {**unavailable, "reason": "session_evidence_dates_do_not_match_calendar"}
        return True, set(normalized), {
            "status": "verified",
            "calendar_manifest_id": calendar_manifest["manifest_id"],
            "calendar_manifest_source_id": calendar_manifest["source_id"],
            "calendar_manifest_sha256": manifest_digest,
            "expected_session_count": expected_count,
            "date_count": len(normalized),
            "evidence_count": len(evidence_by_date),
            "source_ids": sorted({item["source_id"] for item in evidence_by_date.values()}),
            "evidence_ids": sorted({item["evidence_id"] for item in evidence_by_date.values()}),
            "source_payload_sha256": sorted({str(item["source_payload_sha256"]).lower() for item in evidence_by_date.values()}),
            "evidence_tier": "primary_exchange",
            "reviewed": True,
            "available_as_of_decision_time": True,
        }
    except (TypeError, ValueError, OverflowError):
        return False, set(), {**unavailable, "reason": "invalid_session_calendar_evidence"}
