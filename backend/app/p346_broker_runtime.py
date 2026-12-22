"""P346 broker windows: byte-pinned, descriptive execution-channel data.

The full per-symbol archive is not bundled. No ownership inference, no
certified broker identity, no scanner footprint score or recommendation.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from collections import Counter
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "data/reference/broker-p346"
SOURCE_COMMIT = "f3ef4208f2bc63b28dc9ddab003671373ffc6d98"
WINDOWS = ("1D", "1W", "1M", "3M", "6M", "1Y", "2Y")
PINS = {
    "p346_broker_window_exact_2026-12-04.csv": "9213d5849c4924c111fec675fe2b16bd3e0040dfaf2a4b57455999997ea728dc",
    "p346_restricted_window_matrix_2026-12-04.json": "e65602757bd42f396cec65ea6439f2481e1112a2f6d64114a3e95b3fa1a33c16",
    "p346_window_validation_2026-12-04.json": "a8cf2f738f457401be444ec24ace624f5aaa09a0eae775ba23e2e2453c1b22cf"
}
ALLOWED = {"COMPLETE", "MISSING_SOURCE_SESSIONS", "PARTIAL_BROKER_INACTIVE",
           "NO_BROKER_ACTIVITY"}


def _read(name):
    raw = (ROOT / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != PINS[name]:
        raise ValueError("broker_payload_sha256_mismatch")
    return raw


def _num(value):
    d = Decimal(value)
    if not d.is_finite():
        raise ValueError("broker_nonfinite_value")
    return d


def _dates(value):
    ds = value.split("|") if value else []
    if len(ds) != len(set(ds)) or any(date.fromisoformat(d).isoformat() != d for d in ds):
        raise ValueError("broker_date_list_invalid")
    return ds


def window_report(window="1M"):
    """Cached wrapper: key binds pin digests and stat signatures of all
    three payloads, so any change misses and re-verifies. Failures are
    never cached; concurrent identical calls coalesce."""
    from . import runtime_cache as rc
    key = ("p346", SOURCE_COMMIT, window,
           tuple(sorted(PINS.items())), rc.tree_signature(ROOT))
    return rc.get_or_compute(key, lambda: _window_report_uncached(window))


def _window_report_uncached(window="1M"):
    base = {"status": "UNAVAILABLE", "window": window, "rows": [],
            "production_eligible": False, "signals_enabled": False,
            "footprint_score": None, "footprint_reason": "insufficient_identity_coverage",
            "research_only": True, "admitted_records": 0}
    if window not in WINDOWS:
        return {**base, "reason": "unsupported_window"}
    try:
        matrix = json.loads(_read("p346_restricted_window_matrix_2026-12-04.json"))
        validation = json.loads(_read("p346_window_validation_2026-12-04.json"))
        raw = _read("p346_broker_window_exact_2026-12-04.csv")
        if (matrix["methodology_version"] != "p346-v1"
                or validation["methodology_version"] != "p346-v1"
                or validation["admitted_records"] != 0
                or validation["production_activation"] is not False
                or validation["anchor_date"] != matrix["anchor_date"]):
            raise ValueError("broker_metadata_mismatch")
        anchor = matrix["anchor_date"]
        if date.fromisoformat(anchor) > date.today():
            raise ValueError("broker_future_anchor")
        rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline="")))
        if len(rows) != validation["brokers"] or len(rows) != validation["window_rows"]:
            raise ValueError("broker_population_mismatch")
        seen, counts = set(), Counter()
        totals = {w: {"net": Decimal(0), "participation": Decimal(0)} for w in WINDOWS}
        output = []
        for row in rows:
            code = row["broker_code"]
            if (not code.isdigit() or code in seen
                    or row["identity_status"] != "UNVERIFIED_CODE_ONLY"
                    or row["admitted_records"] != "0"
                    or row["anchor_date"] != anchor
                    or row["methodology_version"] != "p346-v1"
                    or row["arithmetic"] != "EXACT_INTEGER_MICRO"):
                raise ValueError("broker_identity_or_methodology_mismatch")
            seen.add(code)
            for w in WINDOWS:
                meta = matrix["windows"][w]
                net, gross, part = (_num(row[w+"_"+k]) for k in
                                     ("net_turnover", "turnover", "combined_participation_pct"))
                expected, active, missing = (int(row[w+"_"+k]) for k in
                                             ("sessions_expected", "active_days", "sessions_missing"))
                restricted = _dates(row[w+"_missing_source_dates"])
                inactive = _dates(row[w+"_broker_inactive_dates"])
                completeness = row[w+"_completeness"]
                if (gross < 0 or abs(net) > gross or not 0 <= part <= 100
                        or expected != meta["expected_sessions"]
                        or not 0 <= active <= expected or active + missing != expected
                        or missing < len(restricted) + len(inactive)
                        or set(restricted) != set(meta["unresolved_missing_dates_in_window"])
                        or set(restricted) & set(inactive)
                        or completeness not in ALLOWED):
                    raise ValueError("broker_window_reconciliation_failed")
                # Producer truncates the inactive-date display to 50. The
                # aggregate missing-session count remains authoritative.
                truncated = missing > len(restricted) + len(inactive)
                if truncated and len(inactive) != 50:
                    raise ValueError("broker_missing_dates_unexplained")
                if restricted and completeness != "MISSING_SOURCE_SESSIONS":
                    raise ValueError("broker_restriction_not_propagated")
                if not restricted:
                    expected_state = ("NO_BROKER_ACTIVITY" if active == 0 else
                                      "PARTIAL_BROKER_INACTIVE" if missing else "COMPLETE")
                    if completeness != expected_state:
                        raise ValueError("broker_completeness_mismatch")
                counts[completeness] += 1
                totals[w]["net"] += net
                totals[w]["participation"] += part
                if w == window:
                    output.append({"broker_code": code,
                                   "identity_status": row["identity_status"],
                                   "net_turnover": str(net), "gross_turnover": str(gross),
                                   "participation_pct": str(part), "expected_sessions": expected,
                                   "active_days": active, "missing_sessions": missing,
                                   "missing_source_dates": restricted,
                                   "broker_inactive_dates_sample": inactive,
                                   "inactive_dates_truncated": truncated,
                                   "completeness": completeness,
                                   "footprint_score": None})
        if dict(counts) != validation["completeness_counts"]:
            raise ValueError("broker_completeness_total_mismatch")
        if any(v["net"] != 0 for v in totals.values()):
            raise ValueError("broker_net_turnover_does_not_balance")
        output.sort(key=lambda r: (-Decimal(r["net_turnover"]), r["broker_code"]))
        return {**base, "status": "RESEARCH_ONLY", "anchor_date": anchor,
                "methodology": "p346-v1", "source_commit": SOURCE_COMMIT,
                "source_sha256": PINS, "broker_count": len(output),
                "rows": output, "windows": list(WINDOWS),
                "window_restrictions": matrix["windows"][window],
                "net_turnover_reconciled": True,
                "participation_total_pct": str(totals[window]["participation"]),
                "coverage_note": "Participation totals are not normalized to 100%; missing source sessions and incomplete coverage are preserved.",
                "limitations": ["Historical descriptive broker-channel activity only.",
                                "All broker identities unverified; score withheld.",
                                "The full per-symbol archive is not bundled; this is a market-wide window, not a company-level footprint.",
                                "Dual-source equivalence is not exchange-certified completeness."]}
    except (OSError, ValueError, TypeError, KeyError, InvalidOperation, csv.Error) as exc:
        return {**base, "reason": "broker_artifact_rejected:" + type(exc).__name__}
