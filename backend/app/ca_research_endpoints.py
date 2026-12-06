"""QA-A9-03: authenticated, research-only corporate-action runtime adapters.

A caller can submit observations, never verification or promotion authority.
The correction-impact route reads only a server-configured SHA-pinned ledger;
a digest proves byte integrity, NOT source authenticity/independent clearance.
No endpoint mutates OHLCV or produces trade recommendations.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from . import ca_runtime
from .private_accounts import principal
from .research_trust import SCOPE_CONSUMER_STATUS, verify_operator_token

_SYMBOL = re.compile(r"^[A-Za-z0-9_.-]{1,32}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_MAX_LEDGER_BYTES = 32 * 1024 * 1024


class CorporateActionHistoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str = Field(min_length=1, max_length=32)
    decision_time: str
    events: list[dict] = Field(default_factory=list, max_length=1000)


class CorporateActionEligibilityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event: dict
    decision_time: str


def _authenticate(request: Request, authorization: str) -> None:
    # Dual auth: operator scope AND trusted reverse-proxy identity. Neither a
    # caller's claimed reviewer role nor a provided evidence_id suffices.
    verdict = verify_operator_token(
        authorization, required_scope=SCOPE_CONSUMER_STATUS)
    if not verdict.get("ok"):
        raise HTTPException(401, "Invalid operator authorization")
    principal(request)


def _cutoff(value: str) -> str:
    normalized, error = ca_runtime.require_decision_time(value)
    if error:
        raise HTTPException(422, error)
    if datetime.fromisoformat(normalized) > datetime.now(timezone.utc):
        raise HTTPException(422, "decision_time_in_future")
    return normalized


def _symbol(value: str | None) -> str | None:
    if value is None:
        return None
    if not _SYMBOL.fullmatch(value):
        raise HTTPException(422, "invalid_symbol_or_security_id")
    return value.upper()


def _restricted(reason: str, **metadata) -> dict:
    return {
        "status": "NOT_COMPUTABLE",
        "reason": reason,
        "research_only": True,
        "ca_restricted": True,
        "price_basis": "RAW_UNADJUSTED",
        "adjustment_applied": False,
        "raw_price_series_mutated": False,
        "eligible_for_adjustment_review": False,
        "production_promotion_allowed": False,
        "production_recommendations_enabled": False,
        "source_authentication_performed": False,
        "admitted_records": 0,
        **metadata,
    }


def corporate_actions_history(
        payload: CorporateActionHistoryRequest, request: Request,
        authorization: str = Header(default="")):
    _authenticate(request, authorization)
    sym = _symbol(payload.symbol)
    cutoff = _cutoff(payload.decision_time)

    # In the standalone engine, quarantined events may be displayed before
    # its availability filter. Enforce the PIT boundary at the API entrance
    # for ALL records, including malformed/quarantined caller observations.
    # An announcement date is NOT proof of knowledge/availability.
    included, future, unknown = [], 0, 0
    for event in payload.events:
        stamp = event.get("available_at")
        available, error = ca_runtime.require_decision_time(stamp)
        if error:
            unknown += 1
        elif available > cutoff:
            future += 1
        else:
            included.append(event)
    history = ca_runtime.event_history(
        sym, events=included, decision_time=cutoff, verified_store=None)
    history["future_dated_excluded"] += future
    history["unknown_availability_excluded"] += unknown
    # Explicitly override the potentially misleading caller-claimed
    # 'confirmed' marker. These events are not independently attested.
    history["has_confirmed_effective_event"] = False
    # Filtering a caller-asserted availability timestamp is not evidence
    # that the event was genuinely known at decision time.
    history["pit_qualified"] = False
    return {**history, "status": "RESEARCH_ONLY_UNVERIFIED",
            "caller_availability_filter_applied": True,
            "ca_restricted": True, "source_authentication_performed": False,
            "production_promotion_allowed": False,
            "eligible_for_adjustment_review": False,
            "admitted_records": 0}


def corporate_actions_eligibility(
        payload: CorporateActionEligibilityRequest, request: Request,
        authorization: str = Header(default="")):
    _authenticate(request, authorization)
    cutoff = _cutoff(payload.decision_time)
    # No caller may set verified_store or independently_reviewed. These
    # values require a future server-controlled independent admission gate.
    result = ca_runtime.adjustment_eligibility(
        payload.event, decision_time=cutoff, verified_store=None,
        independently_reviewed=False)
    return {**result, "eligible_for_adjustment_review": False,
            "adjustment_applied": False, "raw_price_series_mutated": False,
            "price_basis": "RAW_UNADJUSTED",
            "source_authentication_performed": False,
            "production_promotion_allowed": False,
            "production_recommendations_enabled": False,
            "admitted_records": 0, "research_only": True}


def _server_ledger() -> tuple[Path | None, str]:
    supplied = os.getenv("NEPSE_CA_CORRECTION_LEDGER", "")
    pin = os.getenv("NEPSE_CA_CORRECTION_LEDGER_SHA256", "").lower()
    if not supplied or not _HEX64.fullmatch(pin):
        return None, "authenticated_correction_ledger_not_configured"
    path = Path(supplied)
    if not path.is_absolute():
        return None, "correction_ledger_path_not_absolute"
    try:
        path = path.resolve(strict=True)
        if not path.is_file():
            return None, "correction_ledger_unavailable"
        # Bounded streaming checksum, no user-controlled path and no writes.
        digest = hashlib.sha256()
        size = 0
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                size += len(chunk)
                if size > _MAX_LEDGER_BYTES:
                    return None, "correction_ledger_too_large"
                digest.update(chunk)
        if not hmac.compare_digest(digest.hexdigest(), pin):
            return None, "correction_ledger_digest_mismatch"
    except OSError:
        return None, "correction_ledger_unavailable"
    return path, "sha256_pinned_research_bytes"


def corporate_action_correction_impact(
        request: Request, decision_time: str,
        symbol: str | None = None, security_id: str | None = None,
        session_date: str | None = None, generation: str | None = None,
        authorization: str = Header(default="")):
    _authenticate(request, authorization)
    cutoff = _cutoff(decision_time)
    sym, sid = _symbol(symbol), _symbol(security_id)
    if not (sym or sid):
        raise HTTPException(422, "symbol_or_security_id_required")
    if session_date is not None:
        from datetime import date
        try:
            if len(session_date) != 10 or date.fromisoformat(session_date).isoformat() != session_date:
                raise ValueError("noncanonical date")
        except ValueError as exc:
            raise HTTPException(422, "invalid_session_date") from exc
    if generation is not None and not _SYMBOL.fullmatch(generation):
        raise HTTPException(422, "invalid_generation")

    ledger, state = _server_ledger()
    if ledger is None:
        return _restricted(state, decision_time=cutoff, symbol=sym,
                           security_id=sid)

    # Reuse the actual correction engine for inventory and binding counts.
    # This does not establish independently authenticated CA inventory,
    # and SHA-pinned bytes alone cannot permit computation/promotion.
    try:
        result = ca_runtime.correction_impact(
            ledger_path=str(ledger), events=[], decision_time=cutoff,
            symbol=sym, security_id=sid, session_date=session_date,
            generation=generation, verified_store=None)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return _restricted("correction_ledger_unavailable",
                           decision_time=cutoff, symbol=sym, security_id=sid)

    # Whitelist counts only. Never return delta/adjusted rows without a
    # verified corporate-action inventory and independent release gate.
    return _restricted("corporate_action_clearance_not_independently_verified",
                       decision_time=cutoff, symbol=sym, security_id=sid,
                       ledger_integrity="SHA256_MATCH",
                       corrections_accepted=result.get("corrections_accepted", 0),
                       corrections_rejected=result.get("corrections_rejected", 0),
                       binding_skipped=result.get("binding_skipped", 0))

def register_ca_research_routes(app) -> None:
    """Add ordinary APIRoute instances; preserve existing route-list API.

    Avoid app.include_router here: this FastAPI/Starlette combination also
    inserts an _IncludedRouter sentinel that lacks a .path attribute and
    breaks existing route audits and compatibility tools.
    """
    app.post("/v1/research/corporate-actions/history")(corporate_actions_history)
    app.post("/v1/research/corporate-actions/eligibility")(corporate_actions_eligibility)
    app.get("/v1/research/correction-impact")(corporate_action_correction_impact)
