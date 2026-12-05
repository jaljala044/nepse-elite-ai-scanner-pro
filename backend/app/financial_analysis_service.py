"""Read-only financial analysis composition service (Agent 2, T05).

Composes the manifest-bound, point-in-time
``FinancialDataService`` into the financial research views required by
the application contract:

- ``company_summary``     latest fundamentals + valuation snapshot
- ``history``             all PIT records for a symbol, both types
- ``comparison``          latest vs prior comparable period
- ``growth_metrics``      evidence-supported growth only
- ``profitability``       ROE/ROA/margins where inputs exist
- ``valuation``           computed multiples + unavailable reasons
- ``leverage``            debt/equity ratios where inputs exist
- ``sector_fundamentals`` sector label + sector-appropriate income
                          metric (never substituted across sectors)
- ``period_coverage``     distinct reporting periods served
- ``evidence_drilldown``  full record + provenance + quarantine
- ``restricted``          restricted/quarantined observations

Hard rules (unchanged): every view is PIT-filtered by the service
(``available_at <= as_of``), manifest-verified per call, read-only,
``research_only=true`` / ``production_eligible=false``. Missing or
unsupported inputs return ``{"status": "unavailable", "reason": ...}``
— never zero, never guessed, never neutral-filled.
"""
from __future__ import annotations

import re
from typing import Any

from .financial_data_service import (
    FinancialDataService, FinancialDataServiceError, resolve_store_path)

SUPPORTED_VIEWS = frozenset({
    "company_summary", "history", "comparison", "growth_metrics",
    "profitability", "valuation", "leverage", "sector_fundamentals",
    "period_coverage", "evidence_drilldown", "restricted",
})

_PERIOD_RE = re.compile(r"^Q([1-4]) (\d{4})/(\d{2})$")


def _unavailable(reason: str) -> dict[str, Any]:
    return {"status": "unavailable", "reason": reason}


def _parse_period(label: Any) -> tuple[int, int] | None:
    """'Q1 2083/84' -> (quarter=1, fiscal_year=2083)."""
    m = _PERIOD_RE.match(str(label or ""))
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def _period_sort_key(label: Any) -> tuple[int, int] | None:
    p = _parse_period(label)
    return (p[1], p[0]) if p else None


def _records_by_type(svc_result: dict, rtype: str) -> list[dict]:
    return [r for r in svc_result["records"]
            if r["record_type"] == rtype]


def _obs_view(rec: dict | None) -> dict[str, Any]:
    if rec is None:
        return _unavailable("no_fundamental_observation")
    p = rec.get("payload") or {}
    return {
        "status": "ok",
        "symbol": p.get("symbol") or rec.get("symbol"),
        "reporting_period": p.get("reporting_period"),
        "reporting_period_label": p.get("reporting_period_label"),
        "metrics": p.get("metrics") or {},
        "published_dates": p.get("published_dates") or [],
        "available_at": rec.get("available_at"),
        "quarantined_metrics": p.get("quarantined_metrics") or {},
        "sector": p.get("sector"),
        "statement_basis": p.get("statement_basis"),
        "figures_basis": p.get("figures_basis"),
        "record_id": rec.get("record_id"),
    }


def _val_view(rec: dict | None) -> dict[str, Any]:
    if rec is None:
        return _unavailable("no_valuation_record")
    p = rec.get("payload") or {}
    vd = p.get("valuation_detail") or {}
    return {
        "status": "ok",
        "symbol": p.get("symbol"),
        "reporting_period": p.get("reporting_period"),
        "metrics": p.get("metrics") or {},
        "unavailable": vd.get("unavailable") or p.get("unavailable") or {},
        "valuation_status": p.get("status"),
        "basis": vd.get("basis"),
        "record_id": rec.get("record_id"),
        "available_at": rec.get("available_at"),
    }


def _latest(records: list[dict]) -> dict | None:
    best = None
    for r in records:
        key = (_period_sort_key(
            (r.get("payload") or {}).get("reporting_period")) or (0, 0),
            str(r.get("available_at") or ""))
        if best is None or key > best[0]:
            best = (key, r)
    return best[1] if best else None


