"""P346 broker API read-model — descriptive, research-only.

Read-model over the byte-pinned p346 window artifacts plus the signed
canonical bundle's ``broker_aggregates`` dataset when a successor
generation admits it. No competing broker engine: every number is
re-derived from the pinned CSV/matrix and re-validated against the same
rules as ``p346_broker_runtime.window_report``.

Hard rules (inherited from the frozen p346 methodology):
- ``footprint_score`` is always ``None`` — broker codes are
  UNVERIFIED_CODE_ONLY; no ownership or manipulation claims.
- Missing/restricted source sessions are reported, never zero-filled.
- ``admitted_records`` stays 0; nothing here is production eligible.
"""
from __future__ import annotations

import csv
import io
import json
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import canonical_runtime
from . import p346_broker_runtime as p346

WINDOWS = p346.WINDOWS
MANIFEST_PATH = (Path(__file__).resolve().parents[2]
                 / "data/reference/nepse_active_equity_manifest_2026-11-26.csv")

BASE = {"research_only": True, "production_eligible": False,
        "signals_enabled": False, "footprint_score": None,
        "footprint_reason": "insufficient_identity_coverage",
        "admitted_records": 0, "certified": False,
        "data_class": "broker_historical_descriptive"}

_artifact_cache: dict | None = None
_security_map_cache: dict | None = None


def _unavailable(window, reason, **extra):
    return {**BASE, "status": "UNAVAILABLE", "window": window,
            "reason": reason, "rows": [], **extra}


def _num(value):
    d = Decimal(str(value))
    if not d.is_finite():
        raise ValueError("broker_nonfinite_value")
    return d


def _dec_str(d):
    """Plain decimal string without exponent or trailing zeros."""
    return format(d.normalize(), "f")


def _artifacts():
    """Parse + re-validate the pinned p346 payloads once per process."""
    global _artifact_cache
    if _artifact_cache is not None:
        return _artifact_cache
    matrix = json.loads(p346._read(
        "p346_restricted_window_matrix_2026-12-04.json"))
    validation = json.loads(p346._read(
        "p346_window_validation_2026-12-04.json"))
    raw = p346._read("p346_broker_window_exact_2026-12-04.csv")
    if (matrix["methodology_version"] != "p346-v1"
            or validation["methodology_version"] != "p346-v1"
            or validation["admitted_records"] != 0
            or validation["production_activation"] is not False
            or validation["anchor_date"] != matrix["anchor_date"]):
        raise ValueError("broker_metadata_mismatch")
    anchor = matrix["anchor_date"]
    if date.fromisoformat(anchor) > date.today():
        raise ValueError("broker_future_anchor")
    rows = list(csv.DictReader(
        io.StringIO(raw.decode("utf-8-sig"), newline="")))
    if len(rows) != validation["brokers"]:
        raise ValueError("broker_population_mismatch")
    _artifact_cache = {"matrix": matrix, "validation": validation,
                       "rows": rows, "anchor": anchor}
    return _artifact_cache


def _window_rows(window):
    """Extract and re-validate one window's fields for every broker."""
    if window not in WINDOWS:
        raise ValueError("unsupported_window")
    art = _artifacts()
    meta = art["matrix"]["windows"][window]
    out = []
    for row in art["rows"]:
        code = row["broker_code"]
        if (not code.isdigit()
                or row["identity_status"] != "UNVERIFIED_CODE_ONLY"
                or row["admitted_records"] != "0"
                or row["anchor_date"] != art["anchor"]
                or row["methodology_version"] != "p346-v1"
                or row["arithmetic"] != "EXACT_INTEGER_MICRO"):
            raise ValueError("broker_identity_or_methodology_mismatch")
        net = _num(row[window + "_net_turnover"])
        gross = _num(row[window + "_turnover"])
        part = _num(row[window + "_combined_participation_pct"])
        expected = int(row[window + "_sessions_expected"])
        active = int(row[window + "_active_days"])
        missing = int(row[window + "_sessions_missing"])
        restricted = p346._dates(row[window + "_missing_source_dates"])
        completeness = row[window + "_completeness"]
        if (gross < 0 or abs(net) > gross or not 0 <= part <= 100
                or expected != meta["expected_sessions"]
                or not 0 <= active <= expected or active + missing != expected
                or missing < len(restricted)
                or set(restricted) != set(
                    meta["unresolved_missing_dates_in_window"])
                or completeness not in p346.ALLOWED):
            raise ValueError("broker_window_reconciliation_failed")
        out.append({
            "broker_code": code,
            "net_turnover": net, "gross_turnover": gross,
            "participation_pct": part,
            "expected_sessions": expected, "active_days": active,
            "missing_sessions": missing,
            "missing_source_dates": restricted,
            "completeness": completeness,
            "flow_label": ("net_accumulation" if net > 0 else
                           "net_distribution" if net < 0 else "balanced"),
        })
    return art, meta, out


