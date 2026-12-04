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
from datetime import datetime, time as dtime
from decimal import Decimal, InvalidOperation
from typing import Any
from zoneinfo import ZoneInfo

EXCHANGE_TZ = ZoneInfo("Asia/Kathmandu")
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


# NEPSE equity session closes 15:00 NPT (09:15 UTC). A same-day close is
# only knowable after the close; we require a conservative 10:00 UTC
# buffer so intraday decisions never see same-day prices.
MARKET_CLOSE_UTC_HOUR = 10


def _exchange_date(value: Any) -> Any:
    """Decision instant -> exchange-local calendar date (Asia/Kathmandu)."""
    dt = _aware(value)
    if dt is None:
        return None
    return dt.astimezone(EXCHANGE_TZ).date()


def pit_price(rows: list[dict], *, as_of: datetime,
              price_source_sha256: str | None = None
              ) -> tuple[float | None, str | None, str | None]:
    """Latest close knowable at ``as_of``; rows are {date, close}.

    Comparisons are instants in UTC. A row may carry ``available_at`` /
    ``timestamp`` — the instant the price became knowable; rows whose
    availability follows the decision are rejected even when their
    trading date precedes it. A price dated on the exchange-local
    decision date is rejected unless ``as_of`` is at/after the
    post-close buffer — same-day closes are not available to earlier
    intraday decisions. Returns (close, date, source_sha).
    """
    cutoff_utc = as_of.astimezone(ZoneInfo("UTC"))
    decision_exchange_date = _exchange_date(as_of)
    post_close = cutoff_utc.time() >= dtime(MARKET_CLOSE_UTC_HOUR, 0)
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
        raw_avail = row.get("available_at") or row.get("timestamp")
        avail = _aware(raw_avail) if raw_avail is not None else None
        if raw_avail is not None and avail is None:
            continue  # malformed availability — PIT eligibility unknown
        if avail is not None and avail > cutoff_utc:
            continue  # knowable only after the decision (CASE C)
        if d > decision_exchange_date or \
                (d == decision_exchange_date and not post_close):
            continue
        if best_date is None or d > best_date:
            best_date, best_close = d, close
    return (best_close, best_date.isoformat() if best_date else None,
            price_source_sha256)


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

    # Publication/acquisition timing gate: evidence published or
    # acquired after the decision instant is rejected outright —
    # availability is compared as UTC instants (CASE A/B).
    timing_rejects = []
    pubs = [p for p in (fundamentals.get("publication_dates") or [])]
    pub_instants = []
    for p in pubs:
        dt = _aware(p)
        if dt is None:
            try:
                from datetime import date as _date
                d = _date.fromisoformat(str(p)[:10])
                pub_instants.append(datetime.combine(
                    d, dtime(23, 59), tzinfo=EXCHANGE_TZ))
            except ValueError:
                continue
        else:
            pub_instants.append(dt)
    if pub_instants and max(pub_instants) > cutoff:
        timing_rejects.append("fundamentals_published_after_decision")
    acquired = _aware(fundamentals.get("fetched_at"))
    if acquired is not None and acquired > cutoff:
        timing_rejects.append("fundamentals_acquired_after_decision")
    if timing_rejects:
        return {
            "status": "rejected_timing",
            "reasons": timing_rejects,
            "metrics": {}, "unavailable": {},
            "as_of": as_of, "production_eligible": False,
            "probability": None,
        }

    metrics: dict[str, Any] = {}
    unavailable: dict[str, str] = {}

    def put(name: str, value, reason: str) -> None:
        number = _num(value)
        if number is None or number <= 0:
            unavailable[name] = reason
        else:
            metrics[name] = round(number, 6)

    def ratio(name: str, num, den, reason: str) -> None:
        """Decimal ratio; zero numerator yields 0.0 when the evidence
        establishes it (CASE J) — missing/invalid inputs stay
        unavailable."""
        n, d = _num(num), _num(den)
        if n is None or d is None or n < 0 or d <= 0:
            unavailable[name] = reason
            return
        try:
            metrics[name] = float(
                (Decimal(str(n)) / Decimal(str(d))).quantize(
                    Decimal("0.000001")))
        except (InvalidOperation, ZeroDivisionError):
            unavailable[name] = reason

    cm = fundamentals.get("canonical_metrics") or {}
    if not isinstance(cm, dict):
        cm = {}

    eps = _num(cm.get("eps_annualized"))
    bvps = _num(cm.get("book_value_per_share"))
    roe_pct = _num(cm.get("roe_pct"))
    roa_pct = _num(cm.get("roa_pct"))
    ibd = _num(cm.get("interest_bearing_debt"))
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

    # P/E and earnings yield from annualized EPS (Decimal division).
    if eps is not None and eps > 0 and price_num:
        try:
            pe = Decimal(str(price_num)) / Decimal(str(eps))
            metrics["pe_ratio"] = float(pe.quantize(Decimal("0.0001")))
            ey = Decimal(str(eps)) / Decimal(str(price_num))
            metrics["earnings_yield"] = float(
                ey.quantize(Decimal("0.000001")))
        except (InvalidOperation, ZeroDivisionError):
            unavailable["pe_ratio"] = "division_failed"
            unavailable["earnings_yield"] = "division_failed"
    else:
        unavailable["pe_ratio"] = (
            "eps_not_positive" if eps is not None and eps <= 0
            else "eps_or_price_unavailable")
        unavailable["earnings_yield"] = unavailable["pe_ratio"]

    # P/B from book value per share.
    if bvps is not None and bvps > 0 and price_num:
        try:
            pb = Decimal(str(price_num)) / Decimal(str(bvps))
            metrics["pb_ratio"] = float(pb.quantize(Decimal("0.0001")))
        except (InvalidOperation, ZeroDivisionError):
            unavailable["pb_ratio"] = "division_failed"
    else:
        unavailable["pb_ratio"] = "bvps_or_price_unavailable"

    # Debt classification is strict: interest-bearing debt produces
    # debt_to_equity; total liabilities produce the separate
    # liabilities_to_equity. Neither substitutes for the other.
    ratio("debt_to_equity", ibd, total_equity,
          "interest_bearing_debt_or_equity_unavailable")
    ratio("liabilities_to_equity", total_liabilities, total_equity,
          "liabilities_or_equity_unavailable")

    # Reported ratios pass through normalized to fractions. The source
    # fields are percent units (*_pct), so value/100 is always applied —
    # negative profitability is preserved, never clamped to zero.
    if roe_pct is not None:
        metrics["roe"] = round(roe_pct / 100.0, 6)
    else:
        unavailable["roe"] = "roe_unavailable"
    if roa_pct is not None:
        metrics["roa"] = round(roa_pct / 100.0, 6)
    else:
        unavailable["roa"] = "roa_unavailable"

    # Growth metrics require a prior-period observation on a compatible
    # basis: same units and a strictly earlier reporting period.
    growth = _comparable_growth(
        fundamentals, prior_fundamentals,
        current_profit=net_profit, current_income=operating_income,
        current_basis=(fundamentals.get("statement_basis"),
                       fundamentals.get("figures_basis")),
        as_of=cutoff)
    metrics.update(growth["metrics"])
    unavailable.update(growth["unavailable"])

    status = "computed" if metrics else "insufficient_inputs"
    pubs = fundamentals.get("publication_dates") or []
    expected = ["pe_ratio", "pb_ratio", "debt_to_equity", "roe", "roa",
                "earnings_growth", "revenue_growth"]
    present = [m for m in expected if m in metrics]
    return {
        "status": status,
        "metrics": metrics,
        "unavailable": unavailable,
        "metric_kind": {
            "pe_ratio": "calculated", "pb_ratio": "calculated",
            "earnings_yield": "calculated",
            "debt_to_equity": "calculated",
            "liabilities_to_equity": "calculated",
            "earnings_growth": "calculated",
            "revenue_growth": "calculated",
            "roe": "reported", "roa": "reported",
        },
        "completeness": {
            "expected_metrics": expected,
            "present_metrics": present,
            "coverage": round(len(present) / len(expected), 4),
            "partial": len(present) < len(expected),
        },
        "inputs": {
            "price": price_num, "price_date": price_date,
            "publication_timestamp_present": bool(pubs),
            "price_source_sha256":
                (fundamentals.get("_price_source_sha256")
                 or fundamentals.get("price_source_sha256")),
            "price_evidence_tier":
                fundamentals.get("price_evidence_tier",
                                 "research_lineage_unadmitted"),
            "price_release_gate":
                fundamentals.get("price_release_gate", "not_admitted"),
            "identity": fundamentals.get("identity"),
            "methodology": "v31_valuation_producer_v2",
            "security_identity_status":
                fundamentals.get("security_identity_status"),
            "eps_annualized": eps, "book_value_per_share": bvps,
            "interest_bearing_debt": ibd,
            "reporting_period": fundamentals.get("reporting_period"),
            "fundamentals_fetched_at":
                fundamentals.get("fetched_at"),
            "fundamentals_published_at":
                max(pubs) if pubs else None,
            "fundamentals_source_sha256":
                (fundamentals.get("source_sha256") or {}).get(
                    "quarterly_report_sha256"),
        },
        "timestamps": {
            "published_at": max(pubs) if pubs else None,
            "acquired_at": fundamentals.get("fetched_at"),
            "decision_at": as_of,
        },
        "valuation_multiple_basis":
            "price_close_over_reported_annualized_eps; "
            "book_value_per_share from issuer filing; ratios as "
            "reported by source; growth requires prior period",
        "as_of": as_of,
        "security_identity_status":
            fundamentals.get("security_identity_status"),
        "production_eligible": False,
        "probability": None,
    }


