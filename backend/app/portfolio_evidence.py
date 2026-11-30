"""Server-side resolution of portfolio evidence identifiers.

Caller-supplied ``verified`` flags and arbitrary ``evidence_id`` strings are
never trusted. Every identifier is resolved against the append-only evidence
store (or an explicitly injected record provider in tests), then bound to the
exact security identity, price, source, observation and availability
timestamps. Unresolvable, provisional, quarantined, stale, future-dated or
rights-denied records always resolve to ``unavailable`` — never to a price.
"""
from __future__ import annotations

import json
import os
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from . import evidence_store
from . import quarantine_guard

MAX_MARK_AGE_DAYS = 10
_MAX_EVIDENCE_ID = 200
_DENIED_RIGHTS = {"denied", "prohibited", "revoked", "restricted"}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_ts(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed.astimezone(timezone.utc)


def _iso_day(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value).isoformat() if date.fromisoformat(value).isoformat() == value else None
    except ValueError:
        return None


def _decimal(value: Any) -> Decimal | None:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return result if result.is_finite() else None


def _load_record(evidence_id: str, database_path=None) -> dict | None:
    """Fetch one normalized evidence record by id from the trusted store."""
    records = evidence_store.load_evidence_records(
        database_path=database_path, include_provisional=True)
    for record in records:
        if record.get("record_id") == evidence_id:
            return record
    return None


def _capture_rights(record: dict, database_path=None) -> str:
    """Resolve source rights for the record's capture; 'unknown' on failure."""
    try:
        con = evidence_store._connect(database_path)
        try:
            row = con.execute(
                "SELECT rights_status FROM source_captures WHERE fetch_id = ?",
                [record.get("fetch_id")]).fetchone()
            return str(row[0]) if row else "unknown"
        finally:
            con.close()
    except Exception:
        return "unknown"


def _quarantine_blocks(symbol: str, session_day: str | None) -> bool:
    keys = quarantine_guard.runtime_quarantine_keys()
    if keys is None or session_day is None:
        return False
    return quarantine_guard.is_quarantined({"symbol": symbol, "session_date": session_day}) or \
        (symbol.strip().upper(), session_day) in keys


def resolve_price_mark(evidence_id: Any, symbol: str, *,
                       as_of: str | None = None,
                       max_age_days: int = MAX_MARK_AGE_DAYS,
                       database_path=None,
                       record_provider=None) -> dict:
    """Resolve an evidence id to a verified price mark or an unavailable status.

    ``record_provider`` is an injection seam for tests; production callers must
    leave it None so resolution always hits the trusted evidence store.
    """
    base = {"status": "unavailable", "evidence_id": None, "price": None,
            "as_of": None, "session_date": None, "source_id": None,
            "record_id": None, "available_at": None, "reason": None}
    if not isinstance(evidence_id, str) or not evidence_id.strip() \
            or len(evidence_id) > _MAX_EVIDENCE_ID:
        return {**base, "reason": "invalid_evidence_id"}
    ticker = str(symbol or "").strip().upper()
    if not ticker:
        return {**base, "reason": "missing_symbol"}
    eid = evidence_id.strip()

    try:
        if record_provider is not None:
            record = record_provider(eid)
        else:
            record = _load_record(eid, database_path)
    except Exception:
        return {**base, "reason": "evidence_store_unavailable"}
    if record is None:
        return {**base, "evidence_id": eid, "reason": "unknown_evidence_id"}

    if record.get("record_type") != "ohlcv":
        return {**base, "evidence_id": eid, "record_id": record.get("record_id"),
                "reason": "wrong_record_type"}
    rec_symbol = str(record.get("symbol") or "").strip().upper()
    if rec_symbol != ticker:
        return {**base, "evidence_id": eid, "record_id": record.get("record_id"),
                "reason": "symbol_mismatch"}
    if record.get("source_validation_status") != "verified" \
            or record.get("finality_status") != "final":
        return {**base, "evidence_id": eid, "record_id": record.get("record_id"),
                "reason": "record_not_admitted"}

    session_day = _iso_day(record.get("session_date"))
    available_at = _parse_ts(record.get("available_at"))
    if available_at is None:
        return {**base, "evidence_id": eid, "record_id": record.get("record_id"),
                "reason": "missing_available_at"}
    now = _now()
    if available_at > now:
        return {**base, "evidence_id": eid, "record_id": record.get("record_id"),
                "reason": "future_dated_record"}
    cutoff_day = _iso_day(as_of) if as_of else now.date().isoformat()
    if session_day is not None:
        if session_day > cutoff_day:
            return {**base, "evidence_id": eid, "record_id": record.get("record_id"),
                    "reason": "future_session"}
        age = (date.fromisoformat(cutoff_day) - date.fromisoformat(session_day)).days
        if age > max_age_days:
            return {**base, "evidence_id": eid, "record_id": record.get("record_id"),
                    "session_date": session_day, "reason": "stale_record"}
    if _quarantine_blocks(ticker, session_day):
        return {**base, "evidence_id": eid, "record_id": record.get("record_id"),
                "session_date": session_day, "reason": "quarantined_record"}

    price = _decimal(record.get("close"))
    if price is None or price <= 0:
        return {**base, "evidence_id": eid, "record_id": record.get("record_id"),
                "session_date": session_day, "reason": "invalid_price"}

    rights = _capture_rights(record, database_path) if record_provider is None else "unknown"
    if rights.lower() in _DENIED_RIGHTS:
        return {**base, "evidence_id": eid, "record_id": record.get("record_id"),
                "session_date": session_day, "reason": "source_rights_denied"}

    return {
        "status": "resolved",
        "evidence_id": eid,
        "record_id": record.get("record_id"),
        "price": str(price),
        "as_of": session_day or available_at.date().isoformat(),
        "session_date": session_day,
        "available_at": available_at.isoformat(),
        "source_id": record.get("source_id"),
        "fetch_id": record.get("fetch_id"),
        "source_payload_sha256": record.get("source_payload_sha256"),
        "rights_status": rights,
        "reason": None,
    }


def resolve_sector_membership(symbol: str, *, as_of: str,
                              database_path=None,
                              record_provider=None) -> dict | None:
    """Resolve effective-dated sector membership for a symbol at a date.

    Returns the membership record only when a verified/final
    ``sector_membership`` record covers ``as_of`` with valid provenance.
    Otherwise None — callers must keep sector exposure unavailable.
    """
    ticker = str(symbol or "").strip().upper()
    day = _iso_day(as_of)
    if not ticker or day is None:
        return None
    try:
        if record_provider is not None:
            records = record_provider(ticker)
        else:
            records = [r for r in evidence_store.load_evidence_records(
                database_path=database_path, record_type="sector_membership",
                include_provisional=True) if str(r.get("symbol", "")).strip().upper() == ticker]
    except Exception:
        return None
    best = None
    for record in records:
        if record.get("record_type") != "sector_membership":
            continue
        if record.get("source_validation_status") != "verified" \
                or record.get("finality_status") != "final":
            continue
        start = _iso_day(record.get("effective_from") or record.get("start_date"))
        end = _iso_day(record.get("effective_to") or record.get("end_date"))
        if start is None or start > day:
            continue
        if end is not None and end < day:
            continue
        available = _parse_ts(record.get("available_at"))
        if available is None or available > _now():
            continue
        if not record.get("source_id") or not record.get("record_id"):
            continue
        if _quarantine_blocks(ticker, day):
            continue
        candidate = {"symbol": ticker, "sector": record.get("sector"),
                     "effective_from": start, "effective_to": end,
                     "record_id": record.get("record_id"),
                     "source_id": record.get("source_id"),
                     "available_at": record.get("available_at")}
        if best is None or (start or "") > (best["effective_from"] or ""):
            best = candidate
    return best


def resolve_sector_map(symbols, *, as_of: str, database_path=None) -> dict:
    """Build a symbol->sector map only from resolvable verified memberships."""
    result = {}
    for symbol in symbols:
        membership = resolve_sector_membership(symbol, as_of=as_of,
                                               database_path=database_path)
        if membership and membership.get("sector"):
            result[str(symbol).strip().upper()] = str(membership["sector"])
    return result
