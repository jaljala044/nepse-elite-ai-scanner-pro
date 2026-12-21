#!/usr/bin/env python3
"""Merge prior-period fundamental sources with conflict quarantine
(V77, extended for V79-V87).

Inputs are ``prior_fundamentals`` JSONL files from different sources
(ShareSansar announcement titles, P158 text-PDF extractions, P158 OCR
extractions). Records are keyed by (symbol, quarter, fiscal-year
span).

Conflict rules (all comparisons in Decimal, never float):

* Different ``figures_basis`` or known-but-different
  ``statement_basis`` (consolidated vs standalone) for the same
  period -> quarantine: the values are not comparable.
* ``net_profit`` values differing by more than the SUM of the two
  candidates' declared precision bounds -> quarantine. Announcement
  titles declare ``precision_bound_000`` (half of the last stated
  digit converted to Rs. '000); statement extractions are exact
  (bound 0). Two rounded titles can legitimately differ by up to
  bound_a + bound_b without constituting a conflict.
* Sign disagreement is always a conflict regardless of magnitude.

When candidates agree, evidence-quality precedence decides which
record survives: official filing text extraction > announcement
title > OCR recovery. All candidate values are recorded under
``prior_candidates`` for audit.
"""
from __future__ import annotations

import argparse
import json
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

PERIOD_RE = re.compile(
    r"(\d+)(?:st|nd|rd|th)\s+Quarter\s+(\d+)/(\d+)", re.I)
# Evidence-quality precedence: official filing PDF text beats a
# third-party republisher title, which beats OCR-derived values.
SOURCE_RANK = {
    "nepse-p158-filing-pdf": 0,
    "sharesansar-announcement-title": 1,
    "p158-ocr": 2,
}
_EPS = Decimal("0.000001")


def period_key(p: dict) -> tuple | None:
    per = p.get("reporting_period") or p.get("reporting_period_label")
    m = PERIOD_RE.search(str(per or ""))
    if not m:
        return None
    return (p.get("symbol"), int(m.group(1)),
            int(m.group(2)), int(m.group(3)))


