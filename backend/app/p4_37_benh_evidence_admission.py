"""Steps 120-129: BENH evidence capture and predecessor research status.

Close-only observations remain research-only. A raw excerpt hash is not a
substitute for a retained response artifact and row-level extraction lineage.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from hashlib import sha256
import math
import re
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import urlsplit

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_PRIMARY_HOSTS = {
    "nepalstock.com", "www.nepalstock.com",
    "nepalstock.com.np", "www.nepalstock.com.np",
    "sebon.gov.np", "www.sebon.gov.np",
}
_PRIMARY_TYPES = {
    "official_listing", "official_renaming", "cdsc_security_master", "issuer_notice",
}


def _canonical_day(value: Any, field: str) -> date:
    if not isinstance(value, str):
        raise ValueError(f"{field}_must_be_canonical_iso_date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field}_must_be_canonical_iso_date") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"{field}_must_be_canonical_iso_date")
    return parsed


def _aware_timestamp(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field}_timezone_aware_required")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field}_invalid_iso_timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field}_timezone_aware_required")
    return parsed.astimezone(timezone.utc).isoformat()


def _valid_artifact_ref(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    path = PurePosixPath(value)
    return not path.is_absolute() and ".." not in path.parts


def _valid_primary_artifact(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    source_url = value.get("source_url")
    parsed = urlsplit(source_url) if isinstance(source_url, str) else None
    host = (parsed.hostname or "").lower().rstrip(".") if parsed else ""
    return bool(
        value.get("readable") is True
        and value.get("evidence_type") in _PRIMARY_TYPES
        and isinstance(value.get("security_id"), str) and value["security_id"].strip()
        and isinstance(value.get("effective_from"), str)
        and _valid_artifact_ref(value.get("artifact_ref"))
        and isinstance(value.get("raw_sha256"), str) and _SHA256.fullmatch(value["raw_sha256"])
        and parsed is not None and parsed.scheme == "https" and host in _PRIMARY_HOSTS
        and parsed.username is None and parsed.password is None and parsed.port in (None, 443)
    )


def validate_close_only_capture(payload: dict[str, Any], *, raw_response: bytes | None = None) -> dict[str, Any]:
    errors: list[str] = []
    if not isinstance(payload, dict):
        return {
            "status": "REJECTED", "accepted_records": 0,
            "errors": ["capture_payload_must_be_object"], "ohlcv_eligible": False,
            "floorsheet_eligible": False, "production_admission_allowed": False,
        }
    records = payload.get("records", [])
    if not isinstance(records, list):
        records = []
        errors.append("records_must_be_list")
    if payload.get("symbol") != "BENH":
        errors.append("unexpected_symbol")
    if payload.get("data_scope") != "daily_close_only":
        errors.append("unexpected_data_scope")

    raw_digest = payload.get("raw_response_sha256")
    if not isinstance(raw_digest, str) or not _SHA256.fullmatch(raw_digest):
        errors.append("raw_response_sha256_invalid")
    raw_bytes = payload.get("raw_response_bytes")
    if isinstance(raw_bytes, bool) or not isinstance(raw_bytes, int) or raw_bytes <= 0:
        errors.append("raw_response_bytes_invalid")
    if not isinstance(raw_response, bytes) or not raw_response:
        errors.append("raw_response_payload_bytes_required")
    elif (isinstance(raw_bytes, int) and not isinstance(raw_bytes, bool)
          and raw_bytes != len(raw_response)):
        errors.append("raw_response_byte_count_mismatch")
    elif isinstance(raw_digest, str) and _SHA256.fullmatch(raw_digest) and sha256(raw_response).hexdigest() != raw_digest:
        errors.append("raw_response_sha256_mismatch")
    excerpt = payload.get("raw_excerpt")
    excerpt_digest = payload.get("raw_excerpt_sha256")
    if not isinstance(excerpt, str) or not excerpt:
        errors.append("raw_excerpt_required")
    elif (not isinstance(excerpt_digest, str) or not _SHA256.fullmatch(excerpt_digest)
          or sha256(excerpt.encode("utf-8")).hexdigest() != excerpt_digest):
        errors.append("raw_excerpt_sha256_mismatch")
    extraction_procedure = payload.get("extraction_procedure")
    if not isinstance(extraction_procedure, str) or not extraction_procedure.strip():
        errors.append("extraction_procedure_required")
    artifact_ref = payload.get("raw_artifact_ref")
    if not _valid_artifact_ref(artifact_ref):
        errors.append("raw_artifact_ref_invalid")
    extraction_version = payload.get("extraction_version")
    if not isinstance(extraction_version, str) or not extraction_version.strip():
        errors.append("extraction_version_required")
    source_url = payload.get("source_url")
    parsed = urlsplit(source_url) if isinstance(source_url, str) else None
    if (parsed is None or parsed.scheme != "https" or not parsed.hostname
            or parsed.username is not None or parsed.password is not None
            or parsed.port not in (None, 443)):
        errors.append("source_url_must_be_absolute_https")
    try:
        captured_at = _aware_timestamp(payload.get("captured_at"), "captured_at")
    except ValueError as exc:
        captured_at = None
        errors.append(str(exc))

    seen: set[str] = set()
    for index, row in enumerate(records):
        if not isinstance(row, dict):
            errors.append(f"row_{index}:row_must_be_object")
            continue
        try:
            day = _canonical_day(row.get("session_date"), "session_date")
            close_value = row.get("close")
            if isinstance(close_value, bool) or not isinstance(close_value, (int, float, str)):
                raise ValueError("close_must_be_numeric")
            close = float(close_value)
            if not math.isfinite(close) or close <= 0:
                raise ValueError("close_must_be_finite_and_positive")
            if row.get("symbol") != "BENH":
                raise ValueError("invalid_symbol")
            if day.isoformat() in seen:
                raise ValueError("duplicate_session")
            seen.add(day.isoformat())
            if row.get("field_coverage") != ["close"]:
                raise ValueError("field_coverage_mismatch")
            if row.get("raw_response_sha256") != raw_digest:
                raise ValueError("row_raw_response_sha256_mismatch")
            if row.get("raw_artifact_ref") != artifact_ref:
                raise ValueError("row_raw_artifact_ref_mismatch")
            if row.get("extraction_version") != extraction_version:
                raise ValueError("row_extraction_version_mismatch")
            if row.get("source_url") != source_url:
                raise ValueError("row_source_url_mismatch")
            if row.get("captured_at") != payload.get("captured_at"):
                raise ValueError("row_capture_timestamp_mismatch")
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"row_{index}:{exc}")

    if payload.get("record_count") != len(records):
        errors.append("record_count_mismatch")
    return {
        "status": "RESEARCH_ONLY_CLOSE_SERIES" if records and not errors else "REJECTED",
        "accepted_records": len(records) if not errors else 0,
        "errors": errors,
        "raw_response_sha256": raw_digest if isinstance(raw_digest, str) else None,
        "raw_response_bytes": raw_bytes if isinstance(raw_bytes, int) and not isinstance(raw_bytes, bool) else None,
        "raw_artifact_ref": artifact_ref if _valid_artifact_ref(artifact_ref) else None,
        "extraction_version": extraction_version if isinstance(extraction_version, str) else None,
        "extraction_procedure": extraction_procedure if isinstance(extraction_procedure, str) else None,
        "raw_excerpt_sha256": excerpt_digest if isinstance(excerpt_digest, str) else None,

        "captured_at": captured_at,
        "publisher_identity_verified": False,
        "evidence_tier": "unverified_research_capture",
        "ohlcv_eligible": False,
        "floorsheet_eligible": False,
        "production_admission_allowed": False,
    }


def detect_expected_date_gaps(*, observed_dates: list[str], expected_dates: list[str]) -> list[str]:
    observed = {_canonical_day(day, "observed_date").isoformat() for day in observed_dates}
    expected = {_canonical_day(day, "expected_date").isoformat() for day in expected_dates}
    return sorted(expected - observed)


def classify_benh_history_coverage(*, listing_date: str, scheduled_first_trade_date: str,
                                  first_observed_close_date: str, observed_sessions: int,
                                  floorsheet_coverage_verified: bool) -> dict[str, Any]:
    listing = _canonical_day(listing_date, "listing_date")
    scheduled = _canonical_day(scheduled_first_trade_date, "scheduled_first_trade_date")
    observed = _canonical_day(first_observed_close_date, "first_observed_close_date")
    errors = []
    if scheduled < listing:
        errors.append("scheduled_trade_precedes_listing")
    if observed < scheduled:
        errors.append("observed_close_precedes_scheduled_trade")
    if observed > scheduled:
        errors.append("scheduled_first_trade_session_missing_from_close_capture")
    if isinstance(observed_sessions, bool) or not isinstance(observed_sessions, int) or observed_sessions <= 0:
        errors.append("no_observed_sessions")
    return {"symbol": "BENH", "listing_date": listing.isoformat(),
            "scheduled_first_trade_date": scheduled.isoformat(),
            "first_observed_close_date": observed.isoformat(),
            "observed_close_sessions": observed_sessions,
            "floorsheet_coverage_verified": floorsheet_coverage_verified is True,
            "status": "PARTIAL_EVIDENCE" if errors or floorsheet_coverage_verified is not True else "REVIEW_REQUIRED",
            "errors": errors, "first_trade_date_verified": False,
            "ohlcv_history_complete": False, "production_admission_allowed": False}


def assess_predecessor_lineage(*, predecessor: str, successor: str | None,
                               event_date: str | None, evidence_refs: list[str],
                               primary_evidence_acquired: bool,
                               evidence_summary: str | None = None,
                               security_id: str | None = None,
                               effective_from: str | None = None,
                               effective_to: str | None = None,
                               primary_evidence_artifact: dict[str, Any] | None = None) -> dict[str, Any]:
    allowed = {"BPW", "JALPA", "KLBSL", "MKLB"}
    code = predecessor.strip().upper()
    if code not in allowed:
        return {"predecessor": code, "status": "OUT_OF_SCOPE", "production_identity_approved": False}
    try:
        parsed_event = _canonical_day(event_date, "event_date") if event_date else None
        parsed_from = _canonical_day(effective_from, "effective_from") if effective_from else None
        parsed_to = _canonical_day(effective_to, "effective_to") if effective_to else None
        if parsed_from and parsed_to and parsed_to < parsed_from:
            raise ValueError("effective_date_order_invalid")
    except ValueError as exc:
        return {"predecessor": code, "status": "BLOCKED", "errors": [str(exc)],
                "production_identity_approved": False}

    has_primary_artifact = _valid_primary_artifact(primary_evidence_artifact)
    primary_ready = bool(
        has_primary_artifact and successor and evidence_refs
        and security_id and parsed_from and parsed_event
        and primary_evidence_artifact.get("security_id") == security_id
        and primary_evidence_artifact.get("effective_from") == parsed_from.isoformat()
    )
    if primary_ready:
        status = "PRIMARY_EVIDENCE_REVIEW"
    elif successor and evidence_refs:
        status = "SECONDARY_CANDIDATE"
    else:
        status = "UNRESOLVED"
    errors = []
    if primary_evidence_acquired and not has_primary_artifact:
        errors.append("primary_evidence_artifact_not_verified")
    return {"predecessor": code, "successor": successor,
            "security_id": security_id, "event_date": parsed_event.isoformat() if parsed_event else None,
            "effective_from": parsed_from.isoformat() if parsed_from else None,
            "effective_to": parsed_to.isoformat() if parsed_to else None,
            "evidence_refs": evidence_refs, "primary_evidence_acquired": primary_evidence_acquired,
            "primary_evidence_artifact_verified": has_primary_artifact,
            "evidence_summary": evidence_summary, "status": status,
            "errors": errors, "production_identity_approved": False}


def build_acquisition_readiness() -> dict[str, Any]:
    return {
      "sharehub": {"status":"ACCESS_REQUIRED","reason":"Published historical price-history API requires a Data API account/licence, allow-listed server IP and enabled price-history service."},
      "chukul": {"status":"FETCH_BLOCKED","reason":"Public chart/floorsheet pages returned empty rendered content in this capture."},
      "sharesansar": {"status":"PARTIAL_CAPTURE","reason":"Company profile and dated listing/trading articles are readable; historical OHLCV tab and historical floorsheet rows were not extracted."},
      "floorsheet_archive": {"status":"NOT_ACQUIRED","reason":"Only current/dynamic floorsheet page surfaced; no BENH historical archive or verified coverage bounds acquired."},
      "production_admission_allowed": False
    }
