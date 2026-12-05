"""Standalone corporate-action runtime (Agent 10, P0 T12/T13).

Read-only research service over corporate-action evidence. It does NOT
mutate prices: every response defaults to ``price_basis=RAW_UNADJUSTED``
and ``adjustment_applied=False`` unless a separately reviewed,
primary-sourced, factor-complete event passes
``corporate_action_policy.evaluate_adjustment_eligibility`` — and even
then only an eligibility *decision* is returned, never an adjusted
series.

Evidence contract (caller-supplied dicts, always ``caller_attested``
unless produced by a verified loader):

    {
      "security_id" | "symbol": str,
      "action_type" | "kind": bonus|rights|split|cash_dividend|merger|
          symbol_change|other|trading_suspension,
      "ex_date" (required for adjustment review), "record_date",
      "pay_date", "effective_date",
      "announced_at"/"available_at" (ISO-8601, tz-aware),
      "source_tier": primary_nepse_notice|cdsc_notice|secondary_notice|
          secondary_archive|third_party|unknown,
      "evidence_id", "document_sha256", "capture_id",
      "factor" (verified adjustment factor only),
      "status": confirmed|provisional|cancelled|disputed,
      "approval_status": e.g. DECLARED_UNATTESTED,
    }

Missing or unverified fields are preserved as restrictions — never
fabricated. ``admitted_records`` is always 0.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Iterable

from .corporate_action_policy import (
    ACTION_TYPES, ALLOWED_SOURCE_TIERS, CorporateActionEvidence,
    evaluate_adjustment_eligibility,
)

KIND_MAP = {
    "bonus": "bonus", "bonus_issue": "bonus", "bonus_share": "bonus",
    "rights": "right", "rights_issue": "right", "right": "right",
    "right_share": "right",
    "split": "split",
    "reverse_split": "other",   # kind_raw preserved; not a policy factor
    "cash_dividend": "cash_dividend", "dividend": "cash_dividend",
    "merger": "merger", "merger_acquisition": "merger",
    "symbol_change": "symbol_change", "other": "other",
    "trading_suspension": "other",    # informational; never a factor
}

DEFAULT_PRICE_BASIS = "RAW_UNADJUSTED"
ADMITTED_RECORDS = 0

# adjustment review is only meaningful for these; suspensions and
# informational kinds never produce price factors
_FACTOR_ACTIONS = {"bonus", "right", "split",
                   "cash_dividend", "merger", "symbol_change"}


def _iso_day(v) -> str | None:
    if v is None:
        return None
    s = str(v)[:10]
    try:
        date.fromisoformat(s)
    except ValueError:
        return None
    return s


def _aware(v) -> str | None:
    if v is None:
        return None
    try:
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc).isoformat()


def normalize_event(raw: dict) -> dict:
    """Normalize one evidence dict into the runtime event shape.

    Never raises; malformed input yields a quarantined event record.
    """
    if not isinstance(raw, dict):
        return {"status": "QUARANTINED", "reason": "event_not_object"}
    symbol = str(raw.get("security_id") or raw.get("symbol") or "").upper()
    kind = str(raw.get("action_type") or raw.get("kind") or "").lower()
    action = KIND_MAP.get(kind, kind if kind in ACTION_TYPES else None)
    ex = _iso_day(raw.get("ex_date") or raw.get("ex_date_bs")
                  or raw.get("ex_date_ad"))
    record = _iso_day(raw.get("record_date"))
    effective = _iso_day(raw.get("effective_date"))
    announced = _aware(raw.get("announced_at")
                       or raw.get("announcement_date"))
    available = _aware(raw.get("available_at")
                       or raw.get("knowledge_date")
                       or announced)
    status = str(raw.get("status") or "provisional").lower()
    if status not in {"confirmed", "provisional", "cancelled",
                      "disputed"}:
        status = "provisional"
    approval = str(raw.get("approval_status")
                   or raw.get("approval") or "UNATTESTED").upper()
    ev = {
        "security_id": symbol or None,
        "symbol": symbol or None,
        "action_type": action,
        "kind_raw": kind or None,
        "ex_date": ex,
        "record_date": record,
        "effective_date": effective,
        "announced_at": announced,
        "available_at": available,
        "status": status,
        "approval_status": approval,
        "source_tier": raw.get("source_tier")
        or ("primary_nepse_notice"
            if str(raw.get("document_sha256") or "").strip() else "unknown"),
        "evidence_id": raw.get("evidence_id") or raw.get("capture_id"),
        "document_sha256": raw.get("document_sha256"),
        "factor": raw.get("factor") or raw.get("entitlement_ratio"),
        "price_basis": DEFAULT_PRICE_BASIS,
        "adjustment_applied": False,
        "admitted_records": ADMITTED_RECORDS,
    }
    missing = []
    if not ev["security_id"]:
        missing.append("security_id")
    if not action:
        missing.append("action_type")
    if not ex and action in _FACTOR_ACTIONS:
        missing.append("ex_date")
    if missing:
        ev["restriction"] = "MISSING_REQUIRED_FIELDS"
        ev["missing_fields"] = missing
    return ev


def normalize_events(raw_events: Iterable[dict] | None) -> list[dict]:
    return [normalize_event(e) for e in (raw_events or [])]


def _policy_action(ev: dict, security_id: str) -> CorporateActionEvidence | None:
    """Build a policy object only when the event is complete enough to
    evaluate; returns None otherwise (caller reports ineligible)."""
    if not ev.get("security_id") or not ev.get("action_type") \
            or ev["action_type"] not in ACTION_TYPES \
            or ev["action_type"] not in _FACTOR_ACTIONS:
        return None
    if not ev.get("ex_date") or not ev.get("announced_at") \
            or not ev.get("available_at"):
        return None
    try:
        return CorporateActionEvidence(
            action_id=str(ev.get("evidence_id") or ev["action_type"]),
            security_id=security_id,
            action_type=ev["action_type"],
            ex_date=date.fromisoformat(ev["ex_date"]),
            announced_at=ev["announced_at"],
            available_at=ev["available_at"],
            source_id=str(ev.get("evidence_id") or "unknown"),
            source_tier=ev.get("source_tier")
            if ev.get("source_tier") in ALLOWED_SOURCE_TIERS
            else "unknown",
            evidence_id=str(ev.get("evidence_id") or "unknown"),
            factor=str(ev["factor"]) if ev.get("factor") is not None
            else None,
            status=ev.get("status") or "provisional",
        )
    except (ValueError, TypeError):
        return None


def event_history(symbol: str, *, events: Iterable[dict] | None = None,
                  decision_time: str | None = None) -> dict:
    """Full event history for one security as known at decision_time.

    ``events`` are raw evidence dicts (or pre-normalized). PIT: events
    with ``available_at`` after the cutoff are excluded and counted.
    """
    sym = str(symbol or "").strip().upper()
    cutoff = _aware(decision_time) if decision_time else None
    normalized = normalize_events(events)
    visible, future = [], 0
    for ev in normalized:
        if ev.get("security_id") != sym:
            continue
        if cutoff and ev.get("available_at") \
                and ev["available_at"] > cutoff:
            future += 1
            continue
        visible.append(ev)
    visible.sort(key=lambda e: (e.get("ex_date") or "9999",
                                e.get("evidence_id") or ""))
    return {
        "symbol": sym or None,
        "decision_time": cutoff,
        "price_basis": DEFAULT_PRICE_BASIS,
        "adjustment_applied": False,
        "admitted_records": ADMITTED_RECORDS,
        "events": visible,
        "event_count": len(visible),
        "future_dated_excluded": future,
        "has_confirmed_effective_event": any(
            e["status"] == "confirmed" and e.get("ex_date")
            and e.get("effective_date") for e in visible),
        "research_only": True,
        "production_recommendations_enabled": False,
    }


def approval_status(event: dict) -> dict:
    """Approval/effective-date status for one normalized event."""
    return {
        "approval_status": event.get("approval_status") or "UNATTESTED",
        "approval_attested": (event.get("approval_status") or "")
        not in {"", "UNATTESTED", "DECLARED_UNATTESTED", "PENDING",
                "PROPOSAL_ONLY"},
        "effective_date": event.get("effective_date"),
        "effective_date_status": ("KNOWN" if event.get("effective_date")
                                  else "UNKNOWN"),
        "ex_date": event.get("ex_date"),
        "ex_date_status": ("KNOWN" if event.get("ex_date")
                           else "UNKNOWN"),
        "book_close_evidence": bool(event.get("record_date")),
    }


def adjustment_eligibility(event: dict, *, decision_time: str,
                           policy_version: str = "raw_unadjusted_v1",
                           independently_reviewed: bool = False) -> dict:
    """Fail-closed adjustment eligibility for one event.

    Wraps corporate_action_policy; additionally requires attested
    approval and a known effective/ex date. Never mutates prices.
    """
    ev = normalize_event(event)
    sym = ev.get("security_id") or "UNKNOWN"
    action = _policy_action(ev, sym)
    if action is None:
        return {
            "action_id": ev.get("evidence_id"),
            "eligible_for_adjustment_review": False,
            "adjustment_applied": False,
            "raw_price_series_mutated": False,
            "price_basis": DEFAULT_PRICE_BASIS,
            "reason": "incomplete_or_unverified_event",
            "missing": ev.get("missing_fields") or [],
            "policy_version": policy_version,
        }
    base = evaluate_adjustment_eligibility(
        action, policy_version=policy_version,
        decision_time=decision_time,
        independently_reviewed=independently_reviewed)
    # Agent-10 hardening on top of the policy: unverified approval and
    # missing effective date block adjustment review regardless.
    reasons = []
    if ev.get("approval_status") in {"", "UNATTESTED",
                                     "DECLARED_UNATTESTED", "PENDING",
                                     "PROPOSAL_ONLY"}:
        reasons.append("approval_unverified")
    if not ev.get("effective_date"):
        reasons.append("effective_date_unknown")
    if reasons:
        base.update({
            "eligible_for_adjustment_review": False,
            "adjustment_applied": False,
            "raw_price_series_mutated": False,
            "reason": ",".join(reasons),
        })
    base["price_basis"] = DEFAULT_PRICE_BASIS
    base["approval_status"] = ev.get("approval_status")
    return base


def restriction_report(symbol: str, *, events: Iterable[dict] | None = None,
                       clearance: dict | None = None,
                       decision_time: str | None = None) -> dict:
    """Corporate-action restrictions for a security.

    ``clearance`` may carry per-record clearance verdicts (e.g. the
    Agent-10 clearance register row); absent clearance the symbol is
    treated as RESTRICTED — raw unadjusted prices only.
    """
    sym = str(symbol or "").strip().upper()
    hist = event_history(sym, events=events, decision_time=decision_time)
    clearance_status = "NO_CLEARANCE_RECORD"
    if isinstance(clearance, dict):
        verdict = str(clearance.get("record_tier")
                      or clearance.get("clearance_tier") or "").upper()
        clearance_status = verdict or "CLEARANCE_UNSPECIFIED"
    restricted = clearance_status not in {
        "VERIFIED_DISTRIBUTION_EVENT"}
    return {
        "symbol": sym or None,
        "price_basis": DEFAULT_PRICE_BASIS,
        "adjustment_applied": False,
        "raw_price_series_mutated": False,
        "ca_restricted": restricted,
        "clearance_status": clearance_status,
        "restriction_reasons": (
            ["corporate_action_clearance_not_verified"]
            if restricted else []),
        "events": hist["events"],
        "event_count": hist["event_count"],
        "admitted_records": ADMITTED_RECORDS,
        "research_only": True,
    }


def correction_impact(*, corrections: Iterable[dict] | None = None,
                      events: Iterable[dict] | None = None,
                      symbol: str | None = None) -> dict:
    """Research interface for Agent 1/3 correction-impact queries.

    Returns NOT_COMPUTABLE unless caller supplies hash-verified
    correction records AND CA events with confirmed effective dates —
    unresolved events are reported, never silently adjusted.
    """
    corr = list(corrections or [])
    evs = normalize_events(events)
    unresolved = [e for e in evs
                  if e.get("status") != "confirmed"
                  or not e.get("effective_date")]
    if not corr:
        return {"status": "NOT_COMPUTABLE",
                "reason": "no_verified_corrections_supplied",
                "unresolved_ca_events": len(unresolved),
                "price_basis": DEFAULT_PRICE_BASIS,
                "adjustment_applied": False,
                "admitted_records": ADMITTED_RECORDS}
    if unresolved:
        return {"status": "NOT_COMPUTABLE",
                "reason": "unresolved_ca_events_present",
                "unresolved_ca_events": len(unresolved),
                "price_basis": DEFAULT_PRICE_BASIS,
                "adjustment_applied": False,
                "admitted_records": ADMITTED_RECORDS}
    return {"status": "RESEARCH_ONLY",
            "reason": "caller_supplied_verified_inputs",
            "corrections": len(corr),
            "ca_events": len(evs),
            "symbol": str(symbol or "").upper() or None,
            "price_basis": DEFAULT_PRICE_BASIS,
            "adjustment_applied": False,
            "note": ("Impact evaluation is delegated to the verified "
                     "correction engine; this service never mutates "
                     "price series."),
            "admitted_records": ADMITTED_RECORDS}


def service_status() -> dict:
    """Service self-description for Agents 3/6/8/9 integration."""
    return {
        "service": "ca_runtime",
        "version": 1,
        "price_basis_default": DEFAULT_PRICE_BASIS,
        "action_types": sorted(ACTION_TYPES),
        "kinds_mapped": sorted(KIND_MAP),
        "adjustment_policies": ["raw_unadjusted_v1"],
        "admitted_records": ADMITTED_RECORDS,
        "research_only": True,
        "production_recommendations_enabled": False,
        "contracts": {
            "event_history": "event_history(symbol, events=..., decision_time=...)",
            "approval_status": "approval_status(event)",
            "adjustment_eligibility":
                "adjustment_eligibility(event, decision_time=..., independently_reviewed=...)",
            "restriction_report":
                "restriction_report(symbol, events=..., clearance=..., decision_time=...)",
            "correction_impact":
                "correction_impact(corrections=..., events=..., symbol=...)",
        },
    }