def _growth(cur: dict | None, prior: dict | None,
            metric: str) -> dict[str, Any]:
    """YoY growth between two observations of the same metric.

    Comparable only when both periods parse, share the same quarter
    index, differ by exactly one fiscal year, and carry the same
    unit/basis hints. Otherwise unavailable with a reason — never a
    number across incomparable periods.
    """
    if cur is None or prior is None:
        return _unavailable("prior_period_unavailable")
    cp = _parse_period((cur.get("payload") or {})
                       .get("reporting_period"))
    pp = _parse_period((prior.get("payload") or {})
                       .get("reporting_period"))
    if cp is None or pp is None:
        return _unavailable("period_unparseable")
    if cp[0] != pp[0]:
        return _unavailable("period_incomparable")
    if cp[1] - pp[1] != 1:
        return _unavailable("prior_period_unavailable")
    cm = (cur.get("payload") or {}).get("metrics") or {}
    pm = (prior.get("payload") or {}).get("metrics") or {}
    # operating income may appear under either canonical key
    if metric == "total_operating_income":
        for alt in ("operating_income",):
            if not isinstance(cm.get(metric), (int, float)) and \
                    isinstance(cm.get(alt), (int, float)):
                cm = {**cm, metric: cm[alt]}
            if not isinstance(pm.get(metric), (int, float)) and \
                    isinstance(pm.get(alt), (int, float)):
                pm = {**pm, metric: pm[alt]}
    cv, pv = cm.get(metric), pm.get(metric)
    if not isinstance(cv, (int, float)) or \
            not isinstance(pv, (int, float)) or pv == 0:
        return _unavailable(f"{metric}_unavailable")
    if (cur.get("payload") or {}).get("unit") != \
            (prior.get("payload") or {}).get("unit"):
        return _unavailable("unit_mismatch")
    if ((cur.get("payload") or {}).get("statement_basis") and
            (prior.get("payload") or {}).get("statement_basis") and
            (cur["payload"]["statement_basis"] !=
             prior["payload"]["statement_basis"])):
        return _unavailable("basis_incomparable")
    return {"status": "ok", "metric": metric,
            "current": cv, "prior": pv,
            "growth": (cv - pv) / abs(pv),
            "current_period": (cur.get("payload") or {})
            .get("reporting_period"),
            "prior_period": (prior.get("payload") or {})
            .get("reporting_period")}


def _prior_year_obs(obs: list[dict], cur: dict) -> dict | None:
    """Same quarter index, exactly one FY earlier — PIT already applied."""
    cp = _parse_period((cur.get("payload") or {})
                       .get("reporting_period"))
    if cp is None:
        return None
    best = None
    for r in obs:
        if r is cur:
            continue
        pp = _parse_period((r.get("payload") or {})
                           .get("reporting_period"))
        if pp and pp[0] == cp[0] and cp[1] - pp[1] == 1:
            key = (_period_sort_key(
                (r.get("payload") or {}).get("reporting_period")) or (0, 0),
                str(r.get("available_at") or ""))
            if best is None or key > best[0]:
                best = (key, r)
    return best[1] if best else None


