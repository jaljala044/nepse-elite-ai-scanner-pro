"""Generation-scoped typed daily OHLCV reader (Agent-6 T03, corrected
T09-T13 on PR #580).

Isolation and integrity rules:
- Generation reads are bound to an explicit (release_id, generation_id)
  pair verified against generation_imports; unknown or mismatched
  generations return an explicit UNAVAILABLE state. Observations from
  different generations are never mixed; generation-scoped reads do
  not silently merge the pinned research cohort.
- Duplicate/conflicting observations for the same security+session
  are ALL withheld — the first observation is never silently retained.
- Every row requires a verified security_id matching the request.
- Point-in-time: an explicit decision_cutoff is enforced;
  available_at <= decision_cutoff and observation date <= cutoff.
  Observation date and evidence-availability date are separate fields.
- Artifact bindings: calendar and security-master are parsed only
  from SHA-256-verified bytes (agent6 PINS).
- Price basis: only raw/unadjusted observations are served; adjusted
  observations are rejected. Corporate-action restrictions preserved.
- Missing sessions are computed over the requested verified
  trading-session range; rejected observations never mark a session
  as observed. No synthetic gap filling anywhere.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path

from . import agent6_history_runtime as a6

OPEN = a6.OPEN
MIN_DATE = date(2015, 1, 1)
SUPPORTED_PRICE_BASIS = {"raw", "unadjusted"}
# Availability stamp for the pinned research cohort: the evidence
# publication date of the Agent-6 dedup bundle (2026-12-04 artifacts).
PINNED_AVAILABLE_AT = "2026-12-04"


def _dec(v):
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return d if d.is_finite() else None


def _dt(v):
    """Parse ISO date or datetime to aware UTC datetime; None on fail."""
    if v is None:
        return None
    try:
        d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def valid_bar(row) -> bool:
    """Strict OHLCV geometry + finite positive prices, integer volume."""
    try:
        o, h, l, c = (_dec(row.get(k)) for k in ("open", "high", "low", "close"))
        v = _dec(row.get("volume"))
    except Exception:
        return False
    if None in (o, h, l, c, v):
        return False
    return (Decimal(0) < l <= min(o, c) <= max(o, c) <= h
            and v >= 0 and v == v.to_integral_value())


def _canon(row):
    """Canonical observation tuple for conflict comparison."""
    return tuple(str(row.get(k)) for k in
                 ("open", "high", "low", "close", "volume"))


@lru_cache(maxsize=1)
def _verified_calendar_master():
    """Parse calendar + master ONLY from SHA-256-verified bytes.

    a6._verified_bytes() raises on any pin mismatch — callers get an
    explicit integrity failure, never unverified data.
    """
    _h, _p, cal_raw, master_raw = a6._verified_bytes()
    cal = {}
    for r in a6._csv(cal_raw):
        cal[date.fromisoformat(r["date"])] = r["status"]
    master = {}
    for r in a6._csv(master_raw):
        master[r["symbol"]] = {
            "security_id": r.get("security_id"),
            "instrument_class": r.get("instrument_class"),
            "lifecycle_class": r.get("lifecycle_class"),
            "snapshot_active_status": r.get("snapshot_active_status"),
            "listing_date": r.get("listing_date"),
            "effective_from": r.get("effective_from"),
            "effective_to": r.get("effective_to")}
    return cal, master


def _calendar_map():
    return _verified_calendar_master()[0]


def _master_row(symbol):
    return _verified_calendar_master()[1].get(symbol, {})


def assemble(symbol, security_id, rows, calendar, master_row,
             cutoff=None, start=None, end=None):
    """Pure assembly with full integrity gating.

    rows: iterable of dicts; each may carry trade_date/date,
    open/high/low/close/volume, security_id, available_at,
    price_basis, adjusted, provenance, dataset, restriction_flags.
    cutoff: explicit ISO date/datetime decision cutoff (PIT).
    """
    cutoff_d = _dt(cutoff) if cutoff else None
    cutoff_day = cutoff_d.date() if cutoff_d else None
    # Future observations are always rejected; without an explicit
    # consumer cutoff the effective bound is "now" (pit_bounded=False).
    eff_cutoff_d = cutoff_d or datetime.now(timezone.utc)
    eff_cutoff_day = eff_cutoff_d.date()
    withheld = {}
    def wh(reason):
        withheld[reason] = withheld.get(reason, 0) + 1

    identity = master_row or {}
    listing = identity.get("listing_date")
    try:
        listing_d = date.fromisoformat(listing) if listing else None
    except ValueError:
        listing_d = None
    try:
        eff_from = date.fromisoformat(identity.get("effective_from")) \
            if identity.get("effective_from") else None
    except ValueError:
        eff_from = None
    try:
        eff_to = date.fromisoformat(identity.get("effective_to")) \
            if identity.get("effective_to") else None
    except ValueError:
        eff_to = None
    lifecycle = identity.get("lifecycle_class") or "UNRESOLVED"
    restrictions = ["pit_lifecycle_snapshot_only"]
    if lifecycle in ("SUSPENDED_SNAPSHOT", "DELISTED_SNAPSHOT",
                     "INACTIVE_SNAPSHOT"):
        restrictions.append(f"lifecycle:{lifecycle}")
    if identity.get("instrument_class") != "EQUITY":
        restrictions.append("instrument_not_equity")
    if identity.get("snapshot_active_status") != "A":
        restrictions.append("snapshot_not_active")

    # Pass 1: parse + per-row reject (anything rejected here can never
    # mark a session observed).
    parsed = []
    for r in rows:
        try:
            day = date.fromisoformat(str(r.get("trade_date")
                                          or r.get("date")))
        except (ValueError, TypeError):
            wh("invalid_bar"); continue
        rid = str(r.get("security_id") or "")
        if rid != str(security_id):
            wh("identity_mismatch"); continue
        basis = str(r.get("price_basis") or "raw").lower()
        if r.get("adjusted") or basis not in SUPPORTED_PRICE_BASIS:
            wh("adjusted_price_basis"); continue
        avail = _dt(r.get("available_at"))
        if avail is None:
            wh("availability_unknown"); continue
        if avail > eff_cutoff_d:
            wh("available_after_cutoff"); continue
        if day > eff_cutoff_day:
            wh("future_observation"); continue
        if day < MIN_DATE or (listing_d and day < listing_d):
            wh("pre_min_date"); continue
        if (eff_from and day < eff_from) or (eff_to and day > eff_to):
            wh("outside_effective_window"); continue
        if calendar.get(day) not in OPEN:
            wh("calendar_not_open"); continue
        if not valid_bar(r):
            wh("invalid_bar"); continue
        parsed.append((day, r))

    # Pass 2: conflict detection per (security_id, session). ALL
    # conflicting observations are withheld — never first-wins.
    by_key = {}
    for day, r in parsed:
        by_key.setdefault(day, []).append(r)
    accepted, seen = [], set()
    for day in sorted(by_key):
        group = by_key[day]
        distinct = {_canon(r) for r in group}
        if len(distinct) > 1:
            wh("conflicting_observations")
            continue
        if len(group) > 1:
            wh("exact_duplicate_collapsed")
        seen.add(day)
        r = group[0]
        prov = r.get("provenance") or {}
        # Most restrictive wins across identical OHLCV peers:
        # union of restriction flags; worst eligibility status.
        flags = sorted({f for g in group
                        for f in (g.get("restriction_flags") or [])})
        elig_rank = {"EXCLUDED": 0, "QUARANTINED": 1,
                     "PENDING_REVIEW": 2, "RESEARCH_ONLY": 3,
                     "ELIGIBLE": 4}
        worst = min(group,
                    key=lambda g: elig_rank.get(
                        g.get("eligibility_status", "RESEARCH_ONLY"), 2))
        peer_elig = worst.get("eligibility_status", "RESEARCH_ONLY")
        accepted.append({
            "date": day.isoformat(),
            "open": str(_dec(r["open"])), "high": str(_dec(r["high"])),
            "low": str(_dec(r["low"])), "close": str(_dec(r["close"])),
            "volume": str(int(_dec(r["volume"]))),
            "price_basis": "raw",
            "adjusted": False,
            "provenance": {
                "source_id": prov.get("source_id") or r.get("source_id"),
                "source_payload_sha256":
                    prov.get("sha256") or prov.get("source_payload_sha256")
                    or r.get("provenance_ref"),
                "dataset": r.get("dataset"),
                "verified_source_sha256": r.get("verified_source_sha256"),
            },
            "available_at": _dt(r.get("available_at")).isoformat(),
            "calendar_status": calendar.get(day),
            "restriction_flags": flags,
            "data_class": "research_candidate",
            "eligibility_status": ("RESEARCH_ONLY"
                                   if peer_elig in (None, "")
                                   else peer_elig),
        })

    # Missing sessions over the REQUESTED verified-open range when a
    # range is given, else the observed span. Rejected rows never count.
    missing = []
    lo = hi = None
    if start:
        try: lo = date.fromisoformat(str(start))
        except ValueError: pass
    if end:
        try: hi = date.fromisoformat(str(end))
        except ValueError: pass
    if lo is None and accepted:
        lo = date.fromisoformat(accepted[0]["date"])
    if hi is None and accepted:
        hi = date.fromisoformat(accepted[-1]["date"])
    if lo and hi and lo <= hi:
        missing = sorted(d.isoformat() for d, s in calendar.items()
                         if s in OPEN and lo <= d <= hi
                         and d not in seen)
    return {
        "symbol": symbol, "security_id": str(security_id),
        "status": "RESEARCH_ONLY" if accepted else "UNAVAILABLE",
        "data_class": "research_candidate", "certified": False,
        "admitted_records": 0,
        "production_promotion_allowed": False,
        "decision_cutoff": cutoff,
        "pit_bounded": cutoff_d is not None,
        "instrument": {"instrument_class": identity.get("instrument_class"),
                       "lifecycle_class": lifecycle,
                       "snapshot_active_status":
                           identity.get("snapshot_active_status"),
                       "listing_date": listing},
        "restrictions": restrictions,
        "rows": accepted,
        "row_count": len(accepted),
        "withheld_by_reason": withheld,
        "rejected_observation_count": sum(withheld.values()),
        "missing_sessions_in_range": missing,
        "missing_session_count": len(missing),
        "requested_range": {"start": str(start) if start else None,
                            "end": str(end) if end else None},
        "note": "Unadjusted raw prices only; available_at<=cutoff "
                "enforced; conflicting duplicates withheld wholesale; "
                "no CA adjustment, no synthetic gap fill, no certified "
                "promotion.",
    }


def _pinned_rows(symbol, security_id):
    """Rows from the pinned Agent-6 research cohort (sha256-verified
    upstream by a6.report). available_at = bundle publication date."""
    rep = a6.report(symbol, security_id)
    if not rep or not rep.get("rows"):
        return []
    return [{"trade_date": r["date"], "open": r["open"],
             "high": r["high"], "low": r["low"], "close": r["close"],
             "volume": r["volume"], "security_id": security_id,
             "price_basis": "raw", "available_at": PINNED_AVAILABLE_AT,
             "provenance": {"source_id": r.get("source_id"),
                            "sha256": r.get("provenance_ref")},
             "dataset": r.get("dataset"),
             "verified_source_sha256":
                 (rep.get("source_sha256") or {}).get("history")} \
            for r in rep["rows"]]


def _generation_rows(symbol, security_id, generation_id, release_id,
                     decision_cutoff=None):
    """Read only a verified, active generation inside its persisted PIT cutoff.

    A generation_imports row is merely an import binding, *not* proof that
    the typed bytes are intact or that activation was approved. Legacy
    unreceipted generations are excluded without mutating their audit data.
    """
    if not security_id or not str(security_id).strip():
        return [], "security_identity_unverified", None

    try:
        from .database import connect
        from .storage import (_generation_operation_lock,
                              _research_read_guard_tx)
    except Exception as exc:
        return [], f"generation_store_import_failed:{type(exc).__name__}", None

    with _generation_operation_lock(generation_id):
        try:
            con = connect()
        except Exception as exc:
            return [], f"generation_store_unavailable:{type(exc).__name__}", None
        try:
            try:
                binds = con.execute(
                    "SELECT release_id, generation_id FROM generation_imports "
                    "WHERE generation_id = ?", [generation_id]).fetchall()
            except Exception:
                return [], "generation_binding_unreadable", None
            if not binds:
                return [], "unknown_generation", None
            releases = {b[0] for b in binds}
            if release_id is not None and release_id not in releases:
                return [], "release_generation_mismatch", None
            if len(releases) != 1:
                return [], "ambiguous_release_binding", None
            bound_release = next(iter(releases))

            try:
                state = con.execute(
                    "SELECT release_id, status FROM generation_state "
                    "WHERE generation_id = ?", [generation_id]).fetchone()
            except Exception:
                return [], "generation_lifecycle_unavailable", None
            if state is None or state[1] != "activated":
                return [], "generation_not_activated", None
            if state[0] != bound_release:
                return [], "generation_identity_or_count_mismatch", None

            try:
                cutoff_row = con.execute(
                    "SELECT release_id, decision_cutoff_utc "
                    "FROM gen_activation_cutoff WHERE generation_id = ?",
                    [generation_id]).fetchone()
            except Exception:
                return [], "legacy_activation_cutoff_unverified", None
            if (cutoff_row is None or cutoff_row[0] != bound_release
                    or cutoff_row[1] is None):
                return [], "legacy_activation_cutoff_unverified", None
            activated_cutoff = cutoff_row[1].astimezone(timezone.utc)
            effective_cutoff = activated_cutoff
            if decision_cutoff is not None:
                requested = _dt(decision_cutoff)
                if requested is None:
                    return [], "invalid_decision_cutoff", None
                if requested > activated_cutoff:
                    return [], "decision_cutoff_exceeds_activation", None
                effective_cutoff = requested

            # Verification and the row fetch share ONE transaction so
            # the fingerprint-verified snapshot is exactly what is read
            # (T14 TOCTOU).
            try:
                con.execute("BEGIN TRANSACTION")
                reason = _research_read_guard_tx(
                    con, bound_release, generation_id)
                if reason:
                    con.execute("ROLLBACK")
                    return [], reason, None

                # persist_generation stores a typed, symbol-bound identity
                # key: a bare producer numeric SID must never match a
                # different security in another generation.
                typed_sid = f"NEPSE:{str(symbol).upper()}:{security_id}"
                rows = con.execute(
                    "SELECT security_id, trading_date, open, high, low, "
                    "close, volume, eligibility_status, restriction_flags, "
                    "source_provenance FROM gen_historical_ohlcv "
                    "WHERE security_id = ? AND generation_id = ? "
                    "AND trading_date <= ? ORDER BY trading_date",
                    [typed_sid, generation_id,
                     effective_cutoff.date()]).fetchall()
                con.execute("COMMIT")
            except Exception:
                try:
                    con.execute("ROLLBACK")
                except Exception:
                    pass
                return [], "generation_query_failed", None
        finally:
            con.close()

    out = []
    for sec, d, o, h, l, close, volume, elig, rflags, prov in rows:
        try:
            prov_d = json.loads(prov) if isinstance(prov, str) else prov
            restrictions = (json.loads(rflags)
                            if isinstance(rflags, str) else rflags)
            if (not isinstance(prov_d, dict)
                    or not isinstance(restrictions, list)):
                return [], "generation_row_provenance_invalid", None
        except (ValueError, TypeError):
            return [], "generation_row_provenance_invalid", None
        # Retrieval and import timestamps are not contemporary
        # availability evidence. Only the source-qualified field is used.
        out.append({
            "trade_date": str(d), "open": str(o), "high": str(h),
            "low": str(l), "close": str(close), "volume": str(volume),
            "security_id": str(security_id), "price_basis": "raw",
            "available_at": prov_d.get("available_at"),
            "eligibility_status": elig, "restriction_flags": restrictions,
            "provenance": prov_d, "dataset": "typed_generation",
        })
    return out, None, effective_cutoff.isoformat()

def read_daily(symbol, security_id=None, start=None, end=None,
               generation_id=None, release_id=None, decision_cutoff=None):
    """Read daily bars for symbol.

    generation_id given -> verified ACTIVE typed generation only, bound
    to its imported release, durable cutoff and current typed-row proof;
    the pinned cohort is never mixed in.
    generation_id absent -> pinned Agent-6 research cohort ONLY.
    decision_cutoff: explicit PIT cutoff (ISO date/datetime); rows
    with available_at after cutoff or observation date after cutoff
    are withheld.
    """
    symbol = symbol.upper()
    cal, master = _verified_calendar_master()
    m = master.get(symbol, {})
    master_sid = str(m.get("security_id") or "")
    sid = str(security_id or master_sid)
    if security_id and master_sid and sid != master_sid:
        return {"symbol": symbol, "security_id": sid,
                "status": "UNAVAILABLE", "data_class":
                "research_candidate", "certified": False,
                "admitted_records": 0,
                "production_promotion_allowed": False,
                "reasons": ["security_id_symbol_mismatch"],
                "rows": [], "row_count": 0, "withheld_by_reason": {},
                "missing_sessions_in_range": [],
                "missing_session_count": 0}
    gen_error = None
    gen_cutoff = None
    if generation_id:
        if not master_sid.strip():
            gen_error = "security_identity_unverified"
        else:
            rows, gen_error, gen_cutoff = _generation_rows(
                symbol, master_sid, generation_id, release_id, decision_cutoff)
        if gen_error:
            return {"symbol": symbol, "security_id": sid,
                    "status": "UNAVAILABLE", "data_class":
                    "research_candidate", "certified": False,
                    "admitted_records": 0,
                    "production_promotion_allowed": False,
                    "generation_id": generation_id,
                    "release_id": release_id,
                    "generation_scoped": True,
                    "reasons": [gen_error], "rows": [], "row_count": 0,
                    "withheld_by_reason": {}, "missing_sessions_in_range": [],
                    "missing_session_count": 0}
    else:
        rows = _pinned_rows(symbol, sid) if sid else []
    for r in rows:
        r.setdefault("security_id", sid)
    out = assemble(symbol, sid, rows, cal, m,
                   cutoff=decision_cutoff or gen_cutoff,
                   start=start, end=end)
    if generation_id:
        out["generation_id"] = generation_id
        out["release_id"] = release_id
        out["generation_scoped"] = True
    else:
        out["generation_scoped"] = False
        out["source"] = "agent6_pinned_research_cohort"
    return out