def _coverage(meta, rows):
    counts = Counter(r["completeness"] for r in rows)
    return {
        "expected_sessions": meta["expected_sessions"],
        "window_span_days": meta["window_span_days"],
        "unresolved_missing_count": meta["unresolved_missing_count"],
        "unresolved_missing_dates_in_window":
            meta["unresolved_missing_dates_in_window"],
        "partial_rebuilt_count": meta["partial_rebuilt_count"],
        "partial_rebuilt_dates_in_window":
            meta["partial_rebuilt_dates_in_window"],
        "broker_completeness_counts": dict(counts),
        "propagates_as": meta["propagates_as"],
    }


def _concentration(rows, gross_key="gross_turnover"):
    total = sum(r[gross_key] for r in rows)
    if total <= 0:
        return {"basis": "share_of_summed_broker_gross_turnover",
                "total_gross_turnover": "0", "top5_pct": None,
                "top10_pct": None, "top25_pct": None,
                "note": "no qualified turnover in window"}
    ordered = sorted(rows, key=lambda r: -r[gross_key])

    def share(n):
        return str(sum(r[gross_key] for r in ordered[:n]) / total * 100)

    return {"basis": "share_of_summed_broker_gross_turnover",
            "total_gross_turnover": _dec_str(total),
            "top5_pct": share(5), "top10_pct": share(10),
            "top25_pct": share(25),
            "note": ("Each broker row counts both execution sides; "
                     "shares are descriptive concentration of channel "
                     "turnover, not market share or ownership.")}


def _rank(rows, sign, limit):
    picked = [r for r in rows
              if (r["net_turnover"] > 0) == (sign > 0)
              and r["net_turnover"] != 0]
    picked.sort(key=lambda r: (sign * r["net_turnover"], r["broker_code"]),
                reverse=True)
    return [{"broker_code": r["broker_code"],
             "net_turnover": _dec_str(r["net_turnover"]),
             "gross_turnover": _dec_str(r["gross_turnover"]),
             "participation_pct": _dec_str(r["participation_pct"]),
             "active_days": r["active_days"],
             "expected_sessions": r["expected_sessions"],
             "missing_sessions": r["missing_sessions"],
             "missing_source_dates": r["missing_source_dates"],
             "completeness": r["completeness"],
             "flow_label": r["flow_label"]}
            for r in picked[:limit]]