class FinancialAnalysisService:
    """PIT, manifest-bound financial research views."""

    def __init__(self, database_path=None, manifest_path=None):
        self._svc = FinancialDataService(
            database_path or resolve_store_path(),
            manifest_path=manifest_path)

    def _query(self, *, as_of: str, symbol: str,
               record_type: str | None = None) -> dict:
        return self._svc.query(as_of=as_of, symbol=symbol.upper(),
                               record_type=record_type)

    def view(self, view: str, *, symbol: str, as_of: str,
             record_id: str | None = None) -> dict:
        if view not in SUPPORTED_VIEWS:
            raise FinancialDataServiceError("unsupported_view")
        if not symbol or not symbol.strip():
            raise FinancialDataServiceError("symbol_required")
        sym = symbol.strip().upper()
        if view == "evidence_drilldown":
            return self._drilldown(sym, as_of, record_id)
        res = self._query(as_of=as_of, symbol=sym)
        obs = _records_by_type(res, "fundamental_observation")
        vals = _records_by_type(res, "valuation")
        out = self._dispatch(view, sym, obs, vals, as_of)
        out["manifest_verified"] = res["manifest_verified"]
        out["manifest_verification"] = res["manifest_verification"]
        return out

    # -- views ------------------------------------------------------

    def _dispatch(self, view, sym, obs, vals, as_of):
        base = {"view": view, "symbol": sym, "as_of": as_of,
                "research_only": True, "production_eligible": False}
        if view == "company_summary":
            return {**base,
                    "fundamentals": _obs_view(_latest(obs)),
                    "valuation": _val_view(_latest(vals))}
        if view == "history":
            return {**base,
                    "record_count": len(obs) + len(vals),
                    "fundamental_observations": [_obs_view(r) for r in obs],
                    "valuations": [_val_view(r) for r in vals]}
        if view == "comparison":
            cur = _latest(obs)
            if cur is None:
                return {**base, "comparison":
                        _unavailable("no_fundamental_observation")}
            cm = (cur.get("payload") or {}).get("metrics") or {}
            # prior = chronologically previous observation
            ordered = sorted(
                obs,
                key=lambda r: (_period_sort_key(
                    (r.get("payload") or {})
                    .get("reporting_period")) or (0, 0),
                    str(r.get("available_at") or "")))
            prior = ordered[-2] if len(ordered) > 1 and \
                ordered[-1] is cur else None
            pm = ((prior or {}).get("payload") or {}).get("metrics") or {}
            diffs = {k: {"current": cm[k], "prior": pm[k],
                         "delta": cm[k] - pm[k]}
                     for k in cm.keys() & pm.keys()
                     if isinstance(cm[k], (int, float))
                     and isinstance(pm[k], (int, float))}
            return {**base, "comparison": {
                "status": "ok" if prior else "unavailable",
                "reason": None if prior else "no_prior_observation",
                "current_period": (cur.get("payload") or {})
                .get("reporting_period"),
                "prior_period": ((prior or {}).get("payload") or {})
                .get("reporting_period"),
                "same_quarter_sequence": _same_quarter_sequence(
                    cur, prior),
                "metric_differences": diffs,
                "note": "deltas are arithmetic only; YoY growth uses "
                        "growth_metrics view with comparability gates"}}
        if view == "growth_metrics":
            cur = _latest(obs)
            prior = _prior_year_obs(obs, cur) if cur else None
            val = _latest(vals)
            vmet = ((val or {}).get("payload") or {}).get("metrics") or {}
            return {**base, "growth": {
                "earnings_growth_observation": _growth(
                    cur, prior, "net_profit"),
                "revenue_growth_observation": _growth(
                    cur, prior, "total_operating_income"),
                "valuation_earnings_growth": vmet.get(
                    "earnings_growth", _unavailable(
                        "prior_period_unavailable")),
                "valuation_revenue_growth": vmet.get(
                    "revenue_growth", _unavailable(
                        "prior_period_unavailable")),
            }}
        if view == "profitability":
            cur = _latest(obs)
            cm = ((cur or {}).get("payload") or {}).get("metrics") or {}
            out_m = {}
            for name in ("roe_pct", "roa_pct"):
                v = cm.get(name)
                out_m[name] = v if isinstance(v, (int, float)) \
                    else _unavailable(f"{name}_unavailable")
            np_, oi = cm.get("net_profit"), \
                cm.get("total_operating_income") or cm.get("operating_income")
            if isinstance(np_, (int, float)) and isinstance(oi, (int, float)) \
                    and oi != 0:
                out_m["net_margin"] = np_ / oi
            else:
                out_m["net_margin"] = _unavailable(
                    "net_profit_or_operating_income_unavailable")
            return {**base, "profitability": out_m,
                    "period": ((cur or {}).get("payload") or {})
                    .get("reporting_period")}
        if view == "valuation":
            val = _latest(vals)
            return {**base, "valuation": _val_view(val)}
        if view == "leverage":
            cur = _latest(obs)
            cm = ((cur or {}).get("payload") or {}).get("metrics") or {}
            val = _latest(vals)
            vmet = ((val or {}).get("payload") or {}).get("metrics") or {}
            return {**base, "leverage": {
                "debt_to_equity": vmet.get(
                    "debt_to_equity", _unavailable(
                        "debt_to_equity_unavailable")),
                "liabilities_to_equity": vmet.get(
                    "liabilities_to_equity", _unavailable(
                        "liabilities_to_equity_unavailable")),
                "interest_bearing_debt": cm.get("interest_bearing_debt"),
                "total_equity": cm.get("total_equity"),
                "period": ((cur or {}).get("payload") or {})
                .get("reporting_period")}}
        if view == "sector_fundamentals":
            cur = _latest(obs)
            p = (cur or {}).get("payload") or {}
            cm = p.get("metrics") or {}
            sector = str(p.get("sector") or "").lower()
            banking = any(k in sector for k in
                          ("bank", "finance", "financial", "insurance"))
            income_key = ("total_operating_income"
                          if "total_operating_income" in cm
                          else "operating_income")
            return {**base, "sector": p.get("sector"),
                    "sector_class": "banking" if banking else "other",
                    "income_metric": income_key,
                    "income_value": cm.get(income_key),
                    "note": ("banking operating income is "
                             "interest+non-interest income basis; "
                             "never relabelled industrial revenue"
                             if banking else None),
                    "period": p.get("reporting_period")}
        if view == "period_coverage":
            periods = {}
            for r in obs + vals:
                p = (r.get("payload") or {})
                per = p.get("reporting_period")
                if not per:
                    continue
                e = periods.setdefault(per, {
                    "reporting_period": per,
                    "reporting_period_label":
                        p.get("reporting_period_label"),
                    "record_types": set(),
                    "first_available_at": r.get("available_at"),
                    "latest_available_at": r.get("available_at")})
                e["record_types"].add(r["record_type"])
                av = str(r.get("available_at") or "")
                if av < str(e["first_available_at"] or ""):
                    e["first_available_at"] = av
                if av > str(e["latest_available_at"] or ""):
                    e["latest_available_at"] = av
            out_p = sorted(periods.values(),
                           key=lambda e: str(e["reporting_period"]))
            for e in out_p:
                e["record_types"] = sorted(e["record_types"])
            return {**base, "period_count": len(out_p),
                    "periods": out_p}
        if view == "restricted":
            restricted = []
            for r in obs + vals:
                p = r.get("payload") or {}
                reasons = []
                vd = p.get("valuation_detail") or {}
                ident = ((vd.get("inputs") or {})
                         .get("security_identity_status"))
                if ident and ident != "verified":
                    reasons.append(f"identity:{ident}")
                if p.get("quarantined_metrics"):
                    reasons.append("quarantined_metrics")
                if p.get("verification_quarantined_metrics"):
                    reasons.append("verification_quarantined")
                if reasons:
                    restricted.append({
                        "record_id": r.get("record_id"),
                        "record_type": r["record_type"],
                        "reporting_period": p.get("reporting_period"),
                        "reasons": reasons})
            return {**base, "restricted_count": len(restricted),
                    "restricted": restricted}
        raise FinancialDataServiceError("unsupported_view")

    def _drilldown(self, sym, as_of, record_id):
        if not record_id:
            raise FinancialDataServiceError("record_id_required")
        res = self._query(as_of=as_of, symbol=sym)
        for r in res["records"]:
            if r.get("record_id") == record_id:
                return {"view": "evidence_drilldown", "symbol": sym,
                        "as_of": as_of, "research_only": True,
                        "production_eligible": False,
                        "record": r["record"],
                        "record_id": r["record_id"],
                        "record_type": r["record_type"],
                        "available_at": r["available_at"],
                        "source_validation_status":
                            r["source_validation_status"],
                        "finality_status": r["finality_status"],
                        "manifest_verified": res["manifest_verified"],
                        "manifest_verification":
                            res["manifest_verification"]}
        return {"view": "evidence_drilldown", "symbol": sym,
                "as_of": as_of, "research_only": True,
                "production_eligible": False,
                "record": _unavailable("record_not_found_or_not_pit")}


def _same_quarter_sequence(cur, prior) -> bool | None:
    if cur is None or prior is None:
        return None
    cp = _parse_period((cur.get("payload") or {})
                       .get("reporting_period"))
    pp = _parse_period((prior.get("payload") or {})
                       .get("reporting_period"))
    if cp is None or pp is None:
        return None
    return cp[0] == pp[0] + 1 and cp[1] == pp[1]
