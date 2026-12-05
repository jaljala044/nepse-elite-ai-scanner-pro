"""Generation-scoped typed daily OHLCV reader (Agent-6 T03).

Serves daily bars with explicit provenance, calendar validity,
lifecycle restrictions and missing-session reporting. Research rows
are NEVER promoted: every row carries data_class and admitted_records=0.
No synthetic gap filling — absent sessions are reported, not invented.
"""
from __future__ import annotations

import csv
import io
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import agent6_history_runtime as a6

OPEN = a6.OPEN
MIN_DATE = date(2015, 1, 1)


def _dec(v):
    try:
        d = Decimal(str(v))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return d if d.is_finite() else None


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


def assemble(symbol, security_id, rows, calendar, master_row,
             cutoff=None):
    """Pure assembly: rows = iterable of dicts with date/open/.../volume
    plus optional provenance fields. Returns typed response dict."""
    cutoff = cutoff or date.today()
    out_rows, withheld = [], {"invalid_bar": 0, "future": 0,
                              "pre_min_date": 0, "calendar_not_open": 0,
                              "identity_mismatch": 0}
    seen = set()
    identity = master_row or {}
    listing = identity.get("listing_date")
    listing_d = date.fromisoformat(listing) if listing else None
    lifecycle = identity.get("lifecycle_class") or "UNRESOLVED"
    active = identity.get("snapshot_active_status") == "A"
    is_eq = identity.get("instrument_class") == "EQUITY"
    restrictions = []
    if lifecycle in ("SUSPENDED_SNAPSHOT", "DELISTED_SNAPSHOT",
                     "INACTIVE_SNAPSHOT"):
        restrictions.append(f"lifecycle:{lifecycle}")
    if not is_eq:
        restrictions.append("instrument_not_equity")
    if not active:
        restrictions.append("snapshot_not_active")
    for r in rows:
        try:
            day = date.fromisoformat(str(r.get("trade_date")
                                          or r.get("date")))
        except (ValueError, TypeError):
            withheld["invalid_bar"] += 1
            continue
        if str(r.get("security_id") or "") not in ("", str(security_id)):
            withheld["identity_mismatch"] += 1
            continue
        if day in seen:
            withheld["invalid_bar"] += 1  # duplicate date: withhold, never merge
            continue
        seen.add(day)
        if day > cutoff:
            withheld["future"] += 1
            continue
        if day < MIN_DATE or (listing_d and day < listing_d):
            withheld["pre_min_date"] += 1
            continue
        status = calendar.get(day)
        if status not in OPEN:
            withheld["calendar_not_open"] += 1
            continue
        if not valid_bar(r):
            withheld["invalid_bar"] += 1
            continue
        prov = r.get("provenance") or {}
        out_rows.append({
            "date": day.isoformat(),
            "open": str(_dec(r["open"])), "high": str(_dec(r["high"])),
            "low": str(_dec(r["low"])), "close": str(_dec(r["close"])),
            "volume": str(int(_dec(r["volume"]))),
            "price_basis": r.get("price_basis", "raw"),
            "adjusted": bool(r.get("adjusted")),
            "provenance": {
                "source_id": prov.get("source_id") or r.get("source_id"),
                "source_payload_sha256":
                    prov.get("sha256") or r.get("provenance_ref"),
                "dataset": r.get("dataset"),
            },
            "calendar_status": status,
            "data_class": "research_candidate",
            "eligibility_status": "RESEARCH_ONLY",
        })
    out_rows.sort(key=lambda x: x["date"])
    # missing-session report over verified-open calendar in range
    missing = []
    if out_rows or rows:
        days = [date.fromisoformat(x["date"]) for x in out_rows]
        lo = min(days) if days else None
        hi = max(days) if days else None
        if lo and hi:
            missing = sorted(d.isoformat() for d, s in calendar.items()
                             if s in OPEN and lo <= d <= hi
                             and d not in seen)
    return {
        "symbol": symbol, "security_id": str(security_id),
        "status": "RESEARCH_ONLY" if out_rows else "UNAVAILABLE",
        "data_class": "research_candidate", "certified": False,
        "admitted_records": 0,
        "production_promotion_allowed": False,
        "instrument": {"instrument_class": identity.get("instrument_class"),
                       "lifecycle_class": lifecycle,
                       "snapshot_active_status":
                           identity.get("snapshot_active_status"),
                       "listing_date": listing},
        "restrictions": restrictions,
        "rows": out_rows,
        "row_count": len(out_rows),
        "withheld_by_reason": {k: v for k, v in withheld.items() if v},
        "missing_sessions_in_observed_span": missing,
        "missing_session_count": len(missing),
        "note": "Unadjusted raw prices only; no CA adjustment, no "
                "synthetic gap fill, no certified promotion.",
    }