def _dec(v) -> Decimal | None:
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return None
    try:
        d = Decimal(str(v))
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def _availability_utc(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None or dt.utcoffset() is None:
        return None
    return dt.astimezone(timezone.utc)


def np_value(p: dict) -> Decimal | None:
    cm = p.get("canonical_metrics") or {}
    return _dec(cm.get("net_profit"))


def precision_bound(p: dict) -> Decimal:
    """Declared rounding bound of the net_profit figure, in the
    record's own unit ('000). Exact sources -> 0."""
    prov = ((p.get("metric_provenance") or {})
            .get("net_profit") or {})
    b = _dec(prov.get("precision_bound_000"))
    return b if b is not None and b >= 0 else Decimal(0)


def basis_compatible(cands: list[dict]) -> tuple[bool, str | None]:
    """Same-period figures must share figures_basis and, when both
    declare a statement basis, the same statement basis."""
    fb = {c.get("figures_basis") for c in cands}
    if len(fb - {None}) > 1:
        return False, "mixed_figures_basis"
    sb = {c.get("statement_basis") for c in cands
          if c.get("statement_basis") not in (None, "unspecified")}
    if len(sb) > 1:
        return False, "mixed_statement_basis"
    return True, None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--inputs", nargs="+", required=True,
                    help="prior JSONL files")
    ap.add_argument("--out", required=True)
    ap.add_argument("--conflicts", required=True)
    ap.add_argument("--summary", required=True)
    args = ap.parse_args()

    groups: dict[tuple, list[dict]] = {}
    for f in args.inputs:
        for line in Path(f).read_text().splitlines():
            if not line.strip():
                continue
            p = json.loads(line)
            k = period_key(p)
            if k:
                groups.setdefault(k, []).append(p)

    merged, conflicts = [], []
    for k, cands in groups.items():
        ok, why = basis_compatible(cands)
        if not ok:
            conflicts.append({
                "symbol": k[0],
                "reporting_period":
                    cands[0].get("reporting_period"),
                "reason": why,
                "candidates": [{
                    "source": c.get("source"),
                    "net_profit": str(np_value(c)),
                    "unit": c.get("unit"),
                    "statement_basis": c.get("statement_basis"),
                    "figures_basis": c.get("figures_basis"),
                    "publication_dates":
                        c.get("publication_dates"),
                    "capture_id": c.get("capture_id"),
                } for c in cands]})
            continue
        vals = [(np_value(c), precision_bound(c), c)
                for c in cands]
        vals = [t for t in vals if t[0] is not None]
        divergent = False
        if vals:
            # conflict iff any pair differs by more than the sum of
            # their declared rounding bounds (sign flips always
            # conflict because bounds are non-negative).
            for i in range(len(vals)):
                for j in range(i + 1, len(vals)):
                    a, ba, _ = vals[i]
                    b, bb, _ = vals[j]
                    if (a < 0) != (b < 0) and a != b:
                        divergent = True
                        break
                    if abs(a - b) > ba + bb + _EPS:
                        divergent = True
                        break
                if divergent:
                    break
        if divergent:
            conflicts.append({
                "symbol": k[0],
                "reporting_period":
                    cands[0].get("reporting_period"),
                "reason": "conflicting_same_period_values",
                "tolerance": "precision_bound_sum",
                "candidates": [{
                    "source": c.get("source"),
                    "net_profit": str(np_value(c)),
                    "precision_bound_000": str(precision_bound(c)),
                    "unit": c.get("unit"),
                    "statement_basis": c.get("statement_basis"),
                    "figures_basis": c.get("figures_basis"),
                    "publication_dates":
                        c.get("publication_dates"),
                    "capture_id": c.get("capture_id"),
                } for c in cands]})
            continue
        # agree within precision -> highest-quality source wins
        best = min(cands, key=lambda c: SOURCE_RANK.get(
            c.get("source", ""), 9))
        best = dict(best)
        best["prior_candidates"] = [{
            "source": c.get("source"),
            "net_profit": str(np_value(c)),
            "publication_dates": c.get("publication_dates"),
            "capture_id": c.get("capture_id"),
        } for c in cands]
        # Per-metric union: candidates that agree on net_profit within
        # precision may still carry additional verified metrics (EPS,
        # operating income, equity...). Adopt each extra metric from
        # the highest-ranked candidate that provides it, but only when
        # every provider agrees on the value AND shares the winner's
        # normalized unit — otherwise the metric is dropped and
        # recorded, never silently mixed.
        cm = dict(best.get("canonical_metrics") or {})
        prov = dict(best.get("metric_provenance") or {})
        metric_sources = {k: best.get("source") for k in cm}
        dropped = []
        all_keys = sorted({
            k for c in cands
            for k in (c.get("canonical_metrics") or {})
            if k != "net_profit"})
        for mk in all_keys:
            providers = []
            for c in sorted(cands, key=lambda c: SOURCE_RANK.get(
                    c.get("source", ""), 9)):
                v = (c.get("canonical_metrics") or {}).get(mk)
                if not isinstance(v, (int, float)) \
                        or isinstance(v, bool):
                    continue
                # Values have already been normalized to the declared
                # canonical unit. The original conversion factor is lineage,
                # not a reason to reject otherwise comparable values.
                if c.get("unit") != best.get("unit"):
                    continue  # unit-incomparable: cannot merge
                providers.append((c, _dec(v)))
            if not providers:
                continue
            vals = {d for _, d in providers if d is not None}
            if len(vals) != 1:
                dropped.append({"metric": mk,
                                "reason": "conflicting_metric_values",
                                "values": sorted(str(v) for v in vals)})
                cm.pop(mk, None)
                prov.pop(mk, None)
                metric_sources.pop(mk, None)
                continue
            if mk in cm:
                continue  # winner already carries the agreed value
            top = providers[0][0]
            donor_available = (top.get("available_at") or top.get("fetched_at"))
            donor_utc = _availability_utc(donor_available)
            if donor_utc is None:
                dropped.append({"metric": mk,
                                "reason": "donor_availability_unknown_or_malformed"})
                cm.pop(mk, None)
                prov.pop(mk, None)
                metric_sources.pop(mk, None)
                continue
            cm[mk] = (top.get("canonical_metrics") or {})[mk]
            tp = (top.get("metric_provenance") or {}).get(mk)
            if tp:
                prov[mk] = dict(tp)
                prov[mk]["available_at"] = donor_utc.isoformat()
                prov[mk]["source_sha256"] = top.get("source_sha256")
                prov[mk]["payload_path"] = top.get("payload_path")
            metric_sources[mk] = top.get("source")
            # Record the exact donor artifact and conservatively advance
            # record-level availability so downstream PIT consumers cannot
            # use this metric before its donor was fetched.
            artifacts = best.setdefault("canonical_metrics_artifacts", {})
            artifacts[mk] = {
                "source": top.get("source"),
                "source_sha256": top.get("source_sha256"),
                "payload_path": top.get("payload_path"),
                "capture_id": top.get("capture_id"),
                "available_at": donor_available,
            }
            prior_available = best.get("available_at") or best.get("fetched_at")
            prior_utc = _availability_utc(prior_available)
            if prior_utc is None or donor_utc > prior_utc:
                best["available_at"] = donor_utc.isoformat()
                best["fetched_at"] = donor_utc.isoformat()
        if dropped:
            best["dropped_conflicting_metrics"] = dropped
        if metric_sources:
            best["canonical_metrics_sources"] = metric_sources
        best["canonical_metrics"] = cm
        best["metric_provenance"] = prov
        merged.append(best)

    for path, rows in ((args.out, merged), (args.conflicts, conflicts)):
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w") as fh:
            for r in rows:
                fh.write(json.dumps(r) + "\n")
    summary = {"merged_priors": len(merged),
               "quarantined_conflicts": len(conflicts),
               "symbols": len({p["symbol"] for p in merged}),
               "output": args.out, "conflicts_output": args.conflicts}
    Path(args.summary).write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