def overview(window="1M", limit=25):
    """Market-wide broker overview for one rolling window."""
    if window not in WINDOWS:
        return _unavailable(window, "unsupported_window")
    try:
        art, meta, rows = _window_rows(window)
    except (OSError, ValueError, TypeError, KeyError,
            InvalidOperation, csv.Error) as exc:
        return _unavailable(window, "broker_artifact_rejected:"
                            + type(exc).__name__)
    total_gross = sum(r["gross_turnover"] for r in rows)
    total_part = sum(r["participation_pct"] for r in rows)
    net_sum = sum(r["net_turnover"] for r in rows)
    labels = Counter(r["flow_label"] for r in rows)
    return {
        **BASE, "status": "RESEARCH_ONLY", "window": window,
        "anchor_date": art["anchor"],
        "methodology": "p346-v1",
        "source_commit": p346.SOURCE_COMMIT,
        "source_sha256": p346.PINS,
        "broker_count": len(rows),
        "windows": list(WINDOWS),
        "totals": {
            "gross_turnover_both_sides": _dec_str(total_gross),
            "net_turnover_sum": _dec_str(net_sum),
            "net_turnover_reconciled": net_sum == 0,
            "participation_pct_total": str(total_part),
            "participation_note": art["validation"].get(
                "participation_note",
                "Participation totals are not normalized to 100%."),
        },
        "concentration": _concentration(rows),
        "flow_labels": {"counts": dict(labels),
                        "note": ("Descriptive sign of net channel "
                                 "turnover only — not accumulation or "
                                 "distribution evidence of intent.")},
        "top_buyers": _rank(rows, +1, limit),
        "top_sellers": _rank(rows, -1, limit),
        "evidence_coverage": _coverage(meta, rows),
        "window_restrictions": meta,
        "global_restrictions": {
            "unresolved_restricted_dates":
                art["matrix"]["unresolved_restricted_dates"],
            "partial_rebuilt_dates":
                art["matrix"]["partial_rebuilt_dates"],
        },
        "limitations": [
            "Market-wide historical windows only; not company-level "
            "footprint (per-symbol archive is not bundled).",
            "All broker identities unverified; footprint_score is null.",
            "Missing source sessions propagate as missing, never zero.",
            "Dual-source equivalence is not exchange-certified "
            "completeness.",
        ],
    }


def flows(window="1M", limit=25):
    """Top net buyers and sellers for one window."""
    if window not in WINDOWS:
        return _unavailable(window, "unsupported_window")
    try:
        art, meta, rows = _window_rows(window)
    except (OSError, ValueError, TypeError, KeyError,
            InvalidOperation, csv.Error) as exc:
        return _unavailable(window, "broker_artifact_rejected:"
                            + type(exc).__name__)
    return {
        **BASE, "status": "RESEARCH_ONLY", "window": window,
        "anchor_date": art["anchor"], "methodology": "p346-v1",
        "source_commit": p346.SOURCE_COMMIT, "source_sha256": p346.PINS,
        "top_buyers": _rank(rows, +1, limit),
        "top_sellers": _rank(rows, -1, limit),
        "evidence_coverage": _coverage(meta, rows),
        "window_restrictions": meta,
    }


def _security_map():
    global _security_map_cache
    if _security_map_cache is not None:
        return _security_map_cache
    mapping = {}
    try:
        with MANIFEST_PATH.open(newline="", encoding="utf-8-sig") as fh:
            for r in csv.DictReader(fh):
                sym = str(r.get("symbol", "")).strip().upper()
                sid = str(r.get("security_id", "")).strip()
                if sym and sid:
                    mapping[sym] = sid
    except (OSError, ValueError, KeyError, csv.Error):
        mapping = {}
    _security_map_cache = mapping
    return mapping


_BROKER_SCHEMA_FIELDS = {
    "security_id", "broker_id", "window_type", "window_start_date",
    "window_end_date", "buy_quantity", "sell_quantity", "buy_amount",
    "sell_amount", "net_quantity", "net_amount", "transaction_count",
    "participation_ratio", "generation_id", "schema_version",
    "source_provenance", "created_at_utc", "eligibility_status",
}
_BROKER_NUMERIC = ("buy_quantity", "sell_quantity", "buy_amount",
                   "sell_amount", "net_quantity", "net_amount",
                   "transaction_count", "participation_ratio")


