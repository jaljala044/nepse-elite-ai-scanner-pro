"""Steps 120-129: BENH evidence capture and predecessor research status.

Close-only observations remain research-only. A raw excerpt hash is not a
substitute for a retained response artifact and row-level extraction lineage.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from hashlib import sha256
from html.parser import HTMLParser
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


def _valid_primary_artifact_metadata(value: Any, *, predecessor: str, successor: str | None,
                                     event_date: date | None, effective_from: date | None,
                                     effective_to: date | None, evidence_refs: list[str],
                                     security_id: str | None) -> bool:
    """Validate the declared evidence metadata without claiming to read the artifact.

    The artifact reference is not dereferenced here. A caller-provided byte field,
    readable flag, or digest cannot prove that the referenced retained object was
    actually opened and hashed. This predicate therefore supports routing to
    human primary-evidence review only.
    """
    if not isinstance(value, dict):
        return False
    raw_digest = value.get("raw_sha256")
    if not isinstance(raw_digest, str) or not _SHA256.fullmatch(raw_digest):
        return False
    source_url = value.get("source_url")
    if not isinstance(source_url, str) or not source_url.strip():
        return False
    try:
        parsed = urlsplit(source_url)
        host = (parsed.hostname or "").lower().rstrip(".")
        port = parsed.port
    except ValueError:
        return False
    try:
        artifact_from = _canonical_day(value.get("effective_from"), "artifact_effective_from")
        artifact_to = (_canonical_day(value.get("effective_to"), "artifact_effective_to")
                       if value.get("effective_to") is not None else None)
        artifact_event = _canonical_day(value.get("event_date"), "artifact_event_date")
    except ValueError:
        return False
    if artifact_to and artifact_to < artifact_from:
        return False
    return bool(
        isinstance(value.get("evidence_type"), str)
        and value.get("evidence_type") in _PRIMARY_TYPES
        and isinstance(value.get("security_id"), str) and value["security_id"].strip()
        and value.get("security_id") == security_id
        and value.get("predecessor") == predecessor
        and isinstance(successor, str) and bool(successor.strip())
        and value.get("successor") == successor
        and bool(evidence_refs) and all(isinstance(ref, str) and ref.strip() for ref in evidence_refs)
        and event_date is not None and artifact_event == event_date
        and effective_from is not None and artifact_from == effective_from
        and artifact_to == effective_to
        and isinstance(value.get("evidence_refs"), list)
        and value.get("evidence_refs") == evidence_refs
        and _valid_artifact_ref(value.get("artifact_ref"))
        and parsed.scheme == "https" and host in _PRIMARY_HOSTS
        and parsed.username is None and parsed.password is None and port in (None, 443)
    )


class _CloseTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[tuple[bool, list[str]]] = []
        self._in_row = False
        self._in_cell = False
        self._header_row = False
        self._cell_parts: list[str] = []
        self._cells: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag == "tr":
            self._in_row = True
            self._header_row = False
            self._cells = []
        elif self._in_row and tag == "th":
            self._header_row = True
            self._in_cell = True
            self._cell_parts = []
        elif self._in_row and tag == "td":
            self._in_cell = True
            self._cell_parts = []

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._cell_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in {"td", "th"} and self._in_cell:
            self._cells.append(" ".join("".join(self._cell_parts).split()))
            self._cell_parts = []
            self._in_cell = False
        elif tag == "tr" and self._in_row:
            self.rows.append((self._header_row, self._cells[:]))
            self._in_row = False


def _extract_html_close_table(raw_response: bytes) -> tuple[str, list[dict[str, Any]]]:
    if not isinstance(raw_response, bytes) or not raw_response:
        raise ValueError("raw_response_payload_bytes_required")
    try:
        source = raw_response.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError("raw_response_must_be_utf8") from exc
    parser = _CloseTableParser()
    parser.feed(source)
    parser.close()
    extracted: list[dict[str, Any]] = []
    excerpt_lines: list[str] = []
    for is_header, cells in parser.rows:
        if is_header:
            continue
        if not cells:
            continue
        if len(cells) != 2:
            raise ValueError("unsupported_html_close_table_row")
        day_text, close_text = cells
        if day_text.lower() in {"date", "session_date", "trading_date"}:
            continue
        day = _canonical_day(day_text, "extracted_session_date")
        try:
            close = float(close_text)
        except (TypeError, ValueError) as exc:
            raise ValueError("extracted_close_not_numeric") from exc
        if not math.isfinite(close) or close <= 0:
            raise ValueError("extracted_close_not_finite_and_positive")
        extracted.append({"session_date": day.isoformat(), "close": close})
        excerpt_lines.append(f"{day.isoformat()},{close_text}")
    if not extracted:
        raise ValueError("supported_html_close_table_not_found")
    return "\n".join(excerpt_lines), extracted


def _extract_legacy_excerpt(excerpt: str) -> list[dict[str, Any]]:
    extracted: list[dict[str, Any]] = []
    for line_number, line in enumerate(excerpt.splitlines(), start=1):
        if not line.strip():
            continue
        parts = [part.strip() for part in line.split(",")]
        if len(parts) != 2:
            raise ValueError(f"legacy_excerpt_row_{line_number}_malformed")
        day = _canonical_day(parts[0], "legacy_session_date")
        try:
            close = float(parts[1])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"legacy_excerpt_row_{line_number}_close_invalid") from exc
        if not math.isfinite(close) or close <= 0:
            raise ValueError(f"legacy_excerpt_row_{line_number}_close_invalid")
        extracted.append({"session_date": day.isoformat(), "close": close})
    if not extracted:
        raise ValueError("legacy_excerpt_has_no_rows")
    return extracted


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

    excerpt = payload.get("raw_excerpt")
    excerpt_digest = payload.get("raw_excerpt_sha256")
    if not isinstance(excerpt, str) or not excerpt:
        errors.append("raw_excerpt_required")
    elif (not isinstance(excerpt_digest, str) or not _SHA256.fullmatch(excerpt_digest)
          or sha256(excerpt.encode("utf-8")).hexdigest() != excerpt_digest):
        errors.append("raw_excerpt_sha256_mismatch")

    # Historical excerpt-only captures are retained as legacy research evidence
    # when neither a raw response nor raw-response digest/byte count exists.
    # They are never promoted to raw-response or extraction verification.
    legacy_mode = (
        raw_response is None
        and payload.get("raw_response_sha256") is None
        and payload.get("raw_response_bytes") is None
    )
    raw_digest = payload.get("raw_response_sha256")
    raw_bytes = payload.get("raw_response_bytes")
    artifact_ref = payload.get("raw_artifact_ref")
    extraction_version = payload.get("extraction_version")
    extraction_procedure = payload.get("extraction_procedure")
    source_url = payload.get("source_url")
    captured_at = None
    extracted_rows: list[dict[str, Any]] = []
    raw_response_verified = False
    extraction_verified = False

    if legacy_mode:
        # Preserve old excerpt-only evidence as explicitly unverified research.
        # It is never upgraded to raw-response or extraction verification.
        if not _valid_artifact_ref(artifact_ref):
            errors.append("raw_artifact_ref_invalid")
        try:
            extracted_rows = _extract_legacy_excerpt(excerpt) if isinstance(excerpt, str) else []
        except ValueError as exc:
            errors.append(str(exc))
    else:
        if not isinstance(raw_digest, str) or not _SHA256.fullmatch(raw_digest):
            errors.append("raw_response_sha256_invalid")
        if isinstance(raw_bytes, bool) or not isinstance(raw_bytes, int) or raw_bytes <= 0:
            errors.append("raw_response_bytes_invalid")
        if not isinstance(raw_response, bytes) or not raw_response:
            errors.append("raw_response_payload_bytes_required")
        elif isinstance(raw_bytes, int) and not isinstance(raw_bytes, bool) and raw_bytes != len(raw_response):
            errors.append("raw_response_byte_count_mismatch")
        elif isinstance(raw_digest, str) and _SHA256.fullmatch(raw_digest):
            raw_response_verified = sha256(raw_response).hexdigest() == raw_digest
            if not raw_response_verified:
                errors.append("raw_response_sha256_mismatch")
        if not _valid_artifact_ref(artifact_ref):
            errors.append("raw_artifact_ref_invalid")
        source_url_valid = False
        if isinstance(source_url, str) and source_url.strip():
            try:
                parsed = urlsplit(source_url)
                port = parsed.port
                source_url_valid = bool(parsed.scheme == "https" and parsed.hostname
                    and parsed.username is None and parsed.password is None and port in (None, 443))
            except ValueError:
                source_url_valid = False
        if not source_url_valid:
            errors.append("source_url_must_be_absolute_https")
        try:
            captured_at = _aware_timestamp(payload.get("captured_at"), "captured_at")
        except ValueError as exc:
            errors.append(str(exc))
        supported_procedure = {
            "html-close-table-v1": "parse_html_date_close_table",
        }
        expected_procedure = supported_procedure.get(extraction_version) if isinstance(extraction_version, str) else None
        if expected_procedure is None:
            errors.append("unsupported_extraction_version")
        elif extraction_procedure != expected_procedure:
            errors.append("extraction_procedure_version_mismatch")
        if raw_response_verified and expected_procedure == "parse_html_date_close_table":
            try:
                expected_excerpt, extracted_rows = _extract_html_close_table(raw_response)
                if excerpt != expected_excerpt:
                    errors.append("raw_excerpt_extraction_mismatch")
                extraction_verified = excerpt == expected_excerpt
            except ValueError as exc:
                errors.append(str(exc))

    seen: set[str] = set()
    extracted_by_date: dict[str, dict[str, Any]] = {}
    if extracted_rows:
        if len(extracted_rows) != len(records):
            errors.append("extracted_record_count_mismatch")
        for extracted in extracted_rows:
            extracted_day = extracted.get("session_date")
            if not isinstance(extracted_day, str) or extracted_day in extracted_by_date:
                errors.append("extracted_duplicate_or_invalid_session")
                continue
            extracted_by_date[extracted_day] = extracted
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
            if legacy_mode:
                if row.get("raw_artifact_ref") != artifact_ref:
                    raise ValueError("row_raw_artifact_ref_mismatch")
                if row.get("raw_response_sha256") is not None:
                    raise ValueError("legacy_row_claims_raw_response_sha256")
            if not legacy_mode:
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
            if extracted_rows:
                extracted = extracted_by_date.get(day.isoformat())
                if extracted is None:
                    raise ValueError("row_date_not_bound_to_raw_response")
                if close != extracted["close"]:
                    raise ValueError("row_value_not_bound_to_raw_response")
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"row_{index}:{exc}")

    if payload.get("record_count") != len(records):
        errors.append("record_count_mismatch")
    accepted = len(records) if records and not errors else 0
    return {
        "status": ("LEGACY_RESEARCH_ONLY_EXCERPT_UNVERIFIED" if legacy_mode and accepted
                   else "RESEARCH_ONLY_CLOSE_SERIES" if accepted else "REJECTED"),
        "accepted_records": accepted,
        "errors": errors,
        "raw_response_sha256": raw_digest if isinstance(raw_digest, str) else None,
        "raw_response_bytes": raw_bytes if isinstance(raw_bytes, int) and not isinstance(raw_bytes, bool) else None,
        "raw_artifact_ref": artifact_ref if _valid_artifact_ref(artifact_ref) else None,
        "extraction_version": extraction_version if isinstance(extraction_version, str) else None,
        "extraction_procedure": extraction_procedure if isinstance(extraction_procedure, str) else None,
        "raw_excerpt_sha256": excerpt_digest if isinstance(excerpt_digest, str) else None,
        "captured_at": captured_at,
        "raw_response_verified": raw_response_verified,
        "extraction_verified": extraction_verified,
        "publisher_identity_verified": False,
        "evidence_tier": "legacy_unverified_excerpt" if legacy_mode else "unverified_research_capture",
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

    primary_metadata_valid = _valid_primary_artifact_metadata(
        primary_evidence_artifact, predecessor=code, successor=successor,
        event_date=parsed_event, effective_from=parsed_from, effective_to=parsed_to,
        evidence_refs=evidence_refs, security_id=security_id,
    )
    # No retained-artifact store is read by this function. Metadata validation
    # may route a candidate to review but must never be reported as verification.
    primary_ready = primary_metadata_valid
    if primary_ready:
        status = "PRIMARY_EVIDENCE_REVIEW"
    elif successor and evidence_refs:
        status = "SECONDARY_CANDIDATE"
    else:
        status = "UNRESOLVED"
    errors = []
    if primary_evidence_acquired and not primary_metadata_valid:
        errors.append("primary_evidence_artifact_metadata_invalid")
    if primary_metadata_valid:
        errors.append("primary_evidence_artifact_bytes_not_verified")
    return {"predecessor": code, "successor": successor,
            "security_id": security_id, "event_date": parsed_event.isoformat() if parsed_event else None,
            "effective_from": parsed_from.isoformat() if parsed_from else None,
            "effective_to": parsed_to.isoformat() if parsed_to else None,
            "evidence_refs": evidence_refs, "primary_evidence_acquired": primary_evidence_acquired,
            "primary_evidence_artifact_metadata_validated": primary_metadata_valid,
            "primary_evidence_artifact_verified": False,
            "primary_evidence_bytes_verified": False,
            "primary_evidence_artifact_ref_declared": (
                primary_evidence_artifact.get("artifact_ref")
                if primary_metadata_valid else None
            ),
            "primary_evidence_artifact_sha256_declared": (
                primary_evidence_artifact.get("raw_sha256")
                if primary_metadata_valid else None
            ),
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