def _period_key(label: Any) -> tuple[int, int] | None:
    """Parse 'Q1 2083/84' or '1st Quarter 2083/2084' -> (fy_start, q)."""
    import re
    text = str(label or "")
    m = re.search(r"(\d+)(?:st|nd|rd|th)?\s*Quarter\s+(\d{4})/(\d{4})",
                  text, re.I)
    if not m:
        m = re.search(r"Q([1-4])\s+(\d{4})/(\d{2})", text)
        if not m:
            return None
        return int(m.group(2)), int(m.group(1))
    qmap = {"1st": 1, "2nd": 2, "3rd": 3, "4th": 4,
            "1": 1, "2": 2, "3": 3, "4": 4}
    return int(m.group(2)), qmap.get(m.group(1).lower(), 0)


def _prior_available_by(prior: dict, cutoff: Any) -> bool:
    """A prior-period observation may only feed growth when its own
    publication/acquisition instants precede the decision (CASE:
    prior-period historical availability)."""
    if cutoff is None:
        return False
    instants = []
    for p in (prior.get("publication_dates") or []):
        dt = _aware(p)
        if dt is None:
            try:
                from datetime import date as _date
                d = _date.fromisoformat(str(p)[:10])
                instants.append(datetime.combine(
                    d, dtime(23, 59), tzinfo=EXCHANGE_TZ))
            except ValueError:
                return False  # unparseable publication timestamp
        else:
            instants.append(dt)
    if not instants:
        return False  # no verifiable publication evidence
    fetched = _aware(prior.get("fetched_at"))
    if fetched is not None and fetched > cutoff:
        return False
    return max(instants) <= cutoff


