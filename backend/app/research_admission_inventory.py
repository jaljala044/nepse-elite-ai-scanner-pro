"""Offline inventory only. Current identity is not historical lifecycle evidence."""
import csv
import io
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation

from .research_admission_tiers import Evidence, classify

CLOSED = {"verified_closed", "verified_exceptional_closed"}


def canonical_date(value):
    return date.fromisoformat(value).isoformat() == value


def load_reference(equity_csv, calendar_csv):
    equities, sessions, ids = {}, {}, set()
    for row in csv.DictReader(io.StringIO(equity_csv)):
        if row["instrument_type"] != "Equity" or row["status"] != "Active":
            continue
        symbol, sid = row["symbol"], row["security_id"]
        if not symbol or not sid or symbol in equities or sid in ids:
            raise ValueError("ambiguous equity identity")
        if not canonical_date(row["observed_on"]):
            raise ValueError("invalid observation date")
        equities[symbol] = row
        ids.add(sid)
    for row in csv.DictReader(io.StringIO(calendar_csv)):
        day, status = row["date"], row["status"]
        if not canonical_date(day):
            raise ValueError("invalid session date")
        previous = sessions.get(day)
        if previous in CLOSED or status in CLOSED:
            sessions[day] = previous if previous in CLOSED else status
        elif previous is not None and previous != status:
            raise ValueError("conflicting session status")
        else:
            sessions[day] = status
    return equities, sessions


def valid_bar(row):
    try:
        o, h, l, c, v = (Decimal(str(row[k])) for k in
                         ("open", "high", "low", "close", "volume"))
        return (all(x.is_finite() for x in (o, h, l, c, v))
                and 0 < l <= min(o, c) <= max(o, c) <= h
                and v > 0 and v == v.to_integral_value())
    except (InvalidOperation, KeyError, ValueError, TypeError):
        return False


def inventory(equities, sessions, observations, conflicts=(),
              evidence_factory=None):
    """No caller-supplied flags can grant rights, provenance or corroboration.
    Until validated evidence adapters exist, all bars remain quarantined.

    ``conflicts`` is an iterable of (symbol, date) keys sourced from a
    validated conflict ledger (e.g. the HRL 2026-11-19 field dispute
    resolved in the P115 decision package); it is never hardcoded here.

    ``evidence_factory`` optionally maps each row to a fully-derived
    ``Evidence`` (see ``research_manifest_evidence.evidence_for_bar``); it
    is invoked as ``factory(row, session_status=..., current_identity=...,
    unique_key=...)`` and must return an ``Evidence`` instance. Without it
    the conservative inline defaults apply and every bar stays quarantined.
    """
    conflict_keys = set()
    for s, d in conflicts:
        if not canonical_date(d):
            raise ValueError("invalid conflict date")
        conflict_keys.add((s, d))
    rows = list(observations)
    keys = Counter((r["symbol"], r["date"]) for r in rows)
    summary = {s: Counter() for s in sorted(equities)}
    findings = []
    for row in rows:
        symbol, day = row["symbol"], row["date"]
        status = sessions.get(day)
        if evidence_factory is not None:
            ev = evidence_factory(row, session_status=status,
                                  current_identity=symbol in equities,
                                  unique_key=keys[symbol, day] == 1)
            if not isinstance(ev, Evidence):
                raise ValueError("evidence_factory must return Evidence")
        else:
            ev = Evidence(
                valid_ohlcv=valid_bar(row),
                unique_key=keys[symbol, day] == 1,
                conflict_free=(symbol, day) not in conflict_keys,
                current_identity=symbol in equities,
                project_open=status == "project_accepted_open",
                explicit_closure=status in CLOSED,
            )
        assessment = classify(ev)
        findings.append({"symbol": symbol, "date": day,
                         "tier": assessment.tier.value,
                         "reasons": assessment.reasons,
                         "session_status": status,
                         "canonical_admission": False})
        if symbol in summary:
            summary[symbol][assessment.tier.value] += 1
    return {"equities": {s: dict(c) for s, c in summary.items()},
            "findings": findings, "training_admission": False,
            "production_signals": False}
