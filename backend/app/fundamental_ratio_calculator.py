"""Point-in-time financial ratio calculator (research-only).

Consumes caller-supplied, normalized source artifacts. It never fetches data,
certifies permissions, admits records, or authorizes investment decisions.
Every source payload is hash-checked and every source timestamp is checked
against the requested decision cutoff before any ratio is calculated.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, localcontext
from urllib.parse import urlparse
from typing import Any

_PERIOD_RE = re.compile(r"^(FY|H[12]|Q[1-4]|CY)?\\s?\\d{4}([-/]\\d{2})?$")
_SYMBOL_RE = re.compile(r"^[A-Z0-9]{1,20}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


def _decimal(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return result if result.is_finite() else None


def _aware(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            return None
        return parsed.astimezone(timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None


def _format(value: Decimal | None) -> str | None:
    if value is None or not value.is_finite():
        return None
    if value == 0:
        return "0"
    return format(value.normalize(), "f")


def _source_errors(record: Any, *, label: str,
                   cutoff: datetime) -> tuple[dict | None, list[str]]:
    errors: list[str] = []
    if not isinstance(record, dict):
        return None, [f"{label}_source_missing"]

    symbol = record.get("symbol")
    if not isinstance(symbol, str) or not _SYMBOL_RE.fullmatch(symbol):
        errors.append(f"{label}_symbol_invalid")
    source_id = record.get("source_id")
    if not isinstance(source_id, str) or not source_id.strip():
        errors.append(f"{label}_source_id_missing")

    url = record.get("source_url")
    try:
        parsed_url = urlparse(url) if isinstance(url, str) else None
        valid_url = bool(
            parsed_url and parsed_url.scheme == "https" and parsed_url.hostname
            and not parsed_url.username and not parsed_url.password
            and not parsed_url.fragment
        )
    except (TypeError, ValueError):
        valid_url = False
    if not valid_url:
        errors.append(f"{label}_source_url_invalid")

    payload = record.get("payload_bytes")
    digest = record.get("payload_sha256")
    if not isinstance(payload, bytes) or not payload:
        errors.append(f"{label}_payload_missing")
    if not isinstance(digest, str) or not _SHA256_RE.fullmatch(digest):
        errors.append(f"{label}_payload_digest_invalid")
    elif isinstance(payload, bytes) and payload and hashlib.sha256(payload).hexdigest() != digest:
        errors.append(f"{label}_payload_digest_mismatch")

    period = record.get("reporting_period")
    if not isinstance(period, str) or not _PERIOD_RE.fullmatch(period.strip()):
        errors.append(f"{label}_reporting_period_invalid")

    currency = record.get("currency")
    if not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency):
        errors.append(f"{label}_currency_invalid")

    for field in ("amount_scale", "share_scale"):
        scale = _decimal(record.get(field))
        if scale is None or scale <= 0:
            errors.append(f"{label}_{field}_invalid")

    required_times = ("published_at", "available_at", "fetched_at")
    parsed_times = {field: _aware(record.get(field)) for field in required_times}
    if any(parsed_times[field] is None for field in required_times):
        errors.append(f"{label}_timestamps_invalid")
    else:
        published = parsed_times["published_at"]
        available = parsed_times["available_at"]
        fetched = parsed_times["fetched_at"]
        if available < published or fetched < available:
            errors.append(f"{label}_timestamp_order_invalid")
        if fetched > cutoff:
            errors.append(f"{label}_source_after_decision_cutoff")

    metrics = record.get("metrics")
    if not isinstance(metrics, dict) or not metrics:
        errors.append(f"{label}_metrics_missing")

    if errors:
        return None, errors
    return {
        **record,
        "_parsed_times": parsed_times,
        "_amount_scale": _decimal(record["amount_scale"]),
        "_share_scale": _decimal(record["share_scale"]),
    }, []


def calculate_financial_ratios(income_statement: Any,
                               balance_sheet: Any,
                               market_snapshot: Any, *,
                               decision_time: str) -> tuple[dict | None, list[str]]:
    """Calculate descriptive ratios from three point-in-time source records.

    Each record must contain: symbol, source_id, HTTPS source_url,
    payload_bytes, payload_sha256, reporting_period, currency, amount_scale,
    share_scale, published_at, available_at, fetched_at and a metrics map.

    Monetary statement values are scaled by amount_scale; share counts are
    scaled by share_scale. Market close is currency per share. The function
    returns review-only output with rights_status=unknown and
    display_eligible=False even when the source envelopes are structurally
    complete. A separate rights and admission process is still required.
    """
    cutoff = _aware(decision_time)
    if cutoff is None:
        return None, ["decision_time_invalid"]

    parsed: dict[str, dict] = {}
    errors: list[str] = []
    for label, record in (
        ("income", income_statement),
        ("balance", balance_sheet),
        ("market", market_snapshot),
    ):
        clean, found = _source_errors(record, label=label, cutoff=cutoff)
        errors.extend(found)
        if clean is not None:
            parsed[label] = clean
    if errors:
        return None, sorted(set(errors))

    income, balance, market = parsed["income"], parsed["balance"], parsed["market"]
    symbols = {income["symbol"], balance["symbol"], market["symbol"]}
    currencies = {income["currency"], balance["currency"], market["currency"]}
    periods = {income["reporting_period"].strip(), balance["reporting_period"].strip(),
               market["reporting_period"].strip()}
    amount_scales = {income["_amount_scale"], balance["_amount_scale"]}
    share_scales = {income["_share_scale"], market["_share_scale"]}
    if len(symbols) != 1:
        errors.append("source_symbol_mismatch")
    if len(currencies) != 1:
        errors.append("source_currency_mismatch")
    if len(periods) != 1:
        errors.append("source_reporting_period_mismatch")
    if len(amount_scales) != 1:
        errors.append("statement_amount_scale_mismatch")
    if len(share_scales) != 1:
        errors.append("share_scale_mismatch")
    if errors:
        return None, sorted(set(errors))

    def metric(record: dict, key: str, label: str, *,
               required: bool = True, nonnegative: bool = False) -> Decimal | None:
        result = _decimal(record["metrics"].get(key))
        if result is None:
            if required:
                errors.append(f"{label}_{key}_invalid_or_missing")
            return None
        if nonnegative and result < 0:
            errors.append(f"{label}_{key}_negative")
            return None
        return result

    # Income statement values.
    revenue_raw = metric(income, "revenue", "income", nonnegative=True)
    net_income_raw = metric(income, "net_income", "income")
    weighted_shares_raw = metric(income, "weighted_average_shares", "income", nonnegative=True)

    # Closing and opening balance-sheet amounts are needed for average-balance
    # ROE/ROA; using closing balances alone would misstate the ratio definition.
    current_assets_raw = metric(balance, "current_assets", "balance", nonnegative=True)
    current_liabilities_raw = metric(balance, "current_liabilities", "balance", nonnegative=True)
    total_assets_raw = metric(balance, "total_assets", "balance", nonnegative=True)
    total_equity_raw = metric(balance, "total_equity", "balance")
    total_debt_raw = metric(balance, "total_debt", "balance", nonnegative=True)
    prior_assets_raw = metric(balance, "prior_total_assets", "balance", nonnegative=True)
    prior_equity_raw = metric(balance, "prior_total_equity", "balance")

    close = metric(market, "close", "market", nonnegative=True)
    shares_outstanding_raw = metric(market, "shares_outstanding", "market", nonnegative=True)
    if weighted_shares_raw is not None and weighted_shares_raw <= 0:
        errors.append("income_weighted_average_shares_nonpositive")
    if shares_outstanding_raw is not None and shares_outstanding_raw <= 0:
        errors.append("market_shares_outstanding_nonpositive")
    if close is not None and close <= 0:
        errors.append("market_close_nonpositive")
    if errors:
        return None, sorted(set(errors))

    amount_scale = income["_amount_scale"]
    share_scale = income["_share_scale"]
    revenue = revenue_raw * amount_scale
    net_income = net_income_raw * amount_scale
    weighted_shares = weighted_shares_raw * share_scale
    shares_outstanding = shares_outstanding_raw * share_scale
    current_assets = current_assets_raw * amount_scale
    current_liabilities = current_liabilities_raw * amount_scale
    total_assets = total_assets_raw * amount_scale
    total_equity = total_equity_raw * amount_scale
    total_debt = total_debt_raw * amount_scale
    prior_assets = prior_assets_raw * amount_scale
    prior_equity = prior_equity_raw * amount_scale
    average_assets = (prior_assets + total_assets) / Decimal(2)
    average_equity = (prior_equity + total_equity) / Decimal(2)

    exclusions: dict[str, str] = {}
    metrics: dict[str, str | None] = {}
    with localcontext() as context:
        context.prec = 28
        eps = net_income / weighted_shares if weighted_shares > 0 else None
        market_cap = close * shares_outstanding
        book_value_per_share = total_equity / shares_outstanding if shares_outstanding > 0 else None

        def ratio(name: str, numerator: Decimal, denominator: Decimal,
                  *, positive_denominator: bool = True) -> str | None:
            if denominator <= 0 and positive_denominator:
                exclusions[name] = "nonpositive_denominator"
                return None
            if denominator == 0:
                exclusions[name] = "zero_denominator"
                return None
            return _format(numerator / denominator)

        metrics["eps"] = _format(eps)
        metrics["net_margin"] = ratio("net_margin", net_income, revenue)
        metrics["roe"] = ratio("roe", net_income, average_equity)
        metrics["roa"] = ratio("roa", net_income, average_assets)
        metrics["current_ratio"] = ratio(
            "current_ratio", current_assets, current_liabilities
        )
        metrics["debt_to_equity"] = ratio("debt_to_equity", total_debt, total_equity)
        metrics["market_cap"] = _format(market_cap)
        metrics["book_value_per_share"] = _format(book_value_per_share)

        if eps is not None and eps > 0:
            metrics["pe_ratio"] = _format(close / eps)
            metrics["earnings_yield"] = _format(eps / close)
        else:
            metrics["pe_ratio"] = None
            metrics["earnings_yield"] = None
            exclusions["pe_ratio"] = "nonpositive_eps"
            exclusions["earnings_yield"] = "nonpositive_eps"

        if book_value_per_share is not None and book_value_per_share > 0:
            metrics["pb_ratio"] = _format(close / book_value_per_share)
        else:
            metrics["pb_ratio"] = None
            exclusions["pb_ratio"] = "nonpositive_book_value_per_share"

        metrics["ps_ratio"] = ratio("ps_ratio", market_cap, revenue)

    source_lineage = []
    for label in ("income", "balance", "market"):
        record = parsed[label]
        source_lineage.append({
            "record_kind": label,
            "source_id": record["source_id"],
            "source_url": record["source_url"],
            "payload_sha256": record["payload_sha256"],
            "published_at": record["published_at"],
            "available_at": record["available_at"],
            "fetched_at": record["fetched_at"],
        })

    output = {
        "schema_version": 1,
        "symbol": income["symbol"],
        "currency": income["currency"],
        "reporting_period": income["reporting_period"].strip(),
        "decision_time": cutoff.isoformat().replace("+00:00", "Z"),
        "available_at": max(
            record["_parsed_times"]["available_at"] for record in parsed.values()
        ).isoformat(),
        "source_ids": [record["source_id"] for record in
                       (income_statement, balance_sheet, market_snapshot)],
        "source_lineage": source_lineage,
        "derived_metrics": metrics,
        "metric_exclusions": exclusions,
        "status": "research_only",
        "trust_tier": "caller_attested",
        "rights_status": "unknown",
        "rights_qualified": False,
        "display_eligible": False,
        "production_eligible": False,
        "investment_horizon_eligible": False,
        "canonical_admission_allowed": False,
        "source_universe_completeness_verified": False,
        "note": (
            "Derived ratios are descriptive only. Source rights, extraction "
            "accuracy, issuer completeness and independent admission are not "
            "certified by this calculator."
        ),
    }
    canonical = json.dumps(output, sort_keys=True, separators=(",", ":"))
    output["derived_payload_sha256"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return output, []
