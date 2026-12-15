"""Read-only bronze capture retrieval for independent review.

Paths and size limits are deployment configuration, not request parameters.
No trust elevation, database writes or recommendation authorization.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import timezone
from pathlib import Path
from typing import Any

import duckdb

from .reviewed_capture_verification import verify_reviewed_capture

_HEX = re.compile(r"[0-9a-f]{64}")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _utc(value):
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def read_bronze_capture(
    record_id: str, *, database_path: str | Path, capture_root: str | Path,
    max_payload_bytes: int = 64 * 1024 * 1024,
) -> tuple[dict[str, Any], bytes] | None:
    """Join exact record, capture and object identities; preserve bronze status."""
    if (not isinstance(record_id, str) or not _HEX.fullmatch(record_id)
            or type(max_payload_bytes) is not int or max_payload_bytes <= 0):
        return None
    try:
        root = Path(capture_root).resolve(strict=True)
        db = Path(database_path).resolve(strict=True)
        con = duckdb.connect(str(db), read_only=True)
        try:
            rows = con.execute("""
                SELECT r.record_json, r.fetch_id, r.source_id, r.payload_sha256,
                       r.source_row_number, r.parser_version, r.record_type,
                       r.session_date, r.available_at, r.source_validation_status,
                       r.finality_status, o.payload_bytes, o.payload_path,
                       c.received_at, c.parser_version, c.manifest_json
                FROM normalized_evidence_records r
                JOIN source_captures c ON c.fetch_id = r.fetch_id
                  AND c.source_id = r.source_id AND c.payload_sha256 = r.payload_sha256
                JOIN raw_source_objects o ON o.source_id = r.source_id
                  AND o.payload_sha256 = r.payload_sha256
                WHERE r.record_id = ?
            """, [record_id]).fetchall()
        finally:
            con.close()
        if len(rows) != 1:
            return None
        (record_json, fetch_id, source, digest, row_number, parser, kind,
         session, available, validation, finality, size, payload_path,
         received, capture_parser, manifest_json) = rows[0]
        if not isinstance(digest, str) or not _HEX.fullmatch(digest):
            return None
        if validation != "review_required" or finality != "provisional":
            return None
        if parser != capture_parser or available != received:
            return None
        expected_id = hashlib.sha256(
            f"{fetch_id}:{source}:{digest}:{row_number}:{parser}".encode()
        ).hexdigest()
        if record_id != expected_id:
            return None
        record = json.loads(record_json, object_pairs_hook=_unique_object)
        manifest = json.loads(manifest_json, object_pairs_hook=_unique_object)
        expected = {
            "fetch_id": fetch_id, "source_id": source,
            "source_payload_sha256": digest, "source_row_number": row_number,
            "parser_version": parser, "record_type": kind,
            "available_at": _utc(available), "source_validation_status": validation,
            "finality_status": finality,
        }
        if not isinstance(record, dict) or any(record.get(k) != v for k, v in expected.items()):
            return None
        if (record.get("session_date") or None) != (session.isoformat() if session else None):
            return None
        if "record_id" in record and record["record_id"] != record_id:
            return None
        if not isinstance(manifest, dict) or any(manifest.get(k) != v for k, v in {
            "fetch_id": fetch_id, "source_id": source, "payload_sha256": digest,
            "payload_bytes": size, "parser_version": parser,
            "received_at_utc": _utc(received),
        }.items()):
            return None
        if type(size) is not int or not 0 < size <= max_payload_bytes:
            return None
        if not isinstance(source, str) or source in {"", ".", ".."} or "/" in source or chr(92) in source:
            return None
        path = Path(payload_path).resolve(strict=True)
        relative = path.relative_to(root)
        parts = relative.parts
        if len(parts) != 4 or parts[0] != source or parts[2:] != (digest, "payload.bin"):
            return None
        if not path.is_file():
            return None
        with path.open("rb") as stream:
            payload = stream.read(size + 1)
        if len(payload) != size or hashlib.sha256(payload).hexdigest() != digest:
            return None
        return {**record, "record_id": record_id}, payload
    except (duckdb.Error, OSError, ValueError, TypeError, AttributeError, OverflowError):
        return None


def read_reviewed_capture(record_id: str, *, database_path: str | Path,
                          capture_root: str | Path, **review_context: Any):
    """Verify signed review over actual stored bytes; do not promote the row.

    Internal helper. Review context must come from trusted server configuration.
    """
    capture = read_bronze_capture(record_id, database_path=database_path,
                                  capture_root=capture_root)
    if capture is None:
        return None
    record, payload = capture
    if verify_reviewed_capture(record=record, raw_payload=payload, **review_context):
        return capture
    return None
