"""Server-side resolution of portfolio evidence identifiers.

Caller-supplied ``verified`` flags, raw prices and sector maps are never
trusted. Every identifier is resolved against the append-only evidence
store (or an explicitly injected record provider in tests), then bound to
the exact security identity, price, source, observation and availability
timestamps under a point-in-time analysis cutoff. Unresolvable,
provisional, quarantined, stale, future-dated, rights-denied or
identity-ambiguous records always resolve to ``unavailable`` — never to a
price.

Fail-closed dependencies:

- ``NEPSE_SECURITY_MASTER_JSON`` — path to a JSON list of effective-dated
  security-master records (see ``temporal_registry.SecurityMasterRecord``).
  When configured, price marks additionally require an unambiguous,
  primary-verified identity resolution at the record's session date.
- ``NEPSE_QUARANTINE_LEDGER`` / ``NEPSE_QUARANTINE_LEDGER_SHA256`` — pinned
  quarantine overlay (see ``quarantine_guard``). When unconfigured, verified
  market valuations are unavailable rather than silently unguarded.
- ``NEPSE_CORPORATE_ACTIONS_JSON`` — optional effective-dated corporate
  action records used only for status reporting; never auto-applied.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from . import evidence_store
from . import quarantine_guard
from .historical_scope import is_excluded_market_date
from . import runtime_generation
from . import temporal_registry

MAX_MARK_AGE_DAYS = 10
_MAX_EVIDENCE_ID = 200
NEPSE_TZ = ZoneInfo("Asia/Kathmandu")

# Only an explicit approval authorizes portfolio valuation use. "unknown",
# missing, denied, revoked, expired, review-required or unrecognized rights
# never authorize verified market values.
_AUTHORIZED_RIGHTS = {"approved"}

_UNSET = object()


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
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return value if parsed.isoformat() == value else None


def _decimal(value: Any) -> Decimal | None:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return result if result.is_finite() else None


def _analysis_cutoff(as_of: Any) -> tuple[datetime, str] | None:
    """Resolve the analysis cutoff to (instant_utc, session_day_npt).

    A bare date means end-of-day in the NEPSE timezone so intraday records
    for that session remain eligible without admitting later sessions.
    Instants are clamped to the actual current time so a future-dated
    analysis request cannot admit not-yet-available evidence.
    """
    now = _now()
    if as_of is None:
        instant = now
    elif isinstance(as_of, datetime):
        if as_of.tzinfo is None or as_of.utcoffset() is None:
            return None
        instant = as_of.astimezone(timezone.utc)
    elif isinstance(as_of, date):
        instant = datetime.combine(as_of, time.max, tzinfo=NEPSE_TZ).astimezone(timezone.utc)
    elif isinstance(as_of, str):
        text = as_of.strip()
        if _iso_day(text) is not None:
            instant = datetime.combine(date.fromisoformat(text), time.max,
                                       tzinfo=NEPSE_TZ).astimezone(timezone.utc)
        else:
            parsed = _parse_ts(text)
            if parsed is None:
                return None
            instant = parsed
    else:
        return None
    if instant > now:
        instant = now
    session_day = instant.astimezone(NEPSE_TZ).date().isoformat()
    return instant, session_day


def _load_record(evidence_id: str, database_path=None) -> dict | None:
    """Fetch one normalized evidence record by id without scanning the store."""
    return evidence_store.load_evidence_record(
        record_id=evidence_id, database_path=database_path)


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


def _quarantine_keys(quarantine_keys):
    """Resolve the quarantine key set or an unavailable marker.

    Returns (keys, error_reason). A configured-but-invalid registry fails
    closed; an unconfigured registry also fails closed for verified market
    valuations because quarantine state cannot be established.
    """
    if quarantine_keys is not _UNSET:
        if quarantine_keys is None:
            return frozenset(), None  # explicit opt-out for injected fixtures
        try:
            return frozenset(quarantine_keys), None
        except TypeError:
            return None, "quarantine_registry_invalid"
    try:
        keys = quarantine_guard.runtime_quarantine_keys()
    except Exception:
        return None, "quarantine_registry_invalid"
    if keys is None:
        return None, "quarantine_registry_unavailable"
    return keys, None


def _quarantine_blocks(record: dict, symbol: str, session_day: str | None,
                       keys) -> bool:
    """Row-level markers always apply; the pinned ledger adds (symbol, day)."""
    if quarantine_guard.is_quarantined(record):
        return True
    if keys is None or session_day is None:
        return False
    return (symbol.strip().upper(), session_day) in keys


_JSON_CACHE: dict[str, tuple] = {}


def _load_json_records(env_name: str, factory):
    """Load and validate a JSON record file, cached by path+mtime+size.

    Returns None when unconfigured, [] when configured but invalid/empty.
    When a runtime generation manifest is pinned, the artifact digest
    must also match the generation entry for ``env_name`` — a mixed
    generation fails closed (T09).
    """
    path = os.getenv(env_name, "").strip()
    if not path:
        return None
    try:
        p = Path(path).expanduser()
        stat = p.stat()
        gen_token = (
            os.getenv("NEPSE_RUNTIME_GENERATION_JSON", "").strip(),
            os.getenv("NEPSE_RUNTIME_GENERATION_SHA256", "").strip())
        key = (str(p), stat.st_mtime_ns, stat.st_size, env_name,
               gen_token)
    except OSError:
        return []
    if key in _JSON_CACHE:
        return _JSON_CACHE[key]
    if not runtime_generation.artifact_authorized(env_name, p):
        _JSON_CACHE[key] = []
        return []
    try:
        raw = json.loads(p.read_text())
        if not isinstance(raw, list):
            result = []
        else:
            result = []
            for item in raw:
                if not isinstance(item, dict):
                    result = []
                    break
                try:
                    result.append(factory(item))
                except Exception:
                    result = []
                    break
    except Exception:
        result = []
    _JSON_CACHE[key] = result
    return result


def _security_master_factory(item) -> temporal_registry.SecurityMasterRecord:
    return temporal_registry.SecurityMasterRecord(
        security_id=item["security_id"], symbol=item["symbol"],
        instrument_type=item["instrument_type"], status=item["status"],
        valid_from=date.fromisoformat(item["valid_from"]),
        valid_to=(date.fromisoformat(item["valid_to"])
                  if item.get("valid_to") else None),
        evidence_id=item["evidence_id"],
        evidence_tier=item.get("evidence_tier", "current_snapshot_only"),
        stable_id_verified=bool(item.get("stable_id_verified", False)),
        effective_date_verified=bool(item.get("effective_date_verified", False)))


_SECURITY_MASTER_PROVENANCE_ENV = "NEPSE_SECURITY_MASTER_PROVENANCE_JSON"
_SECURITY_MASTER_PROVENANCE_SHA_ENV = "NEPSE_SECURITY_MASTER_PROVENANCE_SHA256"


def _security_master_provenance_check(
        records: list[temporal_registry.SecurityMasterRecord]
        ) -> tuple[bool, str | None]:
    """Authenticated-provenance boundary for the security master.

    Returns ``(ok, rejection_reason)``. When
    ``NEPSE_SECURITY_MASTER_PROVENANCE_JSON`` (+ ``_SHA256``) is
    configured, the pinned ``artifact_provenance.v1`` sidecar must match
    its digest, its ``artifact_sha256`` must equal the SHA-256 of the
    configured master file bytes, and — whenever any record carries
    verification flags — ``admission_sha256`` must be a 64-hex digest
    binding the artifact to an independently admitted manifest.

    When the provenance envs are absent the legacy pinned-file trust
    model applies only to artifacts with **no** verification flags —
    any record carrying ``stable_id_verified`` or
    ``effective_date_verified`` requires the authenticated provenance
    boundary (AC-01: embedded flags alone never authorize). An
    incomplete pin or any mismatch fails closed. The rejection reason
    is a stable machine-readable token for diagnostics (AC-03).
    """
    prov_path = os.getenv(_SECURITY_MASTER_PROVENANCE_ENV, "").strip()
    prov_sha = os.getenv(_SECURITY_MASTER_PROVENANCE_SHA_ENV, "").strip()
    flagged = any(r.stable_id_verified or r.effective_date_verified
                  for r in records)
    if not prov_path and not prov_sha:
        # No provenance configured: only unflagged (review-only)
        # artifacts may resolve. Flagged records have no authenticated
        # authorization path and must not verify identities.
        if flagged:
            return False, "authorization_unavailable:no_provenance_pin"
        return True, None
    if not prov_path or not prov_sha:
        return False, "authorization_rejected:incomplete_provenance_pin"
    master_path = os.getenv("NEPSE_SECURITY_MASTER_JSON", "").strip()
    if not master_path:
        return False, "authorization_rejected:master_path_missing"
    try:
        prov_raw = Path(prov_path).expanduser().read_bytes()
    except Exception:
        return False, "authorization_rejected:provenance_unreadable"
    if not runtime_generation.artifact_authorized(
            _SECURITY_MASTER_PROVENANCE_ENV, prov_path):
        return False, "authorization_rejected:generation_mismatch"
    if hashlib.sha256(prov_raw).hexdigest() != prov_sha.lower():
        return False, "authorization_rejected:provenance_digest_mismatch"
    try:
        prov = json.loads(prov_raw.decode("utf-8"))
    except Exception:
        return False, "authorization_rejected:provenance_not_json"
    if not isinstance(prov, dict) or \
            prov.get("schema_version") != "artifact_provenance.v1":
        return False, "authorization_rejected:provenance_schema"
    artifact_sha = prov.get("artifact_sha256")
    try:
        master_raw = Path(master_path).expanduser().read_bytes()
    except Exception:
        return False, "authorization_rejected:master_unreadable"
    if artifact_sha != hashlib.sha256(master_raw).hexdigest():
        return False, "authorization_rejected:artifact_digest_mismatch"
    # Revocation/supersession: a provenance sidecar that declares
    # the bound approval revoked or superseded invalidates the
    # authorization immediately — stale cached artifacts cannot
    # keep authorizing runtime decisions (T06).
    if prov.get("revoked_at") or prov.get("superseded_by") or \
            prov.get("status") in ("REVOKED", "SUPERSEDED"):
        return False, "authorization_rejected:revoked_or_superseded"
    if flagged:
        adm = prov.get("admission_sha256")
        if not (isinstance(adm, str) and len(adm) == 64 and
                all(ch in "0123456789abcdef" for ch in adm.lower())):
            return False, "authorization_rejected:missing_admission_binding"
    # Optional expiry: a provenance sidecar may declare valid_until;
    # expired or malformed values invalidate the authorization.
    valid_until = prov.get("valid_until")
    if valid_until is not None:
        try:
            until = datetime.fromisoformat(
                str(valid_until).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return False, "authorization_rejected:invalid_valid_until"
        if until.tzinfo is None or until.utcoffset() is None \
                or until <= datetime.now(timezone.utc):
            return False, "authorization_rejected:authorization_expired"
    return True, None


def _security_master_provenance_ok(
        records: list[temporal_registry.SecurityMasterRecord]) -> bool:
    """Boolean wrapper over :func:`_security_master_provenance_check`."""
    return _security_master_provenance_check(records)[0]


def _load_security_master() -> list[temporal_registry.SecurityMasterRecord] | None:
    """Load the configured security master; None when not configured.

    The loaded snapshot must additionally pass lifecycle validation
    (duplicate/conflicting identities and overlapping intervals fail
    closed to an empty, unusable master) and — when the provenance envs
    are configured — the authenticated artifact-provenance boundary."""
    records = _load_json_records("NEPSE_SECURITY_MASTER_JSON",
                                 _security_master_factory)
    if records is None or not records:
        return records
    try:
        temporal_registry.validate_security_master_snapshot(records)
    except Exception:
        return []
    if not _security_master_provenance_ok(records):
        return []
    return records


def _resolve_identity(symbol: str, session_day: str, *,
                      security_master=_UNSET, record: dict | None = None):
    """Resolve permanent security identity at the session date.

    Returns (status, detail). ``security_master`` accepts an explicit record
    iterable for tests; ``None`` means "not configured" only when the env
    file is absent — an explicitly empty list is a configured-but-empty
    master and fails closed.
    """
    if security_master is _UNSET:
        master = _load_security_master()
        if master is None:
            return "unverified", {"reason": "security_master_not_configured"}
    else:
        master = security_master
        if master is None:
            return "unverified", {"reason": "security_master_not_configured"}
    if not master:
        return "unverified", {"reason": "security_master_empty"}
    scoped = [r for r in master if getattr(r, "symbol", None) == symbol]
    if not scoped:
        return "rejected", {"reason": "security_not_in_master"}
    try:
        day = date.fromisoformat(session_day)
        resolution = temporal_registry.security_as_of(scoped, day)
    except Exception as exc:
        return "unverified", {"reason": f"security_master_invalid:{type(exc).__name__}"}
    status = resolution.get("status")
    if status == "resolved":
        record_identity = record.get("security_id") if isinstance(record, dict) else None
        if record_identity is not None and str(record_identity) != resolution["record"].security_id:
            return "rejected", {"reason": "security_identity_mismatch",
                                "security_id": resolution["record"].security_id}
        return "resolved", {"security_id": resolution["record"].security_id,
                            "evidence_ids": resolution.get("evidence_ids", [])}
    if status == "ambiguous":
        return "rejected", {"reason": "ambiguous_security_identity"}
    if status == "not_found":
        return "rejected", {"reason": "security_not_in_master"}
    return "rejected", {"reason": "security_identity_unverified"}


def resolve_price_mark(evidence_id: Any, symbol: str, *,
                       as_of: Any = None,
                       max_age_days: int = MAX_MARK_AGE_DAYS,
                       database_path=None,
                       record_provider=None,
                       quarantine_keys=_UNSET,
                       security_master=_UNSET) -> dict:
    """Resolve an evidence id to a verified price mark or an unavailable status.

    ``record_provider`` is an injection seam for tests; production callers
    must leave it None so resolution always hits the trusted evidence store.
    ``quarantine_keys=None`` explicitly declares an empty quarantine set for
    synthetic fixtures; the default requires the pinned runtime ledger.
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

    cutoff = _analysis_cutoff(as_of)
    if cutoff is None:
        return {**base, "evidence_id": eid, "reason": "invalid_analysis_cutoff"}
    cutoff_instant, cutoff_day = cutoff

    try:
        if record_provider is not None:
            record = record_provider(eid)
        else:
            record = _load_record(eid, database_path)
    except Exception:
        return {**base, "reason": "evidence_store_unavailable"}
    if record is None:
        return {**base, "evidence_id": eid, "reason": "unknown_evidence_id"}

    def reject(reason, **extra):
        return {**base, "evidence_id": eid, "record_id": record.get("record_id"),
                **extra, "reason": reason}

    if record.get("record_type") != "ohlcv":
        return reject("wrong_record_type")
    rec_symbol = str(record.get("symbol") or "").strip().upper()
    if rec_symbol != ticker:
        return reject("symbol_mismatch")
    if record.get("source_validation_status") != "verified" \
            or record.get("finality_status") != "final":
        return reject("record_not_admitted")

    session_day = _iso_day(record.get("session_date"))
    if session_day is None:
        return reject("missing_session_date")
    available_at = _parse_ts(record.get("available_at"))
    if available_at is None:
        return reject("missing_available_at")
    now = _now()
    if available_at > now:
        return reject("future_dated_record")
    if available_at > cutoff_instant:
        return reject("available_after_analysis_cutoff",
                      session_date=session_day)
    if session_day > cutoff_day:
        return reject("future_session", session_date=session_day)
    if is_excluded_market_date(session_day):
        return reject("excluded_historical_period_2011_2014",
                      session_date=session_day)
    try:
        age = (date.fromisoformat(cutoff_day) - date.fromisoformat(session_day)).days
    except ValueError:
        return reject("invalid_session_date", session_date=session_day)
    if age > max_age_days:
        return reject("stale_record", session_date=session_day)
    observed_at = _parse_ts(record.get("observed_at"))
    if observed_at is not None and observed_at > cutoff_instant:
        return reject("observed_after_analysis_cutoff", session_date=session_day)

    keys, quarantine_error = _quarantine_keys(quarantine_keys)
    if quarantine_error is not None:
        return reject(quarantine_error, session_date=session_day)
    if _quarantine_blocks(record, ticker, session_day, keys):
        return reject("quarantined_record", session_date=session_day)

    identity_status, identity = _resolve_identity(
        ticker, session_day, security_master=security_master, record=record)
    if identity_status == "rejected":
        return reject(identity["reason"], session_date=session_day,
                      security_id=identity.get("security_id"))
    if identity_status == "unverified":
        return reject(identity["reason"], session_date=session_day)

    price = _decimal(record.get("close"))
    if price is None or price <= 0:
        return reject("invalid_price", session_date=session_day)

    if record_provider is None:
        rights = _capture_rights(record, database_path)
    else:
        rights = str(record.get("rights_status") or "unknown")
    if rights.strip().lower() not in _AUTHORIZED_RIGHTS:
        return reject("source_rights_not_authorized", session_date=session_day,
                      rights_status=rights)

    return {
        "status": "resolved",
        "evidence_id": eid,
        "record_id": record.get("record_id"),
        "price": str(price),
        "as_of": session_day,
        "session_date": session_day,
        "available_at": available_at.isoformat(),
        "source_id": record.get("source_id"),
        "fetch_id": record.get("fetch_id"),
        "source_payload_sha256": record.get("source_payload_sha256"),
        "rights_status": rights,
        "security_id": identity.get("security_id"),
        "reason": None,
    }