def symbol_report(symbol, window="1M"):
    """Symbol-level broker aggregates from the admitted generation.

    Consumes the signed bundle's ``broker_aggregates`` dataset through
    the same verified-payload path as canonical history. BLOCKED or
    undeclared states return UNAVAILABLE — never estimated."""
    out = {**BASE, "status": "UNAVAILABLE", "window": window,
           "symbol": str(symbol or "").upper(), "rows": [],
           "generation_id": None}
    if window not in WINDOWS:
        return {**out, "reason": "unsupported_window"}
    sym = out["symbol"]
    if not sym:
        return {**out, "reason": "symbol_required"}
    sid = _security_map().get(sym)
    if sid is None:
        return {**out, "reason": "security_identity_unmapped"}
    try:
        ctx = canonical_runtime._context()
    except Exception as exc:  # noqa: BLE001 - fail closed
        return {**out, "reason": "canonical_bundle_unavailable:"
                + type(exc).__name__}
    root, mp, raw, doc, entries = ctx
    state = doc.get("dataset_admission_states", {}).get(
        "broker_aggregates")
    if state not in ("RESEARCH_ONLY", "REFERENCE_BOUND"):
        return {**out, "reason": f"broker_aggregates_{(state or 'UNDECLARED').lower()}",
                "dataset_admission_state": state,
                "bundle_id": doc.get("bundle_id")}
    rel = "datasets/broker_aggregates/broker_aggregates.csv"
    if rel not in entries:
        return {**out, "reason": "broker_aggregates_payload_not_declared",
                "dataset_admission_state": state,
                "bundle_id": doc.get("bundle_id")}
    try:
        _, payload = canonical_runtime._payload(ctx, rel)
    except canonical_runtime.RuntimeBlocked as exc:
        return {**out, "reason": "broker_aggregates_payload_rejected:"
                + str(exc)}
    try:
        reader = csv.DictReader(io.StringIO(
            payload.decode("utf-8-sig"), newline=""))
        fields = set(reader.fieldnames or [])
        if not _BROKER_SCHEMA_FIELDS <= fields:
            return {**out, "reason": "broker_aggregates_schema_invalid",
                    "dataset_admission_state": state}
        rows = []
        seen = set()
        for r in reader:
            if str(r.get("security_id", "")).strip() != sid:
                continue
            if str(r.get("window_type", "")).strip() != window:
                continue
            key = (sid, str(r.get("broker_id", "")).strip(), window)
            if key in seen:
                return {**out,
                        "reason": "broker_aggregates_duplicate_key"}
            seen.add(key)
            vals = {}
            bad = False
            for f in _BROKER_NUMERIC:
                try:
                    d = Decimal(str(r[f]))
                except (InvalidOperation, TypeError, ValueError):
                    bad = True
                    break
                if not d.is_finite() or d < 0:
                    bad = True
                    break
                vals[f] = str(d)
            if bad:
                continue
            # cross-check net = buy - sell on amounts and quantities
            if (Decimal(vals["buy_amount"]) - Decimal(vals["sell_amount"])
                    != Decimal(vals["net_amount"])):
                return {**out,
                        "reason": "broker_aggregates_net_mismatch"}
            rows.append({
                "broker_id": str(r["broker_id"]).strip(),
                "window_type": window,
                "window_start_date": r["window_start_date"],
                "window_end_date": r["window_end_date"],
                **vals,
                "flow_label": ("net_accumulation"
                               if Decimal(vals["net_amount"]) > 0 else
                               "net_distribution"
                               if Decimal(vals["net_amount"]) < 0 else
                               "balanced"),
                "generation_id": r.get("generation_id"),
                "schema_version": r.get("schema_version"),
                "eligibility_status": r.get("eligibility_status"),
                "footprint_score": None,
            })
        rows.sort(key=lambda r: (r["broker_id"]))
        return {**out, "status": "RESEARCH_ONLY" if rows else "UNAVAILABLE",
                "bundle_id": doc.get("bundle_id"),
                "dataset_admission_state": state,
                "rows": rows,
                "row_count": len(rows),
                "security_id": sid,
                "reasons": [] if rows else ["no_broker_aggregate_rows"],
                "note": ("Per-security broker-channel aggregates from "
                         "the admitted generation; descriptive only, "
                         "broker identity unverified, score withheld.")}
    except (OSError, ValueError, TypeError, KeyError,
            InvalidOperation, csv.Error) as exc:
        return {**out, "reason": "broker_aggregates_parse_failed:"
                + type(exc).__name__}