def _comparable_growth(current: dict, prior: Any, *,
                       current_profit: float | None,
                       current_income: float | None,
                       current_basis: tuple = (None, None),
                       as_of: Any = None
                       ) -> dict[str, Any]:
    """Growth only across comparable periods, identical units, identical
    statement/figures bases, and a matching reporting duration.

    CASE G/H/I: cumulative-vs-standalone, consolidated-vs-standalone and
    cumulative-Q3-vs-cumulative-Q1 comparisons are rejected. Growth is
    year-over-year only — same fiscal quarter index, strictly earlier
    fiscal year — because quarter-to-date spans differ across quarters
    and no supported transformation exists.
    """
    out = {"metrics": {}, "unavailable": {
        "earnings_growth": "prior_period_unavailable",
        "revenue_growth": "prior_period_unavailable"}}
    if not isinstance(prior, dict):
        return out
    cur_unit = current.get("unit")
    pri_unit = prior.get("unit")
    if cur_unit != pri_unit:
        out["unavailable"]["earnings_growth"] = "unit_mismatch"
        out["unavailable"]["revenue_growth"] = "unit_mismatch"
        return out
    prior_basis = (prior.get("statement_basis"),
                   prior.get("figures_basis"))
    if current_basis != prior_basis or None in current_basis \
            or None in prior_basis:
        # Bases must be explicitly equal and known — an unverifiable
        # basis cannot establish comparability.
        out["unavailable"]["earnings_growth"] = "basis_incomparable"
        out["unavailable"]["revenue_growth"] = "basis_incomparable"
        return out
    cur_key = _period_key(current.get("reporting_period")
                          or current.get("reporting_period_label"))
    pri_key = _period_key(prior.get("reporting_period")
                          or prior.get("reporting_period_label"))
    if cur_key is None or pri_key is None:
        out["unavailable"]["earnings_growth"] = "period_unparseable"
        out["unavailable"]["revenue_growth"] = "period_unparseable"
        return out
    # Same reporting duration required: YoY only — identical quarter
    # index in a strictly earlier fiscal year. Q3-YTD vs Q1-YTD spans
    # different durations and is incomparable (CASE I).
    if cur_key[1] != pri_key[1] or pri_key[0] >= cur_key[0]:
        out["unavailable"]["earnings_growth"] = "period_incomparable"
        out["unavailable"]["revenue_growth"] = "period_incomparable"
        return out
    # Prior-period historical availability: the prior observation's own
    # publication/acquisition must precede the decision instant.
    if not _prior_available_by(prior, as_of):
        out["unavailable"]["earnings_growth"] = \
            "prior_not_available_at_decision"
        out["unavailable"]["revenue_growth"] = \
            "prior_not_available_at_decision"
        return out
    prior_cm = prior.get("canonical_metrics") or {}
    prior_np = _num(prior_cm.get("net_profit"))
    prior_oi = _num(prior_cm.get("operating_income")
                    or prior_cm.get("total_operating_income"))

    def growth(cur, prev):
        c, p = _num(cur), _num(prev)
        if c is None or p is None or p == 0:
            return None
        try:
            return float(((Decimal(str(c)) - Decimal(str(p)))
                          / Decimal(str(abs(p))))
                         .quantize(Decimal("0.000001")))
        except (InvalidOperation, ZeroDivisionError):
            return None

    eg = growth(current_profit, prior_np)
    if eg is not None:
        out["metrics"]["earnings_growth"] = eg
        out["unavailable"].pop("earnings_growth")
    rg = growth(current_income, prior_oi)
    if rg is not None:
        out["metrics"]["revenue_growth"] = rg
        out["unavailable"].pop("revenue_growth")
    return out