def _membership_cutoff(as_of: str):
    return _analysis_cutoff(as_of)


def resolve_sector_membership(symbol: str, *, as_of: str,
                              database_path=None,
                              record_provider=None,
                              quarantine_keys=_UNSET,
                              security_master=_UNSET) -> dict | None:
    """Resolve effective-dated sector membership for a symbol at a date.

    Returns the membership record only when verified/final records cover
    ``as_of``, were available by the cutoff, carry provenance and resolve
    to a single unambiguous sector. Conflicting overlapping memberships
    with different sectors fail closed unless a strictly later
    ``effective_from`` provides an authoritative resolution.
    """
    ticker = str(symbol or "").strip().upper()
    cutoff = _membership_cutoff(as_of)
    if not ticker or cutoff is None:
        return None
    cutoff_instant, cutoff_day = cutoff
    keys, quarantine_error = _quarantine_keys(quarantine_keys)
    if quarantine_error is not None or keys is None:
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
    covering = []
    for record in records:
        if record.get("record_type") != "sector_membership":
            continue
        if record.get("source_validation_status") != "verified" \
                or record.get("finality_status") != "final":
            continue
        start = _iso_day(record.get("effective_from") or record.get("start_date"))
        end = _iso_day(record.get("effective_to") or record.get("end_date"))
        if start is None or start > cutoff_day:
            continue
        if end is not None and end < cutoff_day:
            continue
        available = _parse_ts(record.get("available_at"))
        if available is None or available > cutoff_instant:
            continue
        if not record.get("source_id") or not record.get("record_id"):
            continue
        sector = record.get("sector")
        if not isinstance(sector, str) or not sector.strip():
            continue
        rights = str(record.get("rights_status") or "unknown") \
            if record_provider is not None else _capture_rights(record, database_path)
        if rights.strip().lower() not in _AUTHORIZED_RIGHTS:
            continue
        if quarantine_guard.is_quarantined(record) or \
                (ticker, cutoff_day) in keys:
            continue
        identity_status, _ = _resolve_identity(
            ticker, cutoff_day, security_master=security_master, record=record)
        if identity_status != "resolved":
            continue
        covering.append({"symbol": ticker, "sector": sector.strip(),
                         "effective_from": start, "effective_to": end,
                         "record_id": record.get("record_id"),
                         "source_id": record.get("source_id"),
                         "security_id": _.get("security_id"),
                         "available_at": record.get("available_at")})
    if not covering:
        return None
    latest_start = max(c["effective_from"] or "" for c in covering)
    contenders = [c for c in covering if (c["effective_from"] or "") == latest_start]
    sectors = {c["sector"] for c in contenders}
    if len(sectors) != 1:
        return None  # ambiguous conflicting membership at the same boundary
    winner = contenders[0]
    # Any strictly-earlier conflicting membership is superseded by the
    # latest effective_from boundary; same-boundary conflicts already failed.
    return winner


