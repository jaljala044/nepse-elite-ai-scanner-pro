"""T14 — historical correction impact (research-only).

Consumes correction-request ledgers (Agent-10 v5 schema: per-field
original_value -> proposed_value with source hashes and
admission_status) and produces BEFORE/AFTER research comparisons.

Hard rules:
- Corrections are PROPOSALS. admission_status is never upgraded
  here; every derived artifact is labelled research_only.
- `replay_with_corrections` returns NEW bar dicts — inputs are never
  mutated, and corrected bars carry `correction_applied: true` plus
  the ledger row identity so any downstream consumer can distinguish
  corrected-research bars from canonical bars.
- Missing ledger, malformed rows, or non-PROPOSED admission statuses
  fail closed.
"""
from __future__ import annotations

import csv
import json
from decimal import Decimal

LEDGER_STATUSES = {"PROPOSED_REPAIR_PENDING_RELEASE_GATE",
                   "PROPOSED", "STAGED"}
PRICE_FIELDS = {"open", "high", "low", "close"}


def _s(d):
    if d is None:
        return None
    return format(d.normalize(), "f")


def _d(v):
    try:
        x = Decimal(str(v))
    except Exception:
        return None
    return x if x.is_finite() else None


def load_correction_ledger(path):
    """Load a correction-request ledger (CSV or JSON). Returns
    {records, rejected, summary}. Fail-closed on unreadable input."""
    p = str(path)
    records, rejected = [], []
    try:
        if p.endswith(".json"):
            with open(p) as f:
                doc = json.load(f)
            rows = doc.get("requests", doc if isinstance(doc, list)
                           else [])
            if isinstance(rows, dict):
                rows = rows.get("records", [])
        else:
            with open(p, newline="") as f:
                rows = list(csv.DictReader(f))
    except (OSError, ValueError) as exc:
        return {"records": [], "rejected": [{"reason":
                                             f"ledger_unreadable:{exc}"}],
                "summary": {"total": 0}}
    for i, r in enumerate(rows or []):
        if not isinstance(r, dict):
            rejected.append({"row": i, "reason": "row_malformed"})
            continue
        sym = str(r.get("symbol", "")).strip().upper()
        day = str(r.get("trade_date", ""))[:10]
        field = str(r.get("affected_field", "")).strip().lower()
        status = str(r.get("admission_status", ""))
        if not sym or len(day) != 10 or field not in PRICE_FIELDS \
                and field != "volume":
            rejected.append({"row": i, "reason": "identity_or_field"})
            continue
        if status not in LEDGER_STATUSES:
            rejected.append({"row": i, "symbol": sym,
                             "reason": f"admission_status:{status}"})
            continue
        ov, pv = _d(r.get("original_value")), _d(r.get("proposed_value"))
        if ov is None or pv is None:
            rejected.append({"row": i, "symbol": sym,
                             "reason": "value_not_numeric"})
            continue
        records.append({
            "symbol": sym, "trade_date": day, "field": field,
            "original_value": str(ov), "proposed_value": str(pv),
            "price_basis": r.get("price_basis"),
            "admission_status": status,
            "correction_rationale": r.get("correction_rationale"),
            "original_source_hash": r.get("original_source_hash"),
            "replacement_source_hash":
                r.get("replacement_source_hash"),
            "value_binding": r.get("value_binding"),
        })
    return {"records": records, "rejected": rejected,
            "summary": {
                "total_rows": len(rows or []),
                "accepted_proposals": len(records),
                "rejected_rows": len(rejected),
                "fields": sorted({r["field"] for r in records}),
                "symbols": len({r["symbol"] for r in records}),
                "admitted_records": 0,
                "note": ("all rows are PROPOSED corrections pending "
                         "release gate; nothing here is admitted")}}


def impact_summary(records):
    """Before/after deltas per (symbol, date, field) — research only."""
    by_key, by_symbol, by_field = {}, {}, {}
    for r in records or []:
        k = (r["symbol"], r["trade_date"], r["field"])
        by_key.setdefault(k, {"original": r["original_value"],
                              "proposed": r["proposed_value"],
                              "count": 0})
        by_key[k]["count"] += 1
        by_symbol[r["symbol"]] = by_symbol.get(r["symbol"], 0) + 1
        by_field[r["field"]] = by_field.get(r["field"], 0) + 1
    deltas = []
    for (sym, day, field), v in sorted(by_key.items()):
        o, p = _d(v["original"]), _d(v["proposed"])
        deltas.append({
            "symbol": sym, "trade_date": day, "field": field,
            "original_value": v["original"],
            "proposed_value": v["proposed"],
            "abs_delta": _s(abs(p - o)) if o is not None
            and p is not None else None,
            "pct_delta": _s((p - o) / o * 100)
            if o not in (None, Decimal(0)) and p is not None
            else None,
            "conflicting_proposals": v["count"] > 1})
    return {"label": "correction_impact_research_only",
            "distinct_cells": len(by_key),
            "by_symbol": by_symbol, "by_field": by_field,
            "deltas": deltas,
            "admitted_records": 0}


def replay_with_corrections(bars, records):
    """Return corrected COPIES of bars for research replay.

    bars: list of dicts with symbol/date/field keys. Only exact
    (symbol, trade_date, field) matches are replaced; originals are
    never mutated. Conflicting proposals for the same cell are NOT
    applied (fail closed) and reported.
    """
    idx, conflicts = {}, set()
    for r in records or []:
        k = (r["symbol"], r["trade_date"], r["field"])
        if k in idx and idx[k] != r["proposed_value"]:
            conflicts.add(k)
        idx[k] = r["proposed_value"]
    out, applied, skipped = [], 0, 0
    for b in bars or []:
        b = dict(b)
        sym = str(b.get("symbol", "")).upper()
        day = str(b.get("date", b.get("trade_date", "")))[:10]
        hit = False
        for field in list(PRICE_FIELDS | {"volume"}):
            k = (sym, day, field)
            if k in conflicts:
                continue
            if k in idx and field in b:
                b[field] = idx[k]
                b["correction_applied"] = True
                b["correction_field"] = field
                hit = True
        if hit:
            applied += 1
        out.append(b)
    return {"bars": out, "bars_corrected": applied,
            "conflicting_cells_skipped": sorted(
                f"{s}|{d}|{f}" for s, d, f in conflicts),
            "label": "research_replay_corrections_unadmitted",
            "admitted_records": 0}