def verify_valuation_binding(record: dict[str, Any], *,
                             fundamentals_path: Any = None,
                             ohlcv_path: Any = None) -> dict[str, Any]:
    """Verify a valuation record's evidence bindings (CASE E).

    Recomputes SHA-256 of the attached financial-report and price files
    and compares them against the hashes recorded in ``inputs``. A
    price value modified without changing the financial evidence — or
    any evidence file swapped under a preserved hash — is reported as
    a mismatch.
    """
    import hashlib
    from pathlib import Path
    report = {"symbol": record.get("symbol"),
              "financial_hash_ok": None, "price_hash_ok": None,
              "mismatches": []}
    inputs = (record.get("inputs") or {})
    fsha = inputs.get("fundamentals_source_sha256")
    psha = inputs.get("price_source_sha256")
    # Every evidence binding recorded in inputs is REQUIRED: a missing
    # path for a bound hash is an incomplete-evidence failure, not a
    # skipped check (CASE A/B).
    if fsha and fundamentals_path is None:
        report["mismatches"].append("fundamentals_evidence_missing")
        report["financial_hash_ok"] = False
    elif fundamentals_path is not None:
        if not fsha:
            report["mismatches"].append("fundamentals_hash_absent")
            report["financial_hash_ok"] = False
        else:
            actual = hashlib.sha256(
                Path(fundamentals_path).read_bytes()).hexdigest()
            report["financial_hash_ok"] = actual == fsha
            if not report["financial_hash_ok"]:
                report["mismatches"].append("fundamentals_hash_mismatch")
    if psha and ohlcv_path is None:
        report["mismatches"].append("price_evidence_missing")
        report["price_hash_ok"] = False
    elif ohlcv_path is not None:
        if not psha:
            report["mismatches"].append("price_hash_absent")
            report["price_hash_ok"] = False
        else:
            actual = hashlib.sha256(
                Path(ohlcv_path).read_bytes()).hexdigest()
            report["price_hash_ok"] = actual == psha
            if not report["price_hash_ok"]:
                report["mismatches"].append("price_hash_mismatch")
    performed = [v for v in (report["financial_hash_ok"],
                             report["price_hash_ok"]) if v is not None]
    report["checks_performed"] = len(performed)
    # Empty checks can never authenticate (CASE A/B): at least one
    # binding must be verified, all bound evidence must be present,
    # and none may fail.
    report["authenticated"] = bool(performed) \
        and all(performed) and not report["mismatches"]
    return report


