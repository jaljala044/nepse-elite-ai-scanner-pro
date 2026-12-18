"""Evidence-backed active-universe manifest validation for NEPSE instruments."""
from __future__ import annotations

import re
from collections import Counter
from datetime import date

from .reviewed_capture_verification import (
    _read_bounded_regular_file, _MAX_IDENTITY_MANIFEST_BYTES,
)


TARGET_COUNTS = {"equity": 281, "mutual_fund": 47}
ACTIVE_STATUSES = {"active", "listed", "trading"}
IDENTITY_SOURCE_TIERS = {"primary", "owner_provided", "credible_alternative"}
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _json_nesting_within_limit(text: str, *, max_depth: int = 128) -> bool:
    """Reject deeply nested decoded JSON before the stdlib decoder recurses."""
    depth = 0
    in_string = False
    escaped = False
    for char in text:
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char in "[{":
            depth += 1
            if depth > max_depth:
                return False
        elif char in "]}":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0 and not in_string and not escaped


def _parse_iso_date(value: object) -> date:
    if not isinstance(value, str) or not ISO_DATE.fullmatch(value):
        raise ValueError("date must use YYYY-MM-DD")
    return date.fromisoformat(value)


def validate_instrument_manifest(records: list[dict], *, as_of: str,
                                  require_primary_evidence: bool = False) -> dict:
    """Validate a supplied dated manifest; never synthesize missing instruments."""
    effective_date = _parse_iso_date(as_of)
    if not isinstance(records, list):
        raise ValueError("records must be a list")
    errors, active, lifecycle = [], [], []
    required = (
        "security_id", "symbol", "instrument_type", "status",
        "valid_from", "evidence_id", "source_id", "source_tier",
        "source_record_id",
    )
    for index, row in enumerate(records):
        if not isinstance(row, dict):
            errors.append({"row": index, "error": "record_must_be_object"})
            continue
        missing = [
            key for key in required
            if not isinstance(row.get(key), str) or not row[key].strip()
        ]
        if missing:
            errors.append({"row": index, "error": "missing_or_invalid_required_fields", "fields": missing})
            continue
        for field in ("evidence_id", "source_id", "source_record_id"):
            if row[field] != row[field].strip():
                errors.append({"row": index, "error": "identity_evidence_locator_has_surrounding_whitespace",
                               "field": field})
                break
        else:
            pass
        if any(row[field] != row[field].strip()
               for field in ("evidence_id", "source_id", "source_record_id")):
            continue
        if row["security_id"] != row["security_id"].strip():
            errors.append({"row": index, "error": "security_id_has_surrounding_whitespace"})
            continue
        if row["symbol"] != row["symbol"].strip() or row["symbol"] != row["symbol"].upper():
            errors.append({"row": index, "error": "symbol_must_be_trimmed_uppercase"})
            continue
        if row["source_tier"] not in IDENTITY_SOURCE_TIERS:
            errors.append({"row": index, "error": "unsupported_identity_source_tier"})
            continue
        if row["instrument_type"] not in {
            "equity", "mutual_fund", "convertible_debenture",
            "non_convertible_debenture", "preference_share", "promoter_share", "other",
        }:
            errors.append({"row": index, "error": "unknown_instrument_type"})
            continue
        if row["status"].casefold() not in {
            "active", "listed", "trading", "suspended", "delisted", "inactive", "pending",
        }:
            errors.append({"row": index, "error": "unknown_lifecycle_status"})
            continue
        try:
            start = _parse_iso_date(row["valid_from"])
            end = _parse_iso_date(row["valid_to"]) if row.get("valid_to") is not None else None
        except ValueError:
            errors.append({"row": index, "error": "invalid_effective_date"})
            continue
        if end and end < start:
            errors.append({"row": index, "error": "reversed_effective_date"})
            continue
        lifecycle.append(row)
        if start <= effective_date and (end is None or effective_date <= end):
            if row["instrument_type"] in TARGET_COUNTS and row["status"].casefold() in ACTIVE_STATUSES:
                active.append(row)

    # Validate identity uniqueness across the complete dated lifecycle, not only
    # rows active on the requested as-of date. This catches historical overlaps
    # that could otherwise leak into point-in-time joins or price histories.
    overlapping_intervals = []
    dated = []
    for row_index, row in enumerate(lifecycle):
        start = date.fromisoformat(row["valid_from"])
        end = date.fromisoformat(row["valid_to"]) if row.get("valid_to") is not None else date.max
        dated.append((row_index, row, start, end))
    for index, (left_index, left, left_start, left_end) in enumerate(dated):
        for right_index, right, right_start, right_end in dated[index + 1:]:
            if left_start <= right_end and right_start <= left_end:
                same_id = left["security_id"] == right["security_id"]
                same_symbol = left["symbol"] == right["symbol"]
                if same_id or same_symbol:
                    overlapping_intervals.append({
                        "left_row": left_index,
                        "right_row": right_index,
                        "security_id": left["security_id"] if same_id else None,
                        "symbol": left["symbol"] if same_symbol else None,
                    })
    if overlapping_intervals:
        errors.append({
            "error": "overlapping_lifecycle_identity_intervals",
            "count": len(overlapping_intervals),
            "conflicts": overlapping_intervals,
        })

    ids = [r["security_id"] for r in active]
    symbols = [r["symbol"] for r in active]
    duplicate_ids = sorted(x for x, n in Counter(ids).items() if n > 1)
    duplicate_symbols = sorted(x for x, n in Counter(symbols).items() if n > 1)
    counts = dict(Counter(r["instrument_type"] for r in active))
    for kind, expected in TARGET_COUNTS.items():
        if counts.get(kind, 0) != expected:
            errors.append({"error": "target_count_mismatch", "instrument_type": kind,
                           "expected": expected, "observed": counts.get(kind, 0)})
    if duplicate_ids:
        errors.append({"error": "duplicate_active_security_ids", "values": duplicate_ids})
    if duplicate_symbols:
        errors.append({"error": "duplicate_active_symbols", "values": duplicate_symbols})
    if require_primary_evidence:
        non_primary = [r for r in active if r.get("source_tier") != "primary"]
        if non_primary:
            errors.append({"error": "active_rows_lack_primary_source_tier", "count": len(non_primary)})
    identity_valid = not errors and len(active) == sum(TARGET_COUNTS.values())
    all_primary = bool(active) and all(r.get("source_tier") == "primary" for r in active)
    return {
        "as_of": effective_date.isoformat(),
        "input_lifecycle_rows": len(records),
        "valid_lifecycle_rows": len(lifecycle),
        "active_target_rows": len(active),
        "active_counts_by_type": counts,
        "target_counts": TARGET_COUNTS,
        "duplicate_active_security_ids": duplicate_ids,
        "duplicate_active_symbols": duplicate_symbols,
        "overlapping_lifecycle_identity_intervals": overlapping_intervals,
        "errors": errors,
        "manifest_verified": identity_valid,
        "identity_lookup_allowed": identity_valid,
        "promotion_allowed": identity_valid and all_primary,
        "identity_source_tiers": sorted({r["source_tier"] for r in active}),
        "policy": "effective_dated_identity_resolution_accepts_owner_or_credible_alternative_sources_no_nonprimary_promotion",
    }