def resolve_sector_map(symbols, *, as_of: str, database_path=None,
                       quarantine_keys=_UNSET, security_master=_UNSET) -> dict:
    """Build a symbol->sector map only from resolvable verified memberships."""
    result = {}
    for symbol in symbols:
        membership = resolve_sector_membership(
            symbol, as_of=as_of, database_path=database_path,
            quarantine_keys=quarantine_keys, security_master=security_master)
        if membership and membership.get("sector"):
            result[str(symbol).strip().upper()] = str(membership["sector"])
    return result


def _corporate_action_factory(item) -> temporal_registry.CorporateActionRecord:
    return temporal_registry.CorporateActionRecord(
        action_id=item["action_id"], security_id=item["security_id"],
        action_type=item["action_type"],
        ex_date=date.fromisoformat(item["ex_date"]),
        announced_at=item["announced_at"], available_at=item["available_at"],
        factor=item.get("factor"), evidence_id=item["evidence_id"],
        evidence_tier=item.get("evidence_tier", "unverified"),
        verification_status=item.get("verification_status", "unverified"),
        adjustment_factor_verified=bool(item.get("adjustment_factor_verified", False)))


def _load_corporate_actions() -> list[temporal_registry.CorporateActionRecord] | None:
    return _load_json_records("NEPSE_CORPORATE_ACTIONS_JSON", _corporate_action_factory)