def verify_selected_price(record: dict[str, Any], ohlcv_path: Any,
                          *, as_of: Any) -> dict[str, Any]:
    """Independently reproduce the selected price from source bytes
    (CASE C): re-parse the OHLCV file, re-run ``pit_price`` and compare
    close/date against ``record['inputs']``. A modified selected price
    under unchanged source bytes fails authentication."""
    import csv, hashlib, io
    from pathlib import Path
    report = {"symbol": record.get("symbol"),
              "price_reproduced": None, "mismatches": []}
    path = Path(ohlcv_path)
    if not path.exists():
        report["mismatches"].append("ohlcv_file_missing")
        return report
    raw = path.read_bytes()
    inputs = record.get("inputs") or {}
    file_sha = hashlib.sha256(raw).hexdigest()
    if inputs.get("price_source_sha256") \
            and inputs["price_source_sha256"] != file_sha:
        report["mismatches"].append("ohlcv_file_hash_mismatch")
    rows = [{"date": r.get("Date"), "close": r.get("Close")}
            for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))]
    cutoff = _aware(as_of)
    if cutoff is None:
        report["mismatches"].append("invalid_as_of")
        return report
    price, pdate, _ = pit_price(rows, as_of=cutoff)
    report["recomputed"] = {"price": price, "price_date": pdate}
    if price is None:
        report["mismatches"].append("no_pit_eligible_price")
    elif inputs.get("price") is None \
            or abs(float(inputs["price"]) - price) > 1e-9 \
            or inputs.get("price_date") != pdate:
        report["mismatches"].append("selected_price_mismatch")
    report["price_reproduced"] = not report["mismatches"]
    return report


def reproduce_valuation_metrics(record: dict[str, Any]
                                ) -> dict[str, Any]:
    """Independently recompute every calculable metric from the bound
    inputs and compare against ``record['metrics']`` (CASE D): a
    modified P/E under unchanged evidence is detected."""
    from decimal import Decimal as D
    inputs = record.get("inputs") or {}
    metrics = record.get("metrics") or {}
    mismatches = []
    price = _num(inputs.get("price"))
    eps = _num(inputs.get("eps_annualized"))
    bvps = _num(inputs.get("book_value_per_share"))
    ibd = _num(inputs.get("interest_bearing_debt"))
    eq = None
    liab = None
    # equity/liabilities are not all carried in inputs; derive check
    # only for metrics whose inputs are bound.
    def expect(name, value):
        if value is None:
            return
        got = metrics.get(name)
        if got is None or abs(float(got) - float(value)) > 0.01:
            mismatches.append(name)
    if price and eps and eps > 0:
        expect("pe_ratio", price / eps)
        expect("earnings_yield", eps / price)
    if price and bvps and bvps > 0:
        expect("pb_ratio", price / bvps)
    return {"symbol": record.get("symbol"),
            "metrics_reproduced": not mismatches,
            "mismatches": mismatches}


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
                               available_at: str,
                               authenticated: bool = False
                               ) -> dict[str, Any]:
    """Shape a computed valuation record into the consumer contract.

    ``verified`` requires ALL of: a recognized valuation multiple, an
    explicit ``authenticated`` flag from independent reproduction
    (binding + selected-price + metric checks), and a verifiable
    financial publication timestamp. A record carrying only reported
    ratios, missing authentication, or absent publication evidence is
    ``insufficient`` — individual metrics remain usable for research
    but the package is never unrestricted-verified.
    """
    from .fundamental_evidence import VALUATION_METRICS
    period = normalize_reporting_period(record.get("reporting_period"))
    metrics = dict(record.get("metrics") or {})
    has_multiple = bool(set(metrics) & VALUATION_METRICS)
    computed = record.get("status") == "computed" and has_multiple
    completeness = record.get("completeness") or {}
    inputs = record.get("inputs") or {}
    publication_ok = bool(inputs.get("publication_timestamp_present"))
    verified = bool(computed and authenticated and publication_ok)
    return {
        "status": "verified" if verified else "insufficient",
        "trust_tier": "producer_manifest",
        "symbol": record.get("symbol"),
        "source_ids": [f"valuation-producer:{record.get('symbol')}",
                       "sharesansar-fundamentals"],
        "coverage": (str(completeness.get("coverage", 0.0))
                     if computed else "0.0"),
        "reporting_period": period,
        "available_at": available_at,
        "source_payload_sha256": source_payload_sha256,
        "metrics": metrics,
        "metric_kind": record.get("metric_kind") or {},
        "valuation_detail": {
            "unavailable": record.get("unavailable"),
            "inputs": record.get("inputs"),
            "timestamps": record.get("timestamps"),
            "completeness": completeness,
            "basis": record.get("valuation_multiple_basis"),
        },
    }
