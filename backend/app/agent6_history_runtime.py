"""Pinned Agent-6 source history: chart-only, never eligible for scoring/replay.

Original byte streams are split solely for transport. All four pins are
checked before parsing, including cache hits. Current identity is not
historical lifecycle certification; calendar evidence is not PIT proof.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "data/reference/agent6-history/raw"
HISTORY_COMMIT = "756f4b8001213f3f8de89c9f2e35d7589b85bbd4"
MASTER_COMMIT = "05eeadeeb36497727d6e0147acbbd70f1e0b3fda"
PINS = {
    "history": "168fd7661e35becf193eedfde895eecfd015a104129634292dcde47f5f5f7fa8",
    "provenance": "70080b51de3ed6a0e5a3d72d309f94b1691499bbcfb036d67849e4c4f41e3355",
    "calendar": "3d9f7a1200d7e3e963b9aeea5315433ea3e69fec14833294e1be156ed4b3880d",
    "master": "b494ce2795bec026a3922b0d4099c6ccb7b786be8ea7c82d4fe439efaa329daa",
}
OPEN = {"verified_open", "verified_exceptional_open", "project_accepted_open"}


def _read_parts(prefix, count):
    expected = [f"{prefix}-{i:03d}.part" for i in range(count)]
    if sorted(p.name for p in ROOT.glob(prefix + "-*.part")) != expected:
        raise ValueError("agent6_fragment_inventory_mismatch")
    return b"".join((ROOT / name).read_bytes() for name in expected)


def _verified_bytes():
    streams = (_read_parts("history", 20), (ROOT / "provenance.json").read_bytes(),
               _read_parts("calendar", 9), (ROOT / "security-master.csv").read_bytes())
    for key, raw in zip(PINS, streams):
        if hashlib.sha256(raw).hexdigest() != PINS[key]:
            raise ValueError("agent6_source_digest_mismatch:" + key)
    return streams


def _csv(raw):
    return csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))


@lru_cache(maxsize=1)
def _index(history_raw, provenance_raw, calendar_raw, master_raw):
    provenance = json.loads(provenance_raw)
    details = provenance["symbols_detail"]
    if provenance["admitted_records"] != 0 or len(details) != 77:
        raise ValueError("agent6_provenance_scope_mismatch")
    master, ids = {}, set()
    for r in _csv(master_raw):
        sym, sid = r["symbol"], r["security_id"]
        if sym in master or sid in ids or not sym or not sid:
            raise ValueError("agent6_identity_not_bijective")
        ids.add(sid)
        master[sym] = r
    calendar = {}
    for r in _csv(calendar_raw):
        day = date.fromisoformat(r["date"])
        if day in calendar:
            raise ValueError("agent6_duplicate_calendar_date")
        calendar[day] = r["status"]
    rows, rejected, counts, seen = defaultdict(list), defaultdict(Counter), Counter(), set()
    for r in _csv(history_raw):
        sym, day = r["symbol"], date.fromisoformat(r["trade_date"])
        key = (sym, day)
        if key in seen or sym not in details:
            raise ValueError("agent6_source_duplicate_or_unbound_symbol")
        seen.add(key)
        counts[sym] += 1
        identity = master.get(sym)
        if (not identity or identity["instrument_class"] != "EQUITY"
                or identity["snapshot_active_status"] != "A"
                or not identity["listing_date"]
                or day < max(date(2015, 1, 1), date.fromisoformat(identity["listing_date"]))):
            rejected[sym]["identity_or_listing"] += 1
            continue
        if calendar.get(day) not in OPEN:
            rejected[sym]["calendar_not_open_or_unavailable"] += 1
            continue
        try:
            o, h, l, c, v = (Decimal(r[k]) for k in ("open","high","low","close","volume"))
            if (not all(x.is_finite() for x in (o,h,l,c,v))
                    or not Decimal(0) < l <= min(o,c) <= max(o,c) <= h
                    or v < 0 or v != v.to_integral_value()):
                raise ValueError()
        except (ValueError, InvalidOperation, TypeError):
            rejected[sym]["invalid_ohlcv"] += 1
            continue
        source = details[sym]
        if not re.fullmatch(r"[0-9a-f]{64}", source["sha256"]):
            raise ValueError("agent6_provenance_digest_invalid")
        rows[sym].append((day.isoformat(), str(o), str(h), str(l), str(c), str(int(v)),
                          calendar[day], source["sha256"]))
    if (sum(counts.values()) != provenance["total_bars"]
            or set(counts) != set(details)
            or any(counts[s] != details[s]["bars"] for s in counts)):
        raise ValueError("agent6_provenance_row_count_mismatch")
    return (master, counts, {s: tuple(sorted(rs)) for s,rs in rows.items()}, rejected)


def report(symbol, security_id):
    """Cached wrapper: the key binds every pinned source file's stat
    signature, so any payload change misses and re-verifies digests.
    Failures are never cached; concurrent identical calls coalesce."""
    from . import runtime_cache as rc
    key = ("a6", HISTORY_COMMIT, MASTER_COMMIT, symbol,
           str(security_id), rc.tree_signature(ROOT))
    return rc.get_or_compute(key, lambda: _report_uncached(symbol, security_id))


def _report_uncached(symbol, security_id):
    """Return None only for an absent source symbol; integrity failures raise."""
    master, counts, rows, rejected = _index(*_verified_bytes())
    if symbol not in counts:
        return None
    base = {"symbol": symbol, "status": "UNAVAILABLE", "rows": [],
            "research_only": True, "certified": False, "data_class": "research_candidate",
            "production_promotion_allowed": False, "admitted_records": 0,
            "verification_scope": "pinned_source_and_display_filters_only",
            "source_commit": HISTORY_COMMIT, "identity_commit": MASTER_COMMIT,
            "source_sha256": dict(PINS), "source_observations": counts[symbol],
            "conflicting_dates_withheld": [], "missing_partitions": [],
            "note": "Unadjusted source observations; no lifecycle, CA, PIT, scoring or replay certification."}
    if master.get(symbol, {}).get("security_id") != str(security_id):
        return {**base, "reasons": ["agent6_security_id_mismatch"]}
    output = [{"date": day,"open":o,"high":h,"low":l,"close":c,"volume":v,
               "calendar_status": status,"source_id":"chukul_historydata",
               "provenance_ref": digest,"dataset":"agent6_nonuniverse_history"}
              for day,o,h,l,c,v,status,digest in rows.get(symbol,()) if day <= date.today().isoformat()]
    return {**base, "status": "RESEARCH_ONLY" if output else "UNAVAILABLE",
            "rows": output, "invalid_rows": counts[symbol]-len(output),
            "withheld_by_reason": dict(rejected[symbol]),
            "reasons": [] if output else ["no_supported_candidate_bars"]}


def audit():
    """Reconcile raw population to displayable observations, not admission."""
    _, counts, rows, rejected = _index(*_verified_bytes())
    reasons = Counter()
    for v in rejected.values():
        reasons.update(v)
    return {"source_rows": sum(counts.values()), "source_symbols":len(counts),
            "displayable_rows":sum(map(len,rows.values())), "displayable_symbols":len(rows),
            "withheld_by_reason":dict(reasons),"admitted_records":0}
