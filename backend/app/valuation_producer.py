"""Valuation producer (T07): compute supported multiples from verified
fundamental observations and point-in-time eligible prices.

Pure functions only — no fabrication. A metric is emitted only when every
input it needs is present, finite and PIT-eligible; otherwise it is
reported under ``unavailable`` with an explicit reason. Growth metrics
require a prior-period observation and are never derived from a single
report.
"""
from __future__ import annotations

import math
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any

VALUATION_MULTIPLES = {
    "pe_ratio", "pb_ratio", "ps_ratio", "earnings_yield",
    "dividend_yield", "roe", "roa", "debt_to_equity",
    "earnings_growth", "revenue_growth",
}


def _num(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _aware(value: Any) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed


def pit_price(rows: list[dict], *, as_of: datetime) -> tuple[float | None, str | None]:
    """Latest close at or before ``as_of``; rows are {date, close}."""
    best_date = None
    best_close = None
    for row in rows:
        try:
            d = datetime.fromisoformat(str(row["date"])).date()
        except (KeyError, TypeError, ValueError):
            continue
        close = _num(row.get("close"))
        if close is None or close <= 0:
            continue
        stamp = datetime(d.year, d.month, d.day)
        if stamp <= as_of.replace(tzinfo=None) and \
                (best_date is None or d > best_date):
            best_date, best_close = d, close
    return best_close, best_date.isoformat() if best_date else None


def compute_valuation_metrics(
        fundamentals: dict[str, Any],
        *, price: float | None,
        price_date: str | None,
        prior_fundamentals: dict[str, Any] | None = None,
        as_of: str) -> dict[str, Any]:
    """Compute supported valuation metrics.

    ``fundamentals`` carries canonical metric names as produced by the
    financial-report extractor (values in reported units; ``unit`` field
    preserved). ``price`` must be a PIT-eligible close. Returns
    ``{status, metrics, unavailable, inputs, as_of}``; status is
    ``computed`` when at least one multiple is emitted, else
    ``insufficient_inputs``.
    """
    cutoff = _aware(as_of)
    if cutoff is None:
        raise ValueError("as_of_must_be_timezone_aware")
    metrics: dict[str, Any] = {}
    unavailable: dict[str, str] = {}

    def put(name: str, value, reason: str) -> None:
        number = _num(value)
        if number is None or number <= 0:
            unavailable[name] = reason
        else:
            metrics[name] = round(number, 6)

    cm = fundamentals.get("canonical_metrics") or {}
    if not isinstance(cm, dict):
        cm = {}

    eps = _num(cm.get("eps_annualized"))
    bvps = _num(cm.get("book_value_per_share"))
    roe = _num(cm.get("roe_pct"))
    roa = _num(cm.get("roa_pct"))
    total_equity = _num(cm.get("total_equity"))
    total_liabilities = _num(cm.get("total_liabilities"))
    net_profit = _num(cm.get("net_profit"))
    operating_income = _num(cm.get("operating_income")
                            or cm.get("total_operating_income"))

    if price is None or _num(price) is None or _num(price) <= 0:
        unavailable["price"] = "pit_price_unavailable"
        price_num = None
    else:
        price_num = _num(price)

    # P/E and earnings yield from annualized EPS.
    if eps is not None and eps > 0 and price_num:
        metrics["pe_ratio"] = round(price_num / eps, 4)
        metrics["earnings_yield"] = round(eps / price_num, 6)
    else:
        unavailable["pe_ratio"] = (
            "eps_not_positive" if eps is not None and eps <= 0
            else "eps_or_price_unavailable")
        unavailable["earnings_yield"] = unavailable["pe_ratio"]

    # P/B from book value per share.
    if bvps is not None and bvps > 0 and price_num:
        metrics["pb_ratio"] = round(price_num / bvps, 4)
    else:
        unavailable["pb_ratio"] = "bvps_or_price_unavailable"

    # Debt-to-equity from balance-sheet totals (same unit basis).
    if total_equity is not None and total_equity > 0 \
            and total_liabilities is not None:
        metrics["debt_to_equity"] = round(total_liabilities / total_equity, 4)
    else:
        unavailable["debt_to_equity"] = "equity_or_liabilities_unavailable"

    # Reported ratios pass through when present and finite.
    if roe is not None:
        metrics["roe"] = round(roe / 100.0, 6) if abs(roe) > 1 else roe
    else:
        unavailable["roe"] = "roe_unavailable"
    if roa is not None:
        metrics["roa"] = round(roa / 100.0, 6) if abs(roa) > 1 else roa
    else:
        unavailable["roa"] = "roa_unavailable"

    # Growth metrics strictly require a prior-period observation.
    if isinstance(prior_fundamentals, dict):
        prior_cm = prior_fundamentals.get("canonical_metrics") or {}
        prior_np = _num(prior_cm.get("net_profit"))
        prior_oi = _num(prior_cm.get("operating_income")
                        or prior_cm.get("total_operating_income"))
        if net_profit is not None and prior_np is not None \
                and prior_np != 0:
            metrics["earnings_growth"] = round(
                (net_profit - prior_np) / abs(prior_np), 6)
        else:
            unavailable["earnings_growth"] = "prior_period_unavailable"
        if operating_income is not None and prior_oi is not None \
                and prior_oi != 0:
            metrics["revenue_growth"] = round(
                (operating_income - prior_oi) / abs(prior_oi), 6)
        else:
            unavailable["revenue_growth"] = "prior_period_unavailable"
    else:
        unavailable["earnings_growth"] = "prior_period_unavailable"
        unavailable["revenue_growth"] = "prior_period_unavailable"

    status = "computed" if metrics else "insufficient_inputs"
    return {
        "status": status,
        "metrics": metrics,
        "unavailable": unavailable,
        "inputs": {
            "price": price_num, "price_date": price_date,
            "eps_annualized": eps, "book_value_per_share": bvps,
            "reporting_period": fundamentals.get("reporting_period"),
            "fundamentals_fetched_at":
                fundamentals.get("fetched_at"),
        },
        "valuation_multiple_basis":
            "price_close_over_reported_annualized_eps; "
            "book_value_per_share from issuer filing; ratios as "
            "reported by source; growth requires prior period",
        "as_of": as_of,
        "production_eligible": False,
        "probability": None,
    }


_QUARTER_WORDS = {"1st": "Q1", "2nd": "Q2", "3rd": "Q3", "4th": "Q4"}


def normalize_reporting_period(label: Any) -> str | None:
    """'1st Quarter 2083/2084' -> 'Q1 2083/84' (consumer-contract form)."""
    import re
    if not label:
        return None
    m = re.search(r"(\d+(?:st|nd|rd|th)) Quarter (\d{4})/(\d{4})",
                  str(label))
    if not m:
        return str(label) if isinstance(label, str) else None
    q = _QUARTER_WORDS.get(m.group(1))
    if not q:
        return None
    return f"{q} {m.group(2)}/{m.group(3)[-2:]}"


def to_valuation_evidence_item(record: dict[str, Any], *,
                               source_payload_sha256: str,
                               available_at: str) -> dict[str, Any]:
    """Shape a computed valuation record into the consumer contract."""
    period = normalize_reporting_period(record.get("reporting_period"))
    return {
        "status": "verified" if record.get("status") == "computed"
                  else "insufficient",
        "trust_tier": "producer_manifest",
        "symbol": record.get("symbol"),
        "source_ids": [f"valuation-producer:{record.get('symbol')}",
                       "sharesansar-fundamentals"],
        "coverage": "1.0" if record.get("status") == "computed" else "0.0",
        "reporting_period": period,
        "available_at": available_at,
        "source_payload_sha256": source_payload_sha256,
        "metrics": dict(record.get("metrics") or {}),
        "valuation_detail": {
            "unavailable": record.get("unavailable"),
            "inputs": record.get("inputs"),
            "basis": record.get("valuation_multiple_basis"),
        },
    }
