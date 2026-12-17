"""Read-only bronze capture retrieval for independent review.

Paths and size limits are deployment configuration, not request parameters.
No trust elevation, database writes or recommendation authorization.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import stat
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb

from .reviewed_capture_verification import (
    VerifiedPayloadCache, _make_verified_payload, verify_reviewed_capture,
)

_HEX = re.compile(r"[0-9a-f]{64}")


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError("nonfinite JSON constant")


def _finite_float(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("nonfinite JSON number")
    return number


def _same_instant(left, right):
    """Compare manifest/catalog timestamps as aware instants, not spellings."""
    def parse(value):
        if isinstance(value, str):
            try:
                value = datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError as exc:
                raise ValueError("invalid manifest timestamp") from exc
        if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("manifest timestamp must be timezone-aware")
        return value.astimezone(timezone.utc)
    return parse(left) == parse(right)


def _parse_object(value):
    return json.loads(value, object_pairs_hook=_unique_object,
                      parse_constant=_reject_constant, parse_float=_finite_float)


def _utc(value):
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("naive catalog timestamp")
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def read_bronze_capture(
    record_id: str, *, database_path: str | Path, capture_root: str | Path,
    max_payload_bytes: int = 64 * 1024 * 1024,
    _payload_cache: dict | None = None,
    _max_total_payload_bytes: int = 128 * 1024 * 1024,
) -> tuple[dict[str, Any], bytes] | None:
    """Join exact record, capture and object identities; preserve bronze status."""
    if (not isinstance(record_id, str) or not _HEX.fullmatch(record_id)
            or type(max_payload_bytes) is not int or max_payload_bytes <= 0
            or (_payload_cache is not None and (
                type(_payload_cache) is not VerifiedPayloadCache
                or not _payload_cache._valid()
            ))
            or type(_max_total_payload_bytes) is not int
            or _max_total_payload_bytes <= 0):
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
        if type(row_number) is not int or row_number < 1:
            return None
        if not all(isinstance(v, str) and v.strip() for v in (fetch_id, source, parser, kind)):
            return None
        if parser != capture_parser or _utc(available) != _utc(received):
            return None
        expected_id = hashlib.sha256(
            f"{fetch_id}:{source}:{digest}:{row_number}:{parser}".encode()
        ).hexdigest()
        if record_id != expected_id:
            return None
        record = _parse_object(record_json)
        manifest = _parse_object(manifest_json)
        expected = {
            "fetch_id": fetch_id, "source_id": source,
            "source_payload_sha256": digest, "source_row_number": row_number,
            "parser_version": parser, "record_type": kind,
            "available_at": _utc(available), "source_validation_status": validation,
            "finality_status": finality,
        }
        if (not isinstance(record, dict)
                or type(record.get("source_row_number")) is not int
                or any(record.get(k) != v for k, v in expected.items())):
            return None
        if (record.get("session_date") or None) != (session.isoformat() if session else None):
            return None
        if "record_id" in record and record["record_id"] != record_id:
            return None
        if (not isinstance(manifest, dict)
                or type(manifest.get("payload_bytes")) is not int
                or any(manifest.get(k) != v for k, v in {
            "fetch_id": fetch_id, "source_id": source, "payload_sha256": digest,
            "payload_bytes": size,
        }.items())
                or not _same_instant(manifest.get("received_at_utc"), received)
                or (manifest.get("parser_version") or "unassigned") != parser):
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
        cache_key = (str(path), source, digest, size)
        cached = None
        if _payload_cache is not None:
            found, cached = _payload_cache._lookup(cache_key)
            if found and cached is None:
                return None
        if cached is not None:
            # The evaluator-owned sealed object binds this exact immutable byte
            # buffer to the digest computed on the first physical read.
            if len(cached.data) != size or cached.sha256 != digest:
                return None
            payload = cached.data
        else:
            if (_payload_cache is not None
                    and _payload_cache._total_bytes() + size > _max_total_payload_bytes):
                return None
            # Open the resolved path without following a replacement final symlink.
            # Nonblocking open plus fstat prevents FIFO/device reads and verifies
            # the size of the same descriptor from which bytes are obtained.
            flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
            fd = os.open(path, flags)
            try:
                stream_context = os.fdopen(fd, "rb")
            except BaseException:
                # fdopen can fail before it assumes ownership of the raw fd.
                try:
                    os.close(fd)
                except OSError:
                    pass
                raise
            with stream_context as stream:
                before = os.fstat(stream.fileno())
                if not stat.S_ISREG(before.st_mode) or before.st_size != size:
                    return None
                payload = stream.read(size + 1)
                after = os.fstat(stream.fileno())
                if (before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
                        after.st_size, after.st_mtime_ns, after.st_ctime_ns):
                    return None
            if len(payload) != size:
                return None
            verified_payload = _make_verified_payload(payload)
            if verified_payload.sha256 != digest:
                return None
            if _payload_cache is not None and not _payload_cache._store(
                    cache_key, verified_payload):
                return None
        return {**record, "record_id": record_id}, payload
    except (duckdb.Error, OSError, ValueError, TypeError, AttributeError, OverflowError, RecursionError):
        return None


def read_reviewed_capture(record_id: str, *, database_path: str | Path,
                          capture_root: str | Path, **review_context: Any):
    """Verify signed review over actual stored bytes; do not promote the row.

    Internal helper. Review context must come from trusted server configuration.
    """
    payload_cache = review_context.pop("_payload_cache", None)
    max_total_payload_bytes = review_context.pop(
        "_max_total_payload_bytes", 128 * 1024 * 1024)
    max_payload_bytes = review_context.pop(
        "max_payload_bytes", 64 * 1024 * 1024)
    if payload_cache is None:
        payload_cache = VerifiedPayloadCache()
    if type(payload_cache) is not VerifiedPayloadCache or not payload_cache._valid():
        return None
    capture = read_bronze_capture(
        record_id, database_path=database_path, capture_root=capture_root,
        max_payload_bytes=max_payload_bytes, _payload_cache=payload_cache,
        _max_total_payload_bytes=max_total_payload_bytes,
    )
    if capture is None:
        return None
    record, payload = capture
    verified_payload = payload_cache._find_buffer(payload)
    if verified_payload is None:
        return None
    if verify_reviewed_capture(record=record, raw_payload=verified_payload, **review_context):
        return capture
    return None
