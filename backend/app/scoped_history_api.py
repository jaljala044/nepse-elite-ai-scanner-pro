"""Authenticated, read-only lifecycle-scoped historical readiness API.

The route consumes only repository/deployment-owned evidence. It never accepts
caller-supplied OHLCV, calendar, lifecycle, rights, identity or eligibility.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .historical_scope import ARCHIVE_START, EXCHANGE_ZONE, audit_scope
from .scoped_historical_eligibility import review_scoped_history
from .scanner_eligibility import APPROVED_SOURCES, load_reviewed_rows
from .session_calendar import load_calendar


ROOT = Path(__file__).resolve().parents[2]
CALENDAR_PATH = ROOT / "data/reference/nepse_session_calendar.csv"
LIFECYCLE_PATH = ROOT / "data/reference/nepse_equity_lifecycle_coverage_input_2026-11-26.csv"
CANONICAL_ROWS_PATH = ROOT / "data/reference/scanner_canonical_reviewed_rows.json"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_REQUIRED_LIFECYCLE_FIELDS = {
    "security_id", "symbol", "valid_from", "valid_to",
    "valid_from_evidence_status", "valid_from_evidence_uri",
    "valid_from_evidence_artifact", "valid_from_evidence_sha256",
    "valid_to_evidence_artifact", "valid_to_evidence_sha256",
    "lifecycle_events_artifact", "lifecycle_events_sha256",
    "lifecycle_completeness_status", "lifecycle_rights_status",
    "lifecycle_rights_artifact", "lifecycle_rights_sha256",
    "suspensions_artifact", "suspensions_sha256",
    "valid_from_evidence_available_at", "valid_to_evidence_available_at",
    "lifecycle_events_available_at", "lifecycle_rights_available_at",
    "suspensions_available_at",
}
_REQUIRED_ROW_FIELDS = {
    "observation_status", "evidence_id", "source_id", "source_payload_sha256",
    "available_at", "rights_status", "rights_evidence_id",
    "rights_evidence_artifact", "rights_evidence_sha256",
    "adjustment_basis", "price_basis_reviewed", "price_basis_status",
    "price_basis_evidence_id", "price_basis_evidence_artifact",
    "price_basis_evidence_sha256",
    "corporate_action_status", "corporate_action_evidence_id",
    "corporate_action_evidence_artifact", "corporate_action_evidence_sha256",
    "source_payload_artifact",
}
_OHLCV_FIELDS = ("open", "high", "low", "close", "volume")
_REQUIRED_WARMUP_SESSIONS = 200
_MINIMUM_IN_WINDOW_SESSIONS = 120


class ScopedHistoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str = Field(min_length=1, max_length=16, pattern=r"^[A-Z0-9.-]+$")
    available_as_of: str
    years: Literal[3, 5] = 3


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _available_at_not_after(value: str, cutoff: datetime) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return False
    return (parsed.tzinfo is not None and parsed.utcoffset() is not None
            and parsed.astimezone(timezone.utc) <= cutoff.astimezone(timezone.utc))


def _warmup_start(calendar: dict, scope_start: str, cutoff: str,
                  required_sessions: int) -> date | None:
    cutoff_dt = datetime.fromisoformat(cutoff.replace("Z", "+00:00"))
    if cutoff_dt.tzinfo is None or cutoff_dt.utcoffset() is None:
        raise ValueError("warmup_cutoff_must_be_timezone_aware")
    eligible = []
    scope_start_day = date.fromisoformat(scope_start)
    for day_value, row in calendar.items():
        day = day_value if type(day_value) is date else date.fromisoformat(str(day_value))
        if not ARCHIVE_START <= day < scope_start_day or row.get("status") not in {
            "verified_open", "verified_exceptional_open"
        }:
            continue
        if _available_at_not_after(row.get("verified_at_utc"), cutoff_dt):
            eligible.append(day)
    eligible.sort()
    if len(eligible) < required_sessions:
        return None
    return eligible[-required_sessions]


def _select_symbol_rows(canonical_rows: dict, symbol: str,
                        audit_start: str, scope_end: str) -> list[dict]:
    start_day, end_day = date.fromisoformat(audit_start), date.fromisoformat(scope_end)
    selected = []
    for (row_symbol, day_text), row in canonical_rows.items():
        if row_symbol != symbol:
            continue
        day = day_text if type(day_text) is date else date.fromisoformat(str(day_text))
        if start_day <= day <= end_day:
            selected.append(dict(row))
    return selected


def _read_snapshot(path: Path) -> tuple[bytes, str]:
    try:
        with path.open("rb") as handle:
            raw = handle.read()
    except OSError as exc:
        raise ValueError("scoped_evidence_file_unavailable") from exc
    return raw, _sha256(raw)


def _verify_repository_artifact(relative_path: str, expected_sha256: str) -> bytes:
    if (not isinstance(relative_path, str) or not relative_path.strip()
            or not isinstance(expected_sha256, str)
            or not _SHA256.fullmatch(expected_sha256)):
        raise ValueError("lifecycle_artifact_reference_invalid")
    relative = Path(relative_path)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("lifecycle_artifact_path_invalid")
    candidate = ROOT / relative
    if candidate.is_symlink():
        raise ValueError("lifecycle_artifact_symlink_denied")
    try:
        path = candidate.resolve(strict=True)
    except OSError as exc:
        raise ValueError("lifecycle_artifact_path_invalid") from exc
    if not path.is_relative_to(ROOT) or not path.is_file():
        raise ValueError("lifecycle_artifact_path_invalid")
    raw = path.read_bytes()
    if not raw or _sha256(raw) != expected_sha256:
        raise ValueError("lifecycle_artifact_digest_mismatch")
    return raw


class ScopedEvidenceUnavailable(ValueError):
    """Server-owned evidence is missing, invalid or not sufficiently reviewed."""


class InvalidScopedCutoff(ValueError):
    """Caller supplied an invalid or future point-in-time cutoff."""


def _load_inputs(symbol: str, cutoff: str, years: int) -> dict:
    calendar_raw, calendar_sha = _read_snapshot(CALENDAR_PATH)
    calendar = load_calendar(CALENDAR_PATH)
    if _read_snapshot(CALENDAR_PATH)[1] != calendar_sha:
        raise ValueError("calendar_changed_during_read")

    canonical_raw, canonical_sha = _read_snapshot(CANONICAL_ROWS_PATH)
    canonical_rows = load_reviewed_rows(CANONICAL_ROWS_PATH)
    if _read_snapshot(CANONICAL_ROWS_PATH)[1] != canonical_sha:
        raise ValueError("canonical_rows_changed_during_read")
    try:
        canonical_document = json.loads(canonical_raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError("canonical_rows_manifest_invalid") from exc
    if (not isinstance(canonical_document, dict)
            or canonical_document.get("schema_version") != 1
            or not isinstance(canonical_document.get("records"), list)):
        raise ValueError("canonical_rows_manifest_invalid")

    lifecycle_raw, lifecycle_sha = _read_snapshot(LIFECYCLE_PATH)
    try:
        reader = csv.DictReader(io.StringIO(lifecycle_raw.decode("utf-8-sig"), newline=""))
        headers = set(reader.fieldnames or [])
        lifecycle_rows = list(reader)
    except (UnicodeDecodeError, csv.Error) as exc:
        raise ValueError("lifecycle_manifest_invalid") from exc
    lifecycle_by_symbol = {}
    for row in lifecycle_rows:
        row_symbol = (row.get("symbol") or "").strip().upper()
        if not row_symbol or row_symbol in lifecycle_by_symbol:
            raise ValueError("lifecycle_symbol_missing_or_duplicate")
        lifecycle_by_symbol[row_symbol] = row

    cutoff_dt = datetime.fromisoformat(cutoff.replace("Z", "+00:00"))
    if cutoff_dt.tzinfo is None or cutoff_dt.utcoffset() is None:
        raise ValueError("scoped_cutoff_must_be_timezone_aware")
    window = audit_scope(calendar, available_as_of=cutoff, years=years)
    warmup_start = _warmup_start(
        calendar, window["scope_start"], cutoff, _REQUIRED_WARMUP_SESSIONS)
    if warmup_start is None:
        blockers = ["insufficient_pre_window_calendar_sessions"]
        scope = window
    else:
        blockers = []
        scope = audit_scope(
            calendar, available_as_of=cutoff, years=years,
            warmup_start=warmup_start)
    if scope["requested_scope_start"] != scope["scope_start"]:
        blockers.append("rolling_window_predates_retained_scope")
    selected_rows = _select_symbol_rows(
        canonical_rows, symbol, scope["audit_start"], scope["scope_end"])
    lifecycle_row = lifecycle_by_symbol.get(symbol)

    if not lifecycle_row:
        blockers.append("lifecycle_record_missing")
        lifecycle = None
        security_id = None
    else:
        security_id = (lifecycle_row.get("security_id") or "").strip()
        if not _REQUIRED_LIFECYCLE_FIELDS <= headers:
            blockers.append("lifecycle_manifest_missing_required_evidence_fields")
        status = (lifecycle_row.get("valid_from_evidence_status") or "").strip()
        valid_from = (lifecycle_row.get("valid_from") or "").strip()
        valid_to = (lifecycle_row.get("valid_to") or "").strip() or None
        availability_fields = [
            "valid_from_evidence_available_at", "lifecycle_events_available_at",
            "lifecycle_rights_available_at", "suspensions_available_at",
        ]
        if valid_to:
            availability_fields.append("valid_to_evidence_available_at")
        lifecycle_available = all(
            _available_at_not_after(lifecycle_row.get(field), cutoff_dt)
            for field in availability_fields
        )
        if (not _REQUIRED_LIFECYCLE_FIELDS <= headers
                or not security_id.isdigit()
                or status != "verified_primary_first_trade"
                or not valid_from
                or urlparse((lifecycle_row.get("valid_from_evidence_uri") or "").strip()).scheme != "https"
                or lifecycle_row.get("lifecycle_completeness_status") != "verified_complete"
                or lifecycle_row.get("lifecycle_rights_status") != "approved"):
            blockers.append("lifecycle_primary_evidence_or_event_coverage_unverified")
            lifecycle = None
        elif not lifecycle_available:
            blockers.append("lifecycle_evidence_unavailable_at_cutoff")
            lifecycle = None
        else:
            try:
                _verify_repository_artifact(
                    lifecycle_row["valid_from_evidence_artifact"],
                    lifecycle_row["valid_from_evidence_sha256"])
                event_bytes = _verify_repository_artifact(
                    lifecycle_row["lifecycle_events_artifact"],
                    lifecycle_row["lifecycle_events_sha256"])
                suspension_bytes = _verify_repository_artifact(
                    lifecycle_row["suspensions_artifact"],
                    lifecycle_row["suspensions_sha256"])
                _verify_repository_artifact(
                    lifecycle_row["lifecycle_rights_artifact"],
                    lifecycle_row["lifecycle_rights_sha256"])
                event_manifest = json.loads(event_bytes.decode("utf-8"))
                suspensions = json.loads(suspension_bytes.decode("utf-8"))
                if (not isinstance(event_manifest, dict)
                        or event_manifest.get("schema_version") != 1
                        or event_manifest.get("symbol") != symbol
                        or event_manifest.get("security_id") != security_id
                        or event_manifest.get("listing_date") != valid_from
                        or event_manifest.get("listing_evidence_sha256") != lifecycle_row["valid_from_evidence_sha256"]
                        or event_manifest.get("delisting_date") != valid_to
                        or event_manifest.get("lifecycle_complete") is not True
                        or event_manifest.get("suspensions_sha256") != lifecycle_row["suspensions_sha256"]
                        or event_manifest.get("lifecycle_rights_sha256") != lifecycle_row["lifecycle_rights_sha256"]
                        or not isinstance(suspensions, list)):
                    raise ValueError("lifecycle_event_manifest_mismatch")
                if datetime.strptime(valid_from, "%Y-%m-%d").strftime("%Y-%m-%d") != valid_from:
                    raise ValueError("noncanonical_listing_date")
                if valid_to:
                    if datetime.strptime(valid_to, "%Y-%m-%d").strftime("%Y-%m-%d") != valid_to:
                        raise ValueError("noncanonical_delisting_date")
                    _verify_repository_artifact(
                        lifecycle_row["valid_to_evidence_artifact"],
                        lifecycle_row["valid_to_evidence_sha256"])
                    if event_manifest.get("delisting_evidence_sha256") != lifecycle_row["valid_to_evidence_sha256"]:
                        raise ValueError("delisting_evidence_digest_mismatch")
                elif (lifecycle_row.get("valid_to_evidence_artifact")
                      or lifecycle_row.get("valid_to_evidence_sha256")
                      or event_manifest.get("delisting_evidence_sha256") is not None):
                    raise ValueError("unexpected_delisting_evidence")
                lifecycle = {
                    "listing_date": valid_from,
                    "delisting_date": valid_to,
                    "suspensions": suspensions,
                }
            except (KeyError, TypeError, ValueError, OSError, UnicodeDecodeError,
                    json.JSONDecodeError, RecursionError):
                blockers.append("lifecycle_manifest_values_or_artifacts_invalid")
                lifecycle = None

    if not selected_rows:
        blockers.append("canonical_reviewed_ohlcv_unavailable")
    else:
        normalized = []
        for row in selected_rows:
            missing = _REQUIRED_ROW_FIELDS - set(row)
            if missing:
                blockers.append("canonical_row_evidence_contract_incomplete")
                break
            digest = str(row.get("source_payload_sha256") or "").lower()
            evidence_ids = ("evidence_id", "rights_evidence_id",
                            "price_basis_evidence_id", "corporate_action_evidence_id")
            evidence_hashes = ("source_payload_sha256", "rights_evidence_sha256",
                               "price_basis_evidence_sha256", "corporate_action_evidence_sha256")
            if not _available_at_not_after(row.get("available_at"), cutoff_dt):
                blockers.append("canonical_row_evidence_unavailable_at_cutoff")
                break
            if (str(row.get("security_id") or "") != str(security_id or "")
                    or row.get("source_id") not in APPROVED_SOURCES
                    or any(not isinstance(row.get(key), str) or not row[key].strip()
                           for key in evidence_ids)
                    or any(not isinstance(row.get(key), str)
                           or not _SHA256.fullmatch(row[key].lower())
                           for key in evidence_hashes)
                    or row.get("rights_status") != "approved"
                    or row.get("price_basis_reviewed") is not True
                    or row.get("price_basis_status") not in {
                        "verified_unadjusted_no_actions", "verified_adjusted"
                    }
                    or row.get("corporate_action_status") not in {"clear", "adjusted_verified"}
                    or row.get("observation_status") != "traded"
                    or row.get("adjustment_basis") not in {
                        "raw_unadjusted", "split_adjusted", "total_return_adjusted"
                    }):
                blockers.append("canonical_row_evidence_contract_invalid")
                break
            try:
                for artifact_key, hash_key in (
                    ("source_payload_artifact", "source_payload_sha256"),
                    ("rights_evidence_artifact", "rights_evidence_sha256"),
                    ("price_basis_evidence_artifact", "price_basis_evidence_sha256"),
                    ("corporate_action_evidence_artifact", "corporate_action_evidence_sha256"),
                ):
                    _verify_repository_artifact(row[artifact_key], row[hash_key])
            except (OSError, ValueError, TypeError):
                blockers.append("canonical_row_evidence_artifact_invalid")
                break
            normalized.append({
                "session_date": row["date"],
                "observation_status": row["observation_status"],
                "evidence_id": row["evidence_id"],
                "source_sha256": digest,
                "available_at": row["available_at"],
                "rights_status": row["rights_status"],
                "adjustment_basis": row["adjustment_basis"],
                "price_basis_status": row["price_basis_status"],
                "corporate_action_status": row["corporate_action_status"],
                "ohlcv": {key: row[key] for key in _OHLCV_FIELDS},
            })
        selected_rows = normalized
        if not selected_rows:
            blockers.append("canonical_reviewed_ohlcv_unavailable")

    verified_open = scope["groups"]["verified_open"]
    if not verified_open:
        blockers.append("no_exchange_verified_open_sessions")
    if scope["groups"]["unresolved"]:
        blockers.append("unresolved_calendar_dates")

    return {
        "calendar": calendar,
        "calendar_sha256": calendar_sha,
        "lifecycle_sha256": lifecycle_sha,
        "canonical_rows_sha256": canonical_sha,
        "security_id": security_id,
        "lifecycle": lifecycle,
        "records": selected_rows,
        "scope": scope,
        "blockers": sorted(set(blockers)),
        "coverage": {
            "canonical_reviewed_rows": len(selected_rows),
            "exchange_verified_open_sessions": len(verified_open),
            "exchange_verified_closed_sessions": len(scope["groups"]["verified_closed"]),
            "unresolved_calendar_dates": len(scope["groups"]["unresolved"]),
            "lifecycle_source_status": (
                lifecycle_row.get("valid_from_evidence_status")
                if lifecycle_row else "missing"
            ),
            "lifecycle_required_fields_present": _REQUIRED_LIFECYCLE_FIELDS <= headers,
        },
    }


def _diagnostic_projection(value):
    """Copy diagnostic data while removing every nested replay authorization flag."""
    if isinstance(value, dict):
        return {
            key: _diagnostic_projection(item)
            for key, item in value.items()
            if key != "exploratory_replay_allowed"
        }
    if isinstance(value, list):
        return [_diagnostic_projection(item) for item in value]
    if isinstance(value, tuple):
        return tuple(_diagnostic_projection(item) for item in value)
    return value


def evaluate_scoped_history(symbol: str, available_as_of: str, years: int = 3, *, _inputs: dict | None = None) -> dict:
    try:
        cutoff = datetime.fromisoformat(available_as_of.replace("Z", "+00:00"))
    except (AttributeError, TypeError, ValueError):
        raise InvalidScopedCutoff("available_as_of_must_be_timezone_aware") from None
    if cutoff.tzinfo is None or cutoff.utcoffset() is None:
        raise InvalidScopedCutoff("available_as_of_must_be_timezone_aware")
    if cutoff.astimezone(timezone.utc) > datetime.now(timezone.utc):
        raise InvalidScopedCutoff("available_as_of_cannot_be_in_future")
    if cutoff.astimezone(EXCHANGE_ZONE).date() < ARCHIVE_START:
        raise InvalidScopedCutoff("available_as_of_predates_retained_scope")

    try:
        inputs = _inputs if _inputs is not None else _load_inputs(symbol, available_as_of, years)
    except (OSError, ValueError, TypeError, KeyError, AttributeError,
            json.JSONDecodeError, RecursionError) as exc:
        raise ScopedEvidenceUnavailable("scoped_history_evidence_unavailable") from exc
    blockers = list(inputs["blockers"])
    review = None
    # Lifecycle classification remains useful diagnostic evidence when another
    # independent gate (such as OHLCV) is missing; it never clears that gate.
    # Without a verified lifecycle, active-session denominators remain unknown.
    if inputs["lifecycle"] is not None:
        try:
            review = review_scoped_history(
                inputs["records"], calendar=inputs["calendar"], symbol=symbol,
                lifecycle=inputs["lifecycle"], available_as_of=available_as_of,
                years=years,
                warmup_start=date.fromisoformat(inputs["scope"]["audit_start"]),
                required_warmup_sessions=_REQUIRED_WARMUP_SESSIONS,
                minimum_sessions=_MINIMUM_IN_WINDOW_SESSIONS,
            )
        except (OSError, ValueError, TypeError, KeyError, AttributeError,
                OverflowError, RecursionError) as exc:
            raise ScopedEvidenceUnavailable("scoped_history_adapter_unavailable") from exc
        blockers.extend(review["blockers"])

    coverage = dict(inputs["coverage"])
    if review is None:
        coverage_status = "lifecycle_unverified"
    elif not inputs["scope"]["groups"]["verified_open"]:
        coverage_status = "no_verified_open_sessions"
    elif inputs["scope"]["groups"].get("unresolved"):
        # Counts and ratios describe only verified sessions, not the full window.
        coverage_status = "verified_open_subset"
    else:
        coverage_status = "classified"
    coverage.update({
        "in_window_expected_active_sessions": review.get("in_window_expected_active_sessions") if review else None,
        "in_window_classified_active_sessions": review.get("in_window_classified_active_sessions") if review else None,
        "in_window_classified_coverage": review.get("in_window_classified_coverage") if review else None,
        "active_session_coverage_status": coverage_status,
    })
    review_candidate = bool(review and review["review_candidate"] and not blockers)

    return {
        "mode": "research_only",
        "status": "eligible_for_independent_review" if review_candidate else "blocked",
        "symbol": symbol,
        # Observed lifecycle-register ID is returned only for a universe identity cross-check.
        "security_id": inputs["security_id"],
        "available_as_of": cutoff.astimezone(timezone.utc).isoformat(),
        "years": years,
        "scope": inputs["scope"],
        "coverage": coverage,
        "evidence_sha256": {
            "calendar": inputs["calendar_sha256"],
            "lifecycle": inputs["lifecycle_sha256"],
            "canonical_rows": inputs["canonical_rows_sha256"],
        },
        "review": _diagnostic_projection(review),
        "blockers": sorted(set(blockers)),
        "review_candidate": review_candidate,
        # This endpoint is diagnostic only. Even a future adapter implementation
        # that offers exploratory replay must not expose authorization here.
        "exploratory_replay_allowed": False,
        "approved_backtest": False,
        "canonical_promotion_allowed": False,
        "training_allowed": False,
        "production_eligible": False,
        "buy_authorized": False,
        "decision": "NO_TRADE",
    }


router = APIRouter()


@router.post("/v1/research/scoped-history")
def scoped_history(request: ScopedHistoryRequest):
    try:
        return evaluate_scoped_history(
            request.symbol, request.available_as_of, request.years)
    except InvalidScopedCutoff as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ScopedEvidenceUnavailable as exc:
        raise HTTPException(status_code=503, detail="Scoped history evidence unavailable") from exc


class GenerationBoundHistoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    available_as_of: str
    years: Literal[3, 5] = 3


def _classify_history_freshness(latest_session: str, cutoff: datetime,
                                  max_age_days: int = 10) -> str:
    """Classify data freshness at the decision cutoff, never at the browser clock."""
    try:
        session = date.fromisoformat(latest_session)
        if session.isoformat() != latest_session or max_age_days < 0:
            return "INVALID"
    except (TypeError, ValueError):
        return "INVALID"
    age_days = (cutoff.astimezone(EXCHANGE_ZONE).date() - session).days
    if age_days < 0:
        return "FUTURE"
    return "FRESH" if age_days <= max_age_days else "STALE"


def _generation_bound_history_projection(symbol: str, cutoff: datetime,
                                         inputs: dict, readiness: dict) -> dict:
    """Project only fully reviewed raw observations into a content-addressed generation."""
    if readiness.get("review_candidate") is not True or readiness.get("blockers"):
        raise ScopedEvidenceUnavailable("generation_bound_history_not_reviewable")
    records = inputs.get("records")
    if not isinstance(records, list) or not records:
        raise ScopedEvidenceUnavailable("generation_bound_history_empty")
    bars = []
    for record in records:
        if (not isinstance(record, dict)
                or record.get("observation_status") != "traded"
                or record.get("rights_status") != "approved"
                or record.get("adjustment_basis") != "raw_unadjusted"
                or record.get("price_basis_status") != "verified_unadjusted_no_actions"
                or record.get("corporate_action_status") != "clear"
                or not isinstance(record.get("available_at"), str)
                or not record.get("available_at")
                or not isinstance(record.get("source_sha256"), str)
                or not _SHA256.fullmatch(record["source_sha256"])):
            raise ScopedEvidenceUnavailable("generation_bound_history_row_not_raw_or_verified")
        ohlcv = record.get("ohlcv")
        if not isinstance(ohlcv, dict) or set(ohlcv) != set(_OHLCV_FIELDS):
            raise ScopedEvidenceUnavailable("generation_bound_history_ohlcv_invalid")
        bars.append({
            "date": record.get("session_date"),
            **ohlcv,
            "evidence_id": record.get("evidence_id"),
            "source_payload_sha256": record["source_sha256"],
            "source_available_at": record["available_at"],
        })
    bars.sort(key=lambda row: row["date"])
    try:
        if any(not isinstance(row["date"], str) or date.fromisoformat(row["date"]).isoformat() != row["date"] for row in bars):
            raise ValueError("noncanonical_session_date")
    except (TypeError, ValueError):
        raise ScopedEvidenceUnavailable("generation_bound_history_session_invalid") from None
    if len({row["date"] for row in bars}) != len(bars):
        raise ScopedEvidenceUnavailable("generation_bound_history_duplicate_session")

    scope = readiness.get("scope") or {}
    evidence = {
        "calendar_sha256": inputs["calendar_sha256"],
        "lifecycle_sha256": inputs["lifecycle_sha256"],
        "canonical_rows_sha256": inputs["canonical_rows_sha256"],
    }
    cutoff_utc = cutoff.astimezone(timezone.utc).isoformat()
    identity = {
        "schema": "nepse-generation-bound-research-history/1",
        "symbol": symbol,
        "available_as_of": cutoff_utc,
        "scope": scope,
        "evidence_sha256": evidence,
        "bars": bars,
    }
    generation_id = "gh1-" + _sha256(json.dumps(
        identity, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8"))
    latest = bars[-1]
    try:
        availability = [datetime.fromisoformat(row["source_available_at"].replace("Z", "+00:00")) for row in bars]
        if any(value.tzinfo is None or value.utcoffset() is None for value in availability):
            raise ValueError("naive_source_availability")
        latest_available = max(availability).astimezone(timezone.utc).isoformat()
    except (AttributeError, TypeError, ValueError):
        raise ScopedEvidenceUnavailable("generation_bound_history_source_availability_invalid") from None
    calculated_at = datetime.now(timezone.utc).isoformat()
    freshness_status = _classify_history_freshness(latest["date"], cutoff)
    freshness_policy = {"version": "history-freshness-v1", "max_age_calendar_days": 10}
    calculation_id = "calc1-" + _sha256((generation_id + "|" + json.dumps(freshness_policy, sort_keys=True)).encode("utf-8"))
    return {
        "schema": "nepse-generation-bound-research-history/1",
        "mode": "research_only",
        "status": "available",
        "symbol": symbol,
        "generation_id": generation_id,
        "release_id": "canonical-reviewed-rows-sha256:" + inputs["canonical_rows_sha256"],
        "available_as_of": cutoff_utc,
        "scope": scope,
        "evidence_sha256": evidence,
        "calculation": {
            "calculation_id": calculation_id,
            "calculated_at": calculated_at,
            "input_generation_id": generation_id,
            "input_sha256": generation_id.removeprefix("gh1-"),
            "freshness_policy": freshness_policy,
        },
        "source_availability": {
            "status": "known",
            "latest_session": latest["date"],
            "latest_source_available_at": latest_available,
            "observation_count": len(bars),
        },
        "freshness": {
            "status": freshness_status,
            "as_of": cutoff_utc,
            "latest_session": latest["date"],
            "age_calendar_days": (cutoff.astimezone(EXCHANGE_ZONE).date() - date.fromisoformat(latest["date"])).days,
            "source_available_at": latest_available,
            "calculation_id": calculation_id,
            "calculation_input_sha256": generation_id.removeprefix("gh1-"),
        },
        "price_basis": "raw_unadjusted",
        "adjustment_basis": "raw_unadjusted",
        "bars": bars,
        "approved_backtest": False,
        "canonical_promotion_allowed": False,
        "training_allowed": False,
        "production_eligible": False,
        "buy_authorized": False,
        "decision": "NO_TRADE",
    }


@router.post("/v1/research/historical/{symbol}")
def generation_bound_history(symbol: str, request: GenerationBoundHistoryRequest):
    symbol = symbol.strip().upper()
    if not re.fullmatch(r"[A-Z0-9.-]{1,16}", symbol):
        raise HTTPException(status_code=422, detail="Invalid symbol")
    try:
        try:
            cutoff = datetime.fromisoformat(request.available_as_of.replace("Z", "+00:00"))
        except (AttributeError, TypeError, ValueError):
            raise InvalidScopedCutoff("available_as_of_must_be_timezone_aware") from None
        if cutoff.tzinfo is None or cutoff.utcoffset() is None:
            raise InvalidScopedCutoff("available_as_of_must_be_timezone_aware")
        if cutoff.astimezone(timezone.utc) > datetime.now(timezone.utc):
            raise InvalidScopedCutoff("available_as_of_cannot_be_in_future")
        if cutoff.astimezone(EXCHANGE_ZONE).date() < ARCHIVE_START:
            raise InvalidScopedCutoff("available_as_of_predates_retained_scope")
        inputs = _load_inputs(symbol, request.available_as_of, request.years)
        readiness = evaluate_scoped_history(
            symbol, request.available_as_of, request.years, _inputs=inputs)
        return _generation_bound_history_projection(symbol, cutoff, inputs, readiness)
    except InvalidScopedCutoff as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (ScopedEvidenceUnavailable, OSError, ValueError, TypeError, KeyError,
            AttributeError, json.JSONDecodeError, RecursionError) as exc:
        raise HTTPException(status_code=503, detail="Generation-bound history unavailable") from exc