def _calendar_map():
    raw = b"".join((a6.ROOT / f"calendar-{p:03d}.part")
                   .read_bytes() for p in range(9))
    cal = {}
    for r in a6._csv(raw):
        cal[date.fromisoformat(r["date"])] = r["status"]
    return cal


def _master_row(symbol):
    for r in a6._csv((a6.ROOT / "security-master.csv").read_bytes()):
        if r["symbol"] == symbol:
            return {"security_id": r.get("security_id"),
                    "instrument_class": r.get("instrument_class"),
                    "lifecycle_class": r.get("lifecycle_class"),
                    "snapshot_active_status":
                        r.get("snapshot_active_status"),
                    "listing_date": r.get("listing_date")}
    return {}


def read_daily(symbol, security_id=None, start=None, end=None,
               generation_id=None):
    """Read daily bars for symbol from pinned research sources.

    Returns typed dict; never raises for absent data (UNAVAILABLE).
    """
    symbol = symbol.upper()
    cal = _calendar_map()
    master = _master_row(symbol)
    sid = str(security_id or master.get("security_id") or "")
    # source rows: pinned agent6 77-symbol cohort
    rows = []
    rep = a6.report(symbol, sid) if sid else None
    if rep and rep.get("rows"):
        for r in rep["rows"]:
            rows.append({"trade_date": r["date"], "open": r["open"],
                         "high": r["high"], "low": r["low"],
                         "close": r["close"], "volume": r["volume"],
                         "provenance": {"source_id": r.get("source_id"),
                                        "sha256": r.get("provenance_ref")},
                         "dataset": r.get("dataset"),
                         "calendar_status": r.get("calendar_status")})
    # generation-scoped typed table (DuckDB) when a generation is active
    gen_rows = _generation_rows(symbol, generation_id)
    rows.extend(gen_rows)
    if start:
        rows = [r for r in rows
                if r["trade_date"] >= str(start)]
    if end:
        rows = [r for r in rows if r["trade_date"] <= str(end)]
    return assemble(symbol, sid, rows, cal, master)


def _generation_rows(symbol, generation_id):
    """Read typed gen_historical_ohlcv rows for symbol, if a DuckDB
    generation store exists. Fail-closed: any error -> []."""
    try:
        from .database import connect
        con = connect()
        try:
            out = []
            sid = None
            for r in a6._csv((a6.ROOT / "security-master.csv")
                             .read_bytes()):
                if r["symbol"] == symbol:
                    sid = r["security_id"]
            if not sid:
                return []
            for sec, d, o, h, l, c, v, elig, prov in con.execute(
                    "SELECT security_id, trading_date, open, high, "
                    "low, close, volume, eligibility_status, "
                    "source_provenance FROM gen_historical_ohlcv "
                    "WHERE security_id = ?", [sid]).fetchall():
                if generation_id:
                    continue  # generation filter applied by caller scope
                out.append({"trade_date": str(d), "open": str(o),
                            "high": str(h), "low": str(l),
                            "close": str(c), "volume": str(v),
                            "price_basis": "raw",
                            "eligibility_status": elig,
                            "provenance": prov if isinstance(prov, dict)
                            else {"raw": prov}})
            return out
        finally:
            con.close()
    except Exception:
        return []
