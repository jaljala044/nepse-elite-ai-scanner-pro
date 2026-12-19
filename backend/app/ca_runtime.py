"""Standalone corporate-action runtime (Agent 10, P0 T12–T19).

Read-only research service over corporate-action evidence. It does NOT
mutate prices: every response defaults to ``price_basis=RAW_UNADJUSTED``
and ``adjustment_applied=False`` unless a separately reviewed,
primary-sourced, factor-complete event passes
``corporate_action_policy.evaluate_adjustment_eligibility`` — and even
then only an eligibility *decision* is returned, never an adjusted
series.

Evidence trust contract (T16):

- Every event is ``evidence_class="caller_attested"`` unless its
  ``evidence_id``/``document_sha256`` appears in the caller-supplied
  ``verified_store`` set (authenticated producer manifest / verified
  evidence store). Hash presence alone never confers authenticity.
- Caller-supplied ``approval_status`` is a CLAIM, preserved as
  ``approval_claim``; ``approval_attested`` is only true for
  verified-store events with a non-placeholder status.
- ``clearance`` in ``restriction_report`` is honoured only when it
  carries ``evidence_class="verified_store"``; anything else is treated
  as forged/unattested and the symbol stays RESTRICTED.

PIT contract (T17):

- ``decision_time`` is REQUIRED and must be a valid timezone-aware
  ISO-8601 timestamp; naive or malformed values are rejected.
- Events with unknown ``available_at`` are withheld from PIT-qualified
  views and counted separately.
- Announcement, ex-date, entitlement and effective dates are distinct
  fields; announcement->availability ordering violations are flagged.
- ``ex_date_bs`` is NEVER silently treated as a Gregorian date; it is
  preserved separately and requires verified conversion before use.

Identity contract (T18):

- ``symbol`` and ``security_id`` are kept separate. When both are
  supplied and disagree, the event is QUARANTINED. An optional
  ``security_master`` mapping (symbol -> security_id) resolves
  identity; conflicting resolutions quarantine the event.

Correction impact (T19): delegates to ``app.correction_impact`` —
ledger records must pass the engine's provenance/restriction checks;
caller-asserted corrections without trusted source hashes are
rejected. ``admitted_records`` is always 0.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Iterable

from . import correction_impact as _ci
from .corporate_action_policy import (
    ACTION_TYPES, ALLOWED_SOURCE_TIERS, CorporateActionEvidence,
    evaluate_adjustment_eligibility,
)

KIND_MAP = {
    "bonus": "bonus", "bonus_issue": "bonus", "bonus_share": "bonus",
    "rights": "right", "rights_issue": "right", "right": "right",
    "rights_issue": "right", "right_share": "right",
    "split": "split",
    "reverse_split": "other",   # kind_raw preserved; not a policy factor
    "cash_dividend": "cash_dividend", "dividend": "cash_dividend",
    "merger": "merger", "merger_acquisition": "merger",
    "symbol_change": "symbol_change", "other": "other",
    "trading_suspension": "other",    # informational; never a factor
}

DEFAULT_PRICE_BASIS = "RAW_UNADJUSTED"
ADMITTED_RECORDS = 0
EVIDENCE_CALLER_ATTESTED = "caller_attested"
EVIDENCE_VERIFIED_STORE = "verified_store"

_UNATTESTED_APPROVAL = {"", "UNATTESTED", "DECLARED_UNATTESTED",
                        "PENDING", "PROPOSAL_ONLY", "NONE", "UNKNOWN"}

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


def _aware(v):
    """Return aware-UTC iso string, None for missing/malformed/naive."""
    if v is None:
        return None
    try:
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc).isoformat()


def require_decision_time(decision_time) -> tuple[str | None, str | None]:
    """Validate a PIT decision timestamp. Returns (iso, None) or
    (None, reason). Naive/missing/malformed values fail closed."""
    if decision_time is None:
        return None, "decision_time_required"
    iso = _aware(decision_time)
    if iso is None:
        return None, "decision_time_invalid_or_naive"
    return iso, None


def _resolve_identity(raw: dict, security_master) -> tuple[str | None,
                                                        str | None,
                                                        str | None]:
    """Resolve (symbol, security_id). Returns (symbol, security_id,
    conflict_reason). Never merges conflicting identities."""
    symbol = str(raw.get("symbol") or "").strip().upper() or None
    sid = str(raw.get("security_id") or "").strip() or None
    if security_master:
        try:
            mapped = security_master.get(symbol) if symbol else None
        except AttributeError:
            mapped = None
        if mapped:
            mapped = str(mapped)
            if sid and sid != mapped:
                return symbol, sid, "identity_conflict_security_master"
            sid = mapped
    if symbol and sid and symbol != sid.upper():
        # both supplied and disagree -> conflict
        return symbol, sid, "identity_conflict_symbol_vs_security_id"
    return symbol, sid, None


def normalize_event(raw: dict, *, verified_store: Iterable | None = None,
                    security_master: dict | None = None) -> dict:
    """Normalize one evidence dict into the runtime event shape.

    Never raises; malformed input yields a quarantined event record.
    ``verified_store`` is a collection of evidence_ids / document
    sha256 values obtained from an authenticated producer manifest —
    only matching events escape ``caller_attested``.
    """
    verified = {str(v) for v in (verified_store or [])}
    if not isinstance(raw, dict):
        return {"status": "QUARANTINED", "reason": "event_not_object",
                "evidence_class": EVIDENCE_CALLER_ATTESTED,
                "adjustment_applied": False,
                "price_basis": DEFAULT_PRICE_BASIS,
                "admitted_records": ADMITTED_RECORDS}
    symbol, sid, id_conflict = _resolve_identity(raw, security_master)
    kind = str(raw.get("action_type") or raw.get("kind") or "").lower()
    action = KIND_MAP.get(kind, kind if kind in ACTION_TYPES else None)
    # T17: Gregorian ex-date only from explicit AD/Gregorian fields.
    # ex_date_bs is preserved but NEVER converted here — conversion
    # requires a verified BS->AD path; absent one the event stays
    # restricted (no fabricated effective dates).
    ex = _iso_day(raw.get("ex_date") or raw.get("ex_date_ad"))
    ex_bs = _iso_day(raw.get("ex_date_bs"))
    entitlement = _iso_day(raw.get("entitlement_date")
                           or raw.get("entitlement_date_ad"))
    record = _iso_day(raw.get("record_date"))
    effective = _iso_day(raw.get("effective_date"))
    announced = _aware(raw.get("announced_at")
                       or raw.get("announcement_date"))
    available = _aware(raw.get("available_at")
                       or raw.get("knowledge_date"))
    if available is None and announced is not None:
        available = announced
    status = str(raw.get("status") or "provisional").lower()
    if status not in {"confirmed", "provisional", "cancelled",
                      "disputed"}:
        status = "provisional"
    approval_claim = str(raw.get("approval_status")
                         or raw.get("approval") or "UNATTESTED").upper()
    ev = {
        "security_id": sid,
        "symbol": symbol,
        "action_type": action,
        "kind_raw": kind or None,
        "ex_date": ex,
        "ex_date_bs": ex_bs,
        "ex_date_status": ("KNOWN_GREGORIAN" if ex else
                           ("BS_UNCONVERTED" if ex_bs else "UNKNOWN")),
        "entitlement_date": entitlement,
        "record_date": record,
        "effective_date": effective,
        "announced_at": announced,
        "available_at": available,
        "status": status,
        "approval_claim": approval_claim,
        "approval_status": approval_claim,   # kept for contract compat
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
    # T16 evidence class: only verified-store membership upgrades it.
    ids = {str(ev.get("evidence_id") or ""),
           str(ev.get("document_sha256") or "")}
    ev["evidence_class"] = (EVIDENCE_VERIFIED_STORE
                            if ids & verified else EVIDENCE_CALLER_ATTESTED)
    # T16: approval is a claim unless the event itself is verified-store.
    ev["approval_attested"] = bool(
        ev["evidence_class"] == EVIDENCE_VERIFIED_STORE
        and approval_claim not in _UNATTESTED_APPROVAL)
    # T17: announcement->availability ordering violation flag.
    if announced and available and available < announced:
        ev["ordering_violation"] = "available_before_announced"
    missing = []
    if id_conflict:
        ev["status"] = "QUARANTINED"
        ev["reason"] = id_conflict
        ev["restriction"] = "IDENTITY_CONFLICT"
        return ev
    if not (symbol or sid):
        missing.append("security_id")
    if not action:
        missing.append("action_type")
    if not ex and action in _FACTOR_ACTIONS:
        missing.append("ex_date")
    if missing:
        ev["restriction"] = "MISSING_REQUIRED_FIELDS"
        ev["missing_fields"] = missing
    return ev


def normalize_events(raw_events: Iterable[dict] | None, *,
                     verified_store: Iterable | None = None,
                     security_master: dict | None = None) -> list[dict]:
    return [normalize_event(e, verified_store=verified_store,
                            security_master=security_master)
            for e in (raw_events or [])]


def _policy_action(ev: dict) -> CorporateActionEvidence | None:
    """Build a policy object only when the event is complete enough to
    evaluate; returns None otherwise (caller reports ineligible)."""
    if ev.get("status") == "QUARANTINED":
        return None
    if not (ev.get("security_id") or ev.get("symbol")) \
            or not ev.get("action_type") \
            or ev["action_type"] not in ACTION_TYPES \
            or ev["action_type"] not in _FACTOR_ACTIONS:
        return None
    if not ev.get("ex_date") or not ev.get("announced_at") \
            or not ev.get("available_at"):
        return None
    try:
        return CorporateActionEvidence(
            action_id=str(ev.get("evidence_id") or ev["action_type"]),
            security_id=str(ev.get("security_id")
                            or ev.get("symbol")),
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
                  decision_time: str | None = None,
                  verified_store: Iterable | None = None,
                  security_master: dict | None = None) -> dict:
    """Full event history for one security as known at decision_time.

    ``decision_time`` is REQUIRED (T17): valid tz-aware ISO-8601.
    Events with unknown ``available_at`` are withheld from the
    PIT-qualified view; events available after the cutoff are excluded.
    """
    cutoff, err = require_decision_time(decision_time)
    if err:
        return {"status": "INVALID", "reason": err,
                "symbol": str(symbol or "").strip().upper() or None,
                "price_basis": DEFAULT_PRICE_BASIS,
                "adjustment_applied": False,
                "admitted_records": ADMITTED_RECORDS,
                "events": [], "event_count": 0}
    sym = str(symbol or "").strip().upper()
    normalized = normalize_events(events, verified_store=verified_store,
                                  security_master=security_master)
    visible, future, unknown_avail = [], 0, 0
    for ev in normalized:
        ident = ev.get("security_id") or ev.get("symbol")
        if str(ident or "").upper() != sym:
            continue
        if ev.get("status") == "QUARANTINED":
            visible.append(ev)
            continue
        if not ev.get("available_at"):
            unknown_avail += 1
            continue
        if ev["available_at"] > cutoff:
            future += 1
            continue
        visible.append(ev)
    visible.sort(key=lambda e: (e.get("ex_date") or "9999",
                                e.get("evidence_id") or ""))
    return {
        "symbol": sym or None,
        "decision_time": cutoff,
        "pit_qualified": True,
        "price_basis": DEFAULT_PRICE_BASIS,
        "adjustment_applied": False,
        "admitted_records": ADMITTED_RECORDS,
        "events": visible,
        "event_count": len(visible),
        "future_dated_excluded": future,
        "unknown_availability_excluded": unknown_avail,
        "has_confirmed_effective_event": any(
            e.get("status") == "confirmed" and e.get("ex_date")
            and e.get("effective_date") for e in visible),
        "research_only": True,
        "production_recommendations_enabled": False,
    }


def approval_status(event: dict, *, verified_store: Iterable | None = None,
                    security_master: dict | None = None) -> dict:
    """Approval/effective-date status for one normalized event."""
    ev = normalize_event(event, verified_store=verified_store,
                         security_master=security_master)
    return {
        "approval_claim": ev.get("approval_claim"),
        "approval_status": ev.get("approval_status"),
        "approval_attested": bool(ev.get("approval_attested")),
        "evidence_class": ev.get("evidence_class"),
        "effective_date": ev.get("effective_date"),
        "effective_date_status": ("KNOWN" if ev.get("effective_date")
                                  else "UNKNOWN"),
        "ex_date": ev.get("ex_date"),
        "ex_date_status": ev.get("ex_date_status"),
        "entitlement_date": ev.get("entitlement_date"),
        "record_date": ev.get("record_date"),
        "book_close_evidence": bool(ev.get("record_date")),
        "announced_at": ev.get("announced_at"),
        "available_at": ev.get("available_at"),
        "ordering_violation": ev.get("ordering_violation"),
    }


def adjustment_eligibility(event: dict, *, decision_time: str,
                           policy_version: str = "raw_unadjusted_v1",
                           independently_reviewed: bool = False,
                           verified_store: Iterable | None = None,
                           security_master: dict | None = None) -> dict:
    """Fail-closed adjustment eligibility for one event.

    Wraps corporate_action_policy; additionally requires a valid
    tz-aware decision_time, verified-store evidence, attested
    approval and known ex/effective dates. Never mutates prices.
    """
    cutoff, err = require_decision_time(decision_time)
    if err:
        return {"eligible_for_adjustment_review": False,
                "adjustment_applied": False,
                "raw_price_series_mutated": False,
                "price_basis": DEFAULT_PRICE_BASIS,
                "reason": err,
                "policy_version": policy_version,
                "admitted_records": ADMITTED_RECORDS}
    ev = normalize_event(event, verified_store=verified_store,
                         security_master=security_master)
    sym = ev.get("security_id") or ev.get("symbol") or "UNKNOWN"
    action = _policy_action(ev)
    if action is None:
        return {
            "action_id": ev.get("evidence_id"),
            "eligible_for_adjustment_review": False,
            "adjustment_applied": False,
            "raw_price_series_mutated": False,
            "price_basis": DEFAULT_PRICE_BASIS,
            "reason": ("quarantined_identity_conflict"
                       if ev.get("status") == "QUARANTINED"
                       else "incomplete_or_unverified_event"),
            "missing": ev.get("missing_fields") or [],
            "evidence_class": ev.get("evidence_class"),
            "policy_version": policy_version,
            "admitted_records": ADMITTED_RECORDS,
        }
    base = evaluate_adjustment_eligibility(
        action, policy_version=policy_version,
        decision_time=cutoff,
        independently_reviewed=independently_reviewed)
    # Agent-10 hardening on top of the policy: caller-attested
    # evidence, unattested approval, BS-only dates and missing
    # effective date all block adjustment review.
    reasons = []
    if ev.get("evidence_class") != EVIDENCE_VERIFIED_STORE:
        reasons.append("evidence_caller_attested")
    if not ev.get("approval_attested"):
        reasons.append("approval_unverified")
    if ev.get("ex_date_bs") and not ev.get("ex_date"):
        reasons.append("bs_date_unconverted")
    if not ev.get("effective_date"):
        reasons.append("effective_date_unknown")
    if ev.get("ordering_violation"):
        reasons.append(ev["ordering_violation"])
    if reasons:
        base.update({
            "eligible_for_adjustment_review": False,
            "adjustment_applied": False,
            "raw_price_series_mutated": False,
            "reason": ",".join(reasons),
        })
    base["price_basis"] = DEFAULT_PRICE_BASIS
    base["approval_status"] = ev.get("approval_status")
    base["approval_attested"] = ev.get("approval_attested")
    base["evidence_class"] = ev.get("evidence_class")
    base["admitted_records"] = ADMITTED_RECORDS
    return base


def restriction_report(symbol: str, *, events: Iterable[dict] | None = None,
                       clearance: dict | None = None,
                       decision_time: str | None = None,
                       verified_store: Iterable | None = None,
                       security_master: dict | None = None) -> dict:
    """Corporate-action restrictions for a security.

    ``clearance`` is honoured ONLY when it carries
    ``evidence_class="verified_store"`` (T16); caller-asserted or
    forged clearance leaves the symbol RESTRICTED — raw unadjusted
    prices only.
    """
    cutoff, err = require_decision_time(decision_time)
    if err:
        return {"status": "INVALID", "reason": err,
                "symbol": str(symbol or "").strip().upper() or None,
                "price_basis": DEFAULT_PRICE_BASIS,
                "adjustment_applied": False,
                "admitted_records": ADMITTED_RECORDS}
    sym = str(symbol or "").strip().upper()
    hist = event_history(sym, events=events, decision_time=cutoff,
                         verified_store=verified_store,
                         security_master=security_master)
    clearance_status = "NO_CLEARANCE_RECORD"
    clearance_trusted = False
    if isinstance(clearance, dict):
        if clearance.get("evidence_class") == EVIDENCE_VERIFIED_STORE:
            verdict = str(clearance.get("record_tier")
                          or clearance.get("clearance_tier") or "").upper()
            clearance_status = verdict or "CLEARANCE_UNSPECIFIED"
            clearance_trusted = True
        else:
            clearance_status = "CLEARANCE_NOT_VERIFIED_STORE"
    restricted = (not clearance_trusted) or clearance_status not in {
        "VERIFIED_DISTRIBUTION_EVENT"}
    reasons = []
    if not clearance_trusted:
        reasons.append("clearance_not_from_verified_store")
    if restricted and clearance_trusted:
        reasons.append("corporate_action_clearance_not_verified")
    return {
        "symbol": sym or None,
        "decision_time": cutoff,
        "price_basis": DEFAULT_PRICE_BASIS,
        "adjustment_applied": False,
        "raw_price_series_mutated": False,
        "ca_restricted": restricted,
        "clearance_status": clearance_status,
        "restriction_reasons": reasons,
        "events": hist["events"],
        "event_count": hist["event_count"],
        "unknown_availability_excluded":
            hist.get("unknown_availability_excluded", 0),
        "admitted_records": ADMITTED_RECORDS,
        "research_only": True,
    }


def correction_impact(*, ledger_path: str | None = None,
                      corrections: Iterable[dict] | None = None,
                      trusted_source_sha256: Iterable[str] | None = None,
                      events: Iterable[dict] | None = None,
                      symbol: str | None = None,
                      security_id: str | None = None,
                      session_date: str | None = None,
                      generation: str | None = None,
                      decision_time: str | None = None,
                      verified_store: Iterable | None = None,
                      security_master: dict | None = None) -> dict:
    """Research interface for correction-impact queries (T19).

    Two evidence paths, both fail-closed:

    - ``ledger_path``: loaded through ``app.correction_impact``'s
      provenance-checked ledger loader (original/proposed values,
      source hashes, disposition/scope/binding restrictions).
    - ``corrections``: caller-supplied dicts are accepted ONLY when
      each carries ``source_sha256`` present in
      ``trusted_source_sha256`` and a ``content_sha256``; arbitrary
      caller assertions of verification are rejected.

    Corrections bind to ``symbol``/``security_id`` (identity checked
    against ``security_master``), ``session_date`` (trade_date) and,
    when the ledger supplies them, ``generation``. Unresolved CA events
    keep the result NOT_COMPUTABLE. Never mutates prices.
    """
    cutoff, err = require_decision_time(decision_time)
    if err:
        return {"status": "NOT_COMPUTABLE", "reason": err,
                "price_basis": DEFAULT_PRICE_BASIS,
                "adjustment_applied": False,
                "admitted_records": ADMITTED_RECORDS}
    base = {"price_basis": DEFAULT_PRICE_BASIS,
            "adjustment_applied": False,
            "raw_price_series_mutated": False,
            "admitted_records": ADMITTED_RECORDS,
            "decision_time": cutoff,
            "research_only": True}

    # --- resolve correction population ---------------------------------
    records, rejected = [], []
    if ledger_path:
        try:
            loaded = _ci.load_correction_ledger(str(ledger_path))
        except Exception as exc:  # fail closed on unreadable ledger
            return {**base, "status": "NOT_COMPUTABLE",
                    "reason": "correction_ledger_unreadable",
                    "detail": type(exc).__name__}
        records = list(loaded.get("records") or [])
        rejected = list(loaded.get("rejected") or [])
    elif corrections is not None:
        trusted = {str(v).lower() for v in (trusted_source_sha256 or [])}
        for i, c in enumerate(corrections):
            if not isinstance(c, dict):
                rejected.append({"row": i, "reason": "row_malformed"})
                continue
            src = str(c.get("source_sha256") or "").lower()
            content = str(c.get("content_sha256") or "").lower()
            if not src or src not in trusted or len(content) != 64:
                rejected.append({"row": i, "symbol":
                                 str(c.get("symbol") or "").upper(),
                                 "reason": "untrusted_correction_source"})
                continue
            records.append({
                "symbol": str(c.get("symbol") or "").upper(),
                "security_id": c.get("security_id"),
                "trade_date": str(c.get("trade_date")
                                  or c.get("session_date") or ""),
                "field": str(c.get("field") or "").lower(),
                "original_value": c.get("original_value"),
                "proposed_value": c.get("proposed_value"),
                "replay_eligible": c.get("replay_eligible") is True,
                "generation": c.get("generation"),
                "source_sha256": src,
                "content_sha256": content,
            })
    else:
        return {**base, "status": "NOT_COMPUTABLE",
                "reason": "no_corrections_supplied"}

    # --- bind corrections to security / session / generation -----------
    want_sym = str(symbol or "").strip().upper() or None
    want_sid = str(security_id or "").strip() or None
    if security_master and want_sym:
        mapped = security_master.get(want_sym)
        if mapped and want_sid and str(mapped) != want_sid:
            return {**base, "status": "NOT_COMPUTABLE",
                    "reason": "identity_conflict_security_master"}
        want_sid = want_sid or (str(mapped) if mapped else None)
    bound, skipped_binding = [], 0
    for r in records:
        rsym = str(r.get("symbol") or "").upper()
        rsid = str(r.get("security_id") or "") or None
        if want_sym and rsym != want_sym:
            skipped_binding += 1
            continue
        if want_sid and rsid and rsid != want_sid:
            skipped_binding += 1
            continue
        if security_master and rsym:
            mapped = security_master.get(rsym)
            if mapped and rsid and str(mapped) != rsid:
                skipped_binding += 1
                continue
        if session_date and str(r.get("trade_date")) != str(session_date):
            skipped_binding += 1
            continue
        if generation and r.get("generation") \
                and str(r["generation"]) != str(generation):
            skipped_binding += 1
            continue
        bound.append(r)

    # --- CA gate: unresolved events keep it NOT_COMPUTABLE -------------
    evs = normalize_events(events, verified_store=verified_store,
                           security_master=security_master)
    unresolved = [e for e in evs
                  if e.get("status") != "confirmed"
                  or not e.get("effective_date")]
    result = {**base,
              "corrections_accepted": len(bound),
              "corrections_rejected": len(rejected),
              "binding_skipped": skipped_binding,
              "unresolved_ca_events": len(unresolved),
              "ca_events": len(evs)}
    if not bound:
        return {**result, "status": "NOT_COMPUTABLE",
                "reason": "no_bound_verified_corrections"}
    if unresolved:
        return {**result, "status": "NOT_COMPUTABLE",
                "reason": "unresolved_ca_events_present"}
    summary = _ci.impact_summary(bound)
    summary.pop("label", None)
    return {**result, **summary,
            "status": "RESEARCH_ONLY",
            "reason": "verified_corrections_bound_no_unresolved_ca",
            "symbol": want_sym,
            "security_id": want_sid,
            "session_date": session_date,
            "generation": generation,
            "note": ("Impact deltas computed by app.correction_impact "
                     "over provenance-checked records; this service "
                     "never mutates price series.")}


def service_status() -> dict:
    """Service self-description for Agents 3/6/8/9 integration."""
    return {
        "service": "ca_runtime",
        "version": 2,
        "price_basis_default": DEFAULT_PRICE_BASIS,
        "action_types": sorted(ACTION_TYPES),
        "kinds_mapped": sorted(KIND_MAP),
        "adjustment_policies": ["raw_unadjusted_v1"],
        "evidence_classes": [EVIDENCE_CALLER_ATTESTED,
                             EVIDENCE_VERIFIED_STORE],
        "decision_time": "required_tz_aware_iso8601",
        "admitted_records": ADMITTED_RECORDS,
        "research_only": True,
        "production_recommendations_enabled": False,
        "contracts": {
            "event_history":
                "event_history(symbol, events=..., decision_time=<required>)",
            "approval_status":
                "approval_status(event, verified_store=...)",
            "adjustment_eligibility":
                "adjustment_eligibility(event, decision_time=<required>, verified_store=...)",
            "restriction_report":
                "restriction_report(symbol, events=..., clearance=..., decision_time=<required>)",
            "correction_impact":
                "correction_impact(ledger_path=...|corrections=..., trusted_source_sha256=..., decision_time=<required>)",
        },
    }