def load_pinned_security_lookup(
    manifest_path, *, trusted_sha256: str, decision_cutoff: str,
):
    """Build a read-only identity lookup from a deployment-approved snapshot.

    The digest and path must originate in trusted server configuration, never
    HTTP input. This resolves identity only; it does not certify market data
    or admit records. Owner-provided and credible alternative source tiers
    are acceptable when the exact dated manifest is pinned, complete,
    unambiguous and traceable. This lookup resolves identity only: every
    returned identity explicitly has promotion_allowed=False. Data promotion
    requires separate evidence and authorization gates. Invalid or missing
    input denies all identities.
    """
    import hashlib
    import json
    from pathlib import Path
    from datetime import datetime, timedelta, timezone
    from types import MappingProxyType
    from .source_trust_registry import _utc

    def reject_duplicates(pairs):
        obj = {}
        for key, value in pairs:
            if key in obj:
                raise ValueError("duplicate_manifest_key")
            obj[key] = value
        return obj

    try:
        if not isinstance(trusted_sha256, str) or not re.fullmatch(
                r"[0-9a-f]{64}", trusted_sha256):
            return lambda symbol: None
        cutoff = _utc(decision_cutoff, "decision_cutoff")
        if cutoff > datetime.now(timezone.utc):
            return lambda symbol: None
        snapshot = _read_bounded_regular_file(
            manifest_path, limit=_MAX_IDENTITY_MANIFEST_BYTES)
        if hashlib.sha256(snapshot).hexdigest() != trusted_sha256:
            return lambda symbol: None
        manifest_text = snapshot.decode(json.detect_encoding(snapshot))
        if not _json_nesting_within_limit(manifest_text):
            return lambda symbol: None
        manifest = json.loads(
            manifest_text, object_pairs_hook=reject_duplicates,
            parse_constant=lambda _value: (_ for _ in ()).throw(
                ValueError("nonfinite_manifest_number")))
        if not isinstance(manifest, dict) or type(manifest.get("schema_version")) is not int or manifest["schema_version"] != 1:
            return lambda symbol: None
        as_of = cutoff.astimezone(timezone(timedelta(hours=5, minutes=45))).date()
        if manifest.get("as_of") != as_of.isoformat():
            return lambda symbol: None
        if _utc(manifest.get("published_at"), "published_at") > cutoff:
            return lambda symbol: None
        records = manifest["records"]
        report = validate_instrument_manifest(
            records, as_of=as_of.isoformat(), require_primary_evidence=False)
        if not report["manifest_verified"] or not report["identity_lookup_allowed"]:
            return lambda symbol: None
        active = {}
        for record in records:
            if (record["instrument_type"] in TARGET_COUNTS
                    and record["status"].casefold() in ACTIVE_STATUSES
                    and _parse_iso_date(record["valid_from"]) <= as_of
                    and (record.get("valid_to") is None
                         or as_of <= _parse_iso_date(record["valid_to"]))):
                active[record["symbol"]] = MappingProxyType({
                    "symbol": record["symbol"],
                    "security_id": record["security_id"],
                    "manifest_sha256": trusted_sha256,
                    "as_of": as_of.isoformat(),
                    "instrument_type": record["instrument_type"],
                    "source_tier": record["source_tier"],
                    "source_id": record["source_id"],
                    "evidence_id": record["evidence_id"],
                    "source_record_id": record["source_record_id"],
                    "identity_lookup_allowed": True,
                    # Identity resolution never grants market-data promotion.
                    "promotion_allowed": False,
                    "valid_from": record["valid_from"],
                    "valid_to": record.get("valid_to"),
                })
        return MappingProxyType(active).get
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError, RecursionError):
        return lambda symbol: None