def corporate_action_status(symbol: str, *, as_of: str | None = None,
                            security_master=_UNSET,
                            corporate_actions=_UNSET) -> dict:
    """Report corporate-action state for a holding. Never mutates quantity
    or cost basis; adjustments require verified primary evidence and are
    surfaced as review-only status, not applied automatically."""
    ticker = str(symbol or "").strip().upper()
    day = date.today()
    if as_of:
        parsed = _iso_day(as_of)
        if parsed is None:
            return {"status": "unavailable", "reason": "invalid_as_of"}
        day = date.fromisoformat(parsed)
    if security_master is _UNSET:
        master = _load_security_master()
    else:
        master = security_master
    if corporate_actions is _UNSET:
        actions = _load_corporate_actions()
    else:
        actions = corporate_actions
    normalized_actions = []
    if actions is not None:
        for item in actions:
            if isinstance(item, temporal_registry.CorporateActionRecord):
                normalized_actions.append(item)
            elif isinstance(item, dict):
                try:
                    normalized_actions.append(_corporate_action_factory(item))
                except Exception:
                    return {**base, "status": "unavailable",
                            "reason": "invalid_corporate_action_record"}
            else:
                return {**base, "status": "unavailable",
                        "reason": "invalid_corporate_action_record"}
        actions = normalized_actions
    base = {"symbol": ticker, "as_of": day.isoformat(),
            "quantity_adjusted": False, "cost_basis_adjusted": False,
            "recommendation": None}
    if master is None or actions is None:
        return {**base, "status": "unavailable",
                "reason": "security_master_or_actions_not_configured"}
    if not master or not actions:
        return {**base, "status": "no_known_actions" if master else "unavailable",
                "reason": "security_master_empty" if not master else "no_corporate_action_records"}
    try:
        identity_status, identity = _resolve_identity(
            ticker, day.isoformat(), security_master=master)
        if identity_status != "resolved":
            return {**base, "status": "unavailable",
                    "reason": identity.get("reason", "identity_unresolved")}
        decision_time = datetime.now(timezone.utc).isoformat()
        result = temporal_registry.corporate_actions_as_of(
            actions, identity["security_id"], decision_time)
    except Exception as exc:
        return {**base, "status": "unavailable",
                "reason": f"corporate_action_resolution_failed:{type(exc).__name__}"}
    if result["adjustment_eligible_count"]:
        status = "verified_adjustments_available_review_only"
    elif result["included_count"]:
        status = "verified_non_adjusting_actions"
    elif result["excluded_unverified_count"]:
        status = "unverified_actions_present"
    else:
        status = "no_known_actions"
    return {**base, "status": status,
            "security_id": identity.get("security_id"),
            "included_count": result["included_count"],
            "adjustment_eligible_count": result["adjustment_eligible_count"],
            "unverified_count": result["excluded_unverified_count"],
            "late_action_count": result["late_action_count"],
            "note": "Corporate actions are reported for review only; quantities "
                    "and cost basis are never auto-adjusted."}
