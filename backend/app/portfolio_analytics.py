"""Deterministic portfolio analytics, plans, alerts and export.

Every metric is derived only from the private transaction ledger or from
caller-supplied, explicitly verified evidence. Missing market evidence always
produces explicit unavailable/review-only statuses; nothing here fabricates
prices, valuations, sector membership or recommendations.
"""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import date, datetime, timezone
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from . import portfolio_service as service
from . import portfolio_evidence as evidence
from .private_paths import close_connection


@contextmanager
def _managed_connection():
    """Commit/rollback and always close the private SQLite handle.

    sqlite3.Connection.__exit__ does not close the descriptor. Leaving handles
    alive can make descriptor attribution ambiguous on the next guarded
    connection, and leaks private database descriptors over long sessions.
    """
    con = service._connect()
    try:
        with con:
            yield con
    finally:
        close_connection(con)


_SYMBOL = re.compile(r"[A-Z0-9]{1,20}")

ALERT_TYPES = {
    "price", "entry_zone", "target", "stop_loss", "breakout",
    "concentration", "data_staleness", "data_quality",
    "corporate_action", "market_risk",
}
# Alert types that can only be evaluated against verified external evidence.
EVIDENCE_ALERT_TYPES = {"price", "entry_zone", "target", "stop_loss", "breakout",
                        "corporate_action", "market_risk"}
LEDGER_ALERT_TYPES = {"concentration", "data_staleness", "data_quality"}

_HOLDING_PERIOD_BUCKETS = (
    (10, "t_plus_2_settlement"),
    (90, "swing_term"),
    (365, "positional_term"),
)


def _decimal(value, field: str, *, allow_zero: bool = False) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be a finite decimal") from exc
    if not result.is_finite() or result < 0 or (not allow_zero and result == 0):
        raise ValueError(f"{field} must be {'non-negative' if allow_zero else 'positive'} and finite")
    return result


def _iso_date(value: str, field: str = "date") -> str:
    text = str(value)
    try:
        parsed = date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"{field} must be YYYY-MM-DD") from exc
    if parsed.isoformat() != text:
        raise ValueError(f"{field} must be YYYY-MM-DD")
    return text


def _ensure_schema(con) -> None:
    con.executescript("""
        CREATE TABLE IF NOT EXISTS portfolio_alerts (
            id TEXT PRIMARY KEY,
            owner TEXT NOT NULL,
            portfolio_id TEXT NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
            alert_type TEXT NOT NULL,
            symbol TEXT,
            params TEXT NOT NULL,
            state TEXT NOT NULL DEFAULT 'active'
                CHECK(state IN ('active','paused','acknowledged')),
            cooldown_minutes INTEGER NOT NULL DEFAULT 0,
            last_fired_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_portfolio_alerts_owner
            ON portfolio_alerts(owner, portfolio_id, state);
        CREATE TABLE IF NOT EXISTS portfolio_alert_events (
            id TEXT PRIMARY KEY,
            alert_id TEXT NOT NULL REFERENCES portfolio_alerts(id) ON DELETE CASCADE,
            owner TEXT NOT NULL,
            portfolio_id TEXT NOT NULL,
            fired_at TEXT NOT NULL,
            payload TEXT NOT NULL,
            acknowledged_at TEXT,
            evaluation TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_portfolio_alert_events_alert
            ON portfolio_alert_events(alert_id, fired_at);
        CREATE TABLE IF NOT EXISTS portfolio_holding_plans (
            owner TEXT NOT NULL,
            portfolio_id TEXT NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
            symbol TEXT NOT NULL,
            plan TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            PRIMARY KEY(owner, portfolio_id, symbol)
        );
    """)


def _owns(con, owner: str, portfolio_id: str) -> bool:
    return con.execute(
        "SELECT 1 FROM portfolios WHERE id=? AND owner=? AND deleted_at IS NULL",
        (portfolio_id, owner)).fetchone() is not None


def _positions_with_dates(con, owner: str, portfolio_id: str) -> dict[str, dict]:
    """Position state plus first/last trade dates per symbol."""
    positions = service._calculate_positions(con, owner, portfolio_id)
    rows = con.execute(
        """SELECT symbol, MIN(trade_date) AS first_date, MAX(trade_date) AS last_date,
                  COUNT(*) AS trade_count
           FROM portfolio_transactions WHERE owner=? AND portfolio_id=?
           GROUP BY symbol""", (owner, portfolio_id)).fetchall()
    meta = {row["symbol"]: dict(row) for row in rows}
    for symbol, position in positions.items():
        position.update(meta.get(symbol, {}))
        position["trade_count"] = int(position.get("trade_count") or 0)
    return positions


def _verified_marks(marks, *, as_of: str | None = None,
                    database_path=None, record_provider=None,
                    quarantine_keys=evidence._UNSET,
                    security_master=evidence._UNSET) -> dict[str, dict]:
    """Resolve caller-supplied evidence identifiers through the trusted
    server-side evidence store. ``verified`` flags and raw prices supplied by
    the caller are never trusted; only resolved records produce marks."""
    result = {}
    if not isinstance(marks, dict):
        return result
    for symbol, value in marks.items():
        ticker = str(symbol).strip().upper()
        if not ticker:
            continue
        evidence_id = value.get("evidence_id") if isinstance(value, dict) else value
        resolved = evidence.resolve_price_mark(
            evidence_id, ticker, as_of=as_of, database_path=database_path,
            record_provider=record_provider,
            quarantine_keys=quarantine_keys, security_master=security_master)
        if resolved["status"] == "resolved":
            result[ticker] = {
                "price": resolved["price"],
                "as_of": resolved["as_of"],
                "evidence_id": resolved["record_id"] or resolved["evidence_id"],
                "source_id": resolved["source_id"],
            }
    return result


def _valuation(position: dict, marks: dict[str, dict]) -> dict:
    mark = marks.get(position["symbol"])
    if mark is None:
        return {"market_value": None, "unrealized_pnl": None,
                "valuation_status": "price_not_supplied",
                "valuation_evidence_id": None, "valuation_source_id": None,
                "valuation_as_of": None}
    price = Decimal(mark["price"])
    quantity = Decimal(position["quantity"])
    cost = Decimal(position["cost_basis"])
    market_value = price * quantity
    return {"market_value": str(market_value),
            "unrealized_pnl": str(market_value - cost),
            "valuation_status": "verified_mark_supplied",
            "valuation_evidence_id": mark["evidence_id"],
            "valuation_source_id": mark.get("source_id"),
            "valuation_as_of": mark["as_of"]}


def _holding_period(first_date: str | None, as_of: date) -> dict:
    if not first_date:
        return {"holding_days": None, "holding_period": "unknown"}
    days = (as_of - date.fromisoformat(first_date)).days
    if days < 0:
        return {"holding_days": days, "holding_period": "future_dated_review"}
    for limit, label in _HOLDING_PERIOD_BUCKETS:
        if days < limit:
            return {"holding_days": days, "holding_period": label}
    return {"holding_days": days, "holding_period": "long_term_investment"}


def _concentration(weights: list[Decimal]) -> dict:
    if not weights:
        return {"top1_weight": None, "top3_weight": None, "hhi": None,
                "concentration_label": "empty"}
    ordered = sorted(weights, reverse=True)
    top1 = ordered[0]
    top3 = sum(ordered[:3])
    hhi = sum(w * w for w in weights)  # weight as fraction; hhi in [0,1]
    if hhi >= Decimal("0.25"):
        label = "highly_concentrated_cost_basis"
    elif hhi >= Decimal("0.10"):
        label = "moderately_concentrated_cost_basis"
    else:
        label = "diversified_cost_basis"
    return {"top1_weight": str(top1), "top3_weight": str(top3),
            "hhi": str(hhi), "concentration_label": label}


def portfolio_dashboard(owner: str, portfolio_id: str, *,
                        marks=None, sector_map=None, as_of: str | None = None,
                        record_provider=None,
                        quarantine_keys=evidence._UNSET,
                        security_master=evidence._UNSET) -> dict | None:
    """Aggregate dashboard derived from the ledger plus optional verified marks.

    sector_map, when supplied by internal callers, must map symbol -> sector
    name; HTTP callers never supply it — sector exposure resolves only from
    verified effective-dated evidence records. Without resolvable
    memberships the sector exposure section reports unavailable.
    """
    today = date.fromisoformat(_iso_date(as_of)) if as_of else date.today()
    verified = _verified_marks(marks, as_of=today.isoformat(),
                               record_provider=record_provider,
                               quarantine_keys=quarantine_keys,
                               security_master=security_master)
    sector = {}
    if isinstance(sector_map, dict):
        sector = {str(k).strip().upper(): str(v) for k, v in sector_map.items()}
    with _managed_connection() as con:
        _ensure_schema(con)
        if not _owns(con, owner, portfolio_id):
            return None
        positions = _positions_with_dates(con, owner, portfolio_id)
        prefs = {row["symbol"]: dict(row) for row in con.execute(
            "SELECT symbol,horizon,risk_preference FROM portfolio_holding_preferences "
            "WHERE owner=? AND portfolio_id=?", (owner, portfolio_id)).fetchall()}
        tx_count = con.execute(
            "SELECT COUNT(*) AS n FROM portfolio_transactions WHERE owner=? AND portfolio_id=?",
            (owner, portfolio_id)).fetchone()["n"]

    total_basis = sum(Decimal(p["cost_basis"]) for p in positions.values())
    total_realized = sum(Decimal(p["realized_pnl"]) for p in positions.values())
    enriched = []
    weights = []
    sector_weights: dict[str, Decimal] = {}
    for symbol in sorted(positions):
        p = positions[symbol]
        weight = (Decimal(p["cost_basis"]) / total_basis) if total_basis > 0 else Decimal(0)
        weights.append(weight)
        sector_name = sector.get(symbol)
        if sector_name:
            sector_weights[sector_name] = sector_weights.get(sector_name, Decimal(0)) + weight
        period = _holding_period(p.get("first_date"), today)
        enriched.append({
            "symbol": symbol,
            "quantity": p["quantity"],
            "cost_basis": p["cost_basis"],
            "weight": str(weight),
            "realized_pnl": p["realized_pnl"],
            "first_trade_date": p.get("first_date"),
            "last_trade_date": p.get("last_date"),
            "trade_count": p["trade_count"],
            "holding_days": period["holding_days"],
            "holding_period": period["holding_period"],
            "sector": sector_name,
            "horizon": prefs.get(symbol, {}).get("horizon"),
            "risk_preference": prefs.get(symbol, {}).get("risk_preference"),
            "corporate_action_status": evidence.corporate_action_status(
                symbol, as_of=today.isoformat(),
                security_master=security_master)["status"],
            **_valuation(p, verified),
        })
    market_total = sum(Decimal(e["market_value"]) for e in enriched
                       if e["market_value"] is not None)
    valued_count = sum(1 for e in enriched if e["market_value"] is not None)
    unrealized_total = sum(Decimal(e["unrealized_pnl"]) for e in enriched
                           if e["unrealized_pnl"] is not None)
    if enriched and valued_count == len(enriched):
        valuation_state = "complete_verified_valuation"
    elif valued_count:
        valuation_state = "partial_verified_valuation"
    elif enriched:
        valuation_state = "cost_basis_only_valuation_unavailable"
    else:
        valuation_state = "empty_portfolio"
    return {
        "portfolio_id": portfolio_id,
        "as_of": today.isoformat(),
        "valuation_note": "Market value and unrealized P&L are computed only from "
                          "caller-supplied verified marks; positions without verified "
                          "marks remain UNKNOWN.",
        "totals": {
            "position_count": len(enriched),
            "transaction_count": tx_count,
            "cost_basis": str(total_basis),
            "realized_pnl": str(total_realized),
            # A partial verified sum is never presented as the complete
            # market value; it is reported separately with its coverage.
            "market_value": str(market_total) if valuation_state == "complete_verified_valuation" else None,
            "partial_market_value": str(market_total) if valuation_state == "partial_verified_valuation" else None,
            "unrealized_pnl": str(unrealized_total) if valuation_state == "complete_verified_valuation" else None,
            "partial_unrealized_pnl": str(unrealized_total) if valuation_state == "partial_verified_valuation" else None,
            "valuation_status": valuation_state,
            "valuation_coverage": f"{valued_count}/{len(enriched)}",
            "missing_price_count": len(enriched) - valued_count,
        },
        "concentration": _concentration(weights),
        "sector_exposure": {
            "status": "available" if sector else "unavailable_no_verified_sector_membership",
            "weights": {name: str(w) for name, w in sorted(sector_weights.items())},
            "unclassified_weight": str(sum(w for s, w in zip(sorted(positions), weights) if s not in sector)) if sector else None,
        },
        "positions": enriched,
        "analysis_scope": "ledger_derived_cost_basis_only",
        "recommendation": None,
    }


def holding_analysis(owner: str, portfolio_id: str, symbol: str, *,
                     marks=None, sector_map=None, as_of: str | None = None,
                     record_provider=None,
                     quarantine_keys=evidence._UNSET,
                     security_master=evidence._UNSET) -> dict | None:
    """Single-holding profile. Market-dependent fields stay unavailable without
    verified marks; nothing is inferred."""
    ticker = str(symbol).strip().upper()
    if not _SYMBOL.fullmatch(ticker):
        raise ValueError("symbol must be 1 to 20 uppercase letters or digits")
    dash = portfolio_dashboard(owner, portfolio_id, marks=marks, sector_map=sector_map, as_of=as_of, record_provider=record_provider,
                               quarantine_keys=quarantine_keys, security_master=security_master)
    if dash is None:
        return None
    position = next((p for p in dash["positions"] if p["symbol"] == ticker), None)
    if position is None:
        return {"symbol": ticker, "status": "no_recorded_position"}
    return {
        "symbol": ticker,
        "status": "recorded_position",
        "position": position,
        "evidence": {
            "valuation": position["valuation_status"],
            "corporate_actions": position["corporate_action_status"],
            "sector": "verified_membership_supplied" if position["sector"] else "unavailable",
        },
        "recommendation": None,
    }


def position_sizing(owner: str, portfolio_id: str, symbol: str, *,
                    target_weight, evidence_id=None,
                    scenario_price=None, record_provider=None,
                    as_of: str | None = None,
                    quarantine_keys=evidence._UNSET,
                    security_master=evidence._UNSET) -> dict | None:
    """Deterministic sizing math only.

    A verified quantity suggestion requires an ``evidence_id`` that resolves
    through the trusted evidence store to a price mark bound to this symbol.
    ``scenario_price`` is accepted only as an explicitly labeled hypothetical
    simulation and never produces a verified suggestion.
    """
    ticker = str(symbol).strip().upper()
    target = _decimal(target_weight, "target_weight")
    if target > 1:
        raise ValueError("target_weight must be a fraction between 0 and 1")
    dash = portfolio_dashboard(owner, portfolio_id)
    if dash is None:
        return None
    position = next((p for p in dash["positions"] if p["symbol"] == ticker), None)
    total_basis = Decimal(dash["totals"]["cost_basis"] or "0")
    current_basis = Decimal(position["cost_basis"]) if position else Decimal(0)
    desired_basis = total_basis * target
    delta_basis = desired_basis - current_basis
    result = {
        "symbol": ticker,
        "target_weight": str(target),
        "current_cost_basis": str(current_basis),
        "total_cost_basis": str(total_basis),
        "basis_delta": str(delta_basis),
        "status": "unavailable_no_verified_price",
        "suggested_quantity": None,
        "note": "Sizing uses recorded cost basis only; a verified mark price is "
                "required before any quantity suggestion is produced.",
    }
    resolved = None
    if evidence_id is not None:
        resolved = evidence.resolve_price_mark(
            evidence_id, ticker, as_of=as_of, record_provider=record_provider,
            quarantine_keys=quarantine_keys, security_master=security_master)
        if resolved["status"] != "resolved":
            result["status"] = "unavailable_evidence_unresolved"
            result["reason"] = resolved["reason"]
            return result
    elif scenario_price is not None:
        unit = _decimal(scenario_price, "scenario_price")
        qty = (delta_basis / unit).to_integral_value(rounding="ROUND_FLOOR")
        if qty < 0:
            qty = Decimal(0)
        result.update({
            "status": "hypothetical_simulation_not_verified",
            "suggested_quantity": str(int(qty)),
            "scenario_price": str(unit),
            "note": "Hypothetical scenario price supplied by the caller; not a "
                    "verified market valuation and not a recommendation.",
        })
        return result
    else:
        return result
    unit = Decimal(resolved["price"])
    qty = (delta_basis / unit).to_integral_value(rounding="ROUND_FLOOR")
    if qty < 0:
        qty = Decimal(0)
    result.update({
        "status": "verified_price_resolved_review_only",
        "suggested_quantity": str(int(qty)),
        "price": str(unit),
        "price_evidence_id": resolved["record_id"] or resolved["evidence_id"],
        "price_source_id": resolved["source_id"],
        "price_as_of": resolved["as_of"],
    })
    return result


# ---------- holding analysis plans ----------

def _validate_plan(plan) -> dict:
    if not isinstance(plan, dict):
        raise ValueError("plan must be an object")
    horizon = plan.get("horizon")
    if horizon is not None and horizon not in service.HOLDING_HORIZONS:
        raise ValueError("unsupported investment horizon")
    risk = plan.get("risk_preference")
    if risk is not None and risk not in service.HOLDING_RISK_PREFERENCES:
        raise ValueError("unsupported risk preference")
    scenarios = plan.get("scenarios", [])
    if not isinstance(scenarios, list) or len(scenarios) > 20:
        raise ValueError("scenarios must be a list of at most 20 entries")
    cleaned = []
    for item in scenarios:
        if not isinstance(item, dict):
            raise ValueError("each scenario must be an object")
        action = item.get("action")
        if action not in {"hold", "add", "reduce", "exit", "review"}:
            raise ValueError("scenario action must be hold/add/reduce/exit/review")
        entry = {"action": action,
                 "condition": str(item.get("condition", ""))[:500],
                 "confirmation": str(item.get("confirmation", ""))[:500]}
        for level in ("entry_level", "target_level", "downside_level"):
            if item.get(level) is not None:
                entry[level] = str(_decimal(item[level], level))
        cleaned.append(entry)
    thesis = str(plan.get("thesis", ""))[:2000]
    assumptions = plan.get("assumptions", [])
    if not isinstance(assumptions, list) or len(assumptions) > 20:
        raise ValueError("assumptions must be a list of at most 20 entries")
    return {"horizon": horizon, "risk_preference": risk, "thesis": thesis,
            "assumptions": [str(a)[:300] for a in assumptions], "scenarios": cleaned}


def set_holding_plan(owner: str, portfolio_id: str, symbol: str, plan) -> dict:
    ticker = str(symbol).strip().upper()
    if not _SYMBOL.fullmatch(ticker):
        raise ValueError("symbol must be 1 to 20 uppercase letters or digits")
    validated = _validate_plan(plan)
    now = datetime.now(timezone.utc).isoformat()
    with service._connect() as con:
        _ensure_schema(con)
        if not _owns(con, owner, portfolio_id):
            raise LookupError("portfolio not found")
        holding = con.execute(
            "SELECT 1 FROM portfolio_transactions WHERE owner=? AND portfolio_id=? AND symbol=? LIMIT 1",
            (owner, portfolio_id, ticker)).fetchone()
        if holding is None:
            raise LookupError("holding not found")
        con.execute("""INSERT INTO portfolio_holding_plans
            (owner,portfolio_id,symbol,plan,created_at,updated_at)
            VALUES (?,?,?,?,?,?)
            ON CONFLICT(owner,portfolio_id,symbol) DO UPDATE SET
            plan=excluded.plan,updated_at=excluded.updated_at""",
            (owner, portfolio_id, ticker, json.dumps(validated, sort_keys=True), now, now))
        row = con.execute(
            "SELECT plan,created_at,updated_at FROM portfolio_holding_plans "
            "WHERE owner=? AND portfolio_id=? AND symbol=?",
            (owner, portfolio_id, ticker)).fetchone()
    return {"symbol": ticker, "plan": json.loads(row["plan"]),
            "created_at": row["created_at"], "updated_at": row["updated_at"]}


def get_holding_plan(owner: str, portfolio_id: str, symbol: str) -> dict | None:
    ticker = str(symbol).strip().upper()
    with service._connect() as con:
        _ensure_schema(con)
        if not _owns(con, owner, portfolio_id):
            return None
        row = con.execute(
            "SELECT plan,created_at,updated_at FROM portfolio_holding_plans "
            "WHERE owner=? AND portfolio_id=? AND symbol=?",
            (owner, portfolio_id, ticker)).fetchone()
    if row is None:
        return None
    return {"symbol": ticker, "plan": json.loads(row["plan"]),
            "created_at": row["created_at"], "updated_at": row["updated_at"]}


# ---------- alerts ----------

def _validate_alert(alert_type: str, symbol, params) -> tuple[str | None, dict]:
    kind = str(alert_type).strip().lower()
    if kind not in ALERT_TYPES:
        raise ValueError(f"unsupported alert type; expected one of {sorted(ALERT_TYPES)}")
    ticker = None
    if kind in EVIDENCE_ALERT_TYPES - {"corporate_action", "market_risk"} or kind == "concentration":
        if symbol is None or not str(symbol).strip():
            raise ValueError("symbol is required for this alert type")
        ticker = str(symbol).strip().upper()
        if not _SYMBOL.fullmatch(ticker):
            raise ValueError("symbol must be 1 to 20 uppercase letters or digits")
    if params is None:
        params = {}
    if not isinstance(params, dict):
        raise ValueError("params must be an object")
    if len(json.dumps(params)) > 4000:
        raise ValueError("params too large")
    if kind in {"price", "target", "stop_loss", "entry_zone", "breakout"}:
        level = params.get("level")
        if level is not None:
            params = {**params, "level": str(_decimal(level, "level"))}
    if kind == "concentration":
        threshold = params.get("threshold")
        if threshold is not None:
            value = _decimal(threshold, "threshold")
            if value > 1:
                raise ValueError("concentration threshold must be a fraction between 0 and 1")
            params = {**params, "threshold": str(value)}
    if kind == "data_staleness":
        days = params.get("max_age_days")
        if days is not None:
            params = {**params, "max_age_days": int(_decimal(days, "max_age_days"))}
    if kind == "data_quality":
        params = {**params, "scope": str(params.get("scope", "portfolio"))[:50]}
    cooldown = params.pop("cooldown_minutes", None)
    return ticker, {"params": params, "cooldown_minutes": cooldown}


def create_alert(owner: str, portfolio_id: str, *, alert_type: str, symbol=None,
                 params=None) -> dict:
    ticker, extras = _validate_alert(alert_type, symbol, params)
    now = datetime.now(timezone.utc).isoformat()
    with service._connect() as con:
        _ensure_schema(con)
        if not _owns(con, owner, portfolio_id):
            raise LookupError("portfolio not found")
        alert_id = str(uuid4())
        con.execute("""INSERT INTO portfolio_alerts
            (id,owner,portfolio_id,alert_type,symbol,params,state,cooldown_minutes,
             created_at,updated_at)
            VALUES (?,?,?,?,?,?,'active',?,?,?)""",
            (alert_id, owner, portfolio_id, str(alert_type).strip().lower(), ticker,
             json.dumps(extras["params"], sort_keys=True),
             int(extras["cooldown_minutes"] or 0), now, now))
        row = con.execute("SELECT * FROM portfolio_alerts WHERE id=?", (alert_id,)).fetchone()
    return _alert(row)


def _alert(row) -> dict:
    return {"id": row["id"], "portfolio_id": row["portfolio_id"],
            "alert_type": row["alert_type"], "symbol": row["symbol"],
            "params": json.loads(row["params"]), "state": row["state"],
            "cooldown_minutes": row["cooldown_minutes"],
            "last_fired_at": row["last_fired_at"],
            "created_at": row["created_at"], "updated_at": row["updated_at"]}


def list_alerts(owner: str, portfolio_id: str, *, state: str | None = None) -> list[dict] | None:
    with service._connect() as con:
        _ensure_schema(con)
        if not _owns(con, owner, portfolio_id):
            return None
        if state is not None:
            rows = con.execute(
                "SELECT * FROM portfolio_alerts WHERE owner=? AND portfolio_id=? AND state=? "
                "ORDER BY created_at,id", (owner, portfolio_id, state)).fetchall()
        else:
            rows = con.execute(
                "SELECT * FROM portfolio_alerts WHERE owner=? AND portfolio_id=? "
                "ORDER BY created_at,id", (owner, portfolio_id)).fetchall()
    return [_alert(row) for row in rows]


def set_alert_state(owner: str, alert_id: str, state: str) -> dict | None:
    if state not in {"active", "paused", "acknowledged"}:
        raise ValueError("state must be active, paused or acknowledged")
    now = datetime.now(timezone.utc).isoformat()
    with service._connect() as con:
        _ensure_schema(con)
        row = con.execute("SELECT * FROM portfolio_alerts WHERE id=? AND owner=?",
                          (alert_id, owner)).fetchone()
        if row is None:
            return None
        con.execute("UPDATE portfolio_alerts SET state=?,updated_at=? WHERE id=?",
                    (state, now, alert_id))
        return _alert(con.execute("SELECT * FROM portfolio_alerts WHERE id=?",
                                  (alert_id,)).fetchone())


def acknowledge_event(owner: str, event_id: str) -> dict | None:
    now = datetime.now(timezone.utc).isoformat()
    with service._connect() as con:
        _ensure_schema(con)
        row = con.execute(
            "SELECT * FROM portfolio_alert_events WHERE id=? AND owner=?",
            (event_id, owner)).fetchone()
        if row is None:
            return None
        con.execute("UPDATE portfolio_alert_events SET acknowledged_at=? WHERE id=?",
                    (now, event_id))
        return {"id": event_id, "acknowledged_at": now}


def _evaluate_price_alert(alert: dict, mark: dict | None) -> tuple[str, dict]:
    if mark is None:
        return "unavailable", {"reason": "no_verified_mark_for_symbol"}
    price = Decimal(mark["price"])
    level = alert["params"].get("level")
    kind = alert["alert_type"]
    triggered = False
    if kind == "price" and level is not None:
        triggered = price >= Decimal(level)
    elif kind == "target" and level is not None:
        triggered = price >= Decimal(level)
    elif kind == "stop_loss" and level is not None:
        triggered = price <= Decimal(level)
    elif kind == "entry_zone" and level is not None:
        zone = alert["params"].get("zone_high")
        triggered = price <= Decimal(level) and (
            zone is None or price <= Decimal(zone))
    elif kind == "breakout":
        reference = alert["params"].get("reference_level")
        triggered = reference is not None and price > Decimal(reference)
    else:
        return "unavailable", {"reason": "alert_type_requires_level_or_reference"}
    return ("triggered" if triggered else "clear"), {
        "mark_price": mark["price"], "mark_as_of": mark["as_of"],
        "mark_evidence_id": mark["evidence_id"]}


def _evaluate_breakout(alert: dict, mark: dict | None, *, as_of: str,
                       record_provider, quarantine_keys, security_master
                       ) -> tuple[str, dict]:
    """Breakout is a crossing event, not a threshold: it requires a prior
    verified observation proving price was at/below the reference before the
    current mark crossed above it. A single price never implies a breakout."""
    if mark is None:
        return "unavailable", {"reason": "no_verified_mark_for_symbol"}
    params = alert["params"]
    reference = params.get("reference_level")
    prior_id = params.get("prior_evidence_id")
    if reference is None or prior_id is None:
        return "unavailable", {
            "reason": "breakout_requires_reference_level_and_prior_evidence_id"}
    prior = evidence.resolve_price_mark(
        prior_id, alert["symbol"], as_of=as_of,
        record_provider=record_provider,
        quarantine_keys=quarantine_keys, security_master=security_master)
    if prior["status"] != "resolved":
        return "unavailable", {"reason": "prior_observation_unresolved",
                               "prior_reason": prior["reason"]}
    current = Decimal(mark["price"])
    before = Decimal(prior["price"])
    ref = Decimal(reference)
    if before <= ref < current:
        return "triggered", {
            "mark_price": mark["price"], "mark_as_of": mark["as_of"],
            "mark_evidence_id": mark["evidence_id"],
            "prior_price": prior["price"], "prior_as_of": prior["as_of"],
            "prior_evidence_id": prior["record_id"] or prior["evidence_id"],
            "reference_level": str(ref)}
    return "clear", {
        "mark_price": mark["price"], "prior_price": prior["price"],
        "reference_level": str(ref),
        "crossing": "none" if before <= ref else "already_above_reference"}


def _evaluate_ledger_alert(alert: dict, positions: dict[str, dict],
                           total_basis: Decimal, today: date) -> tuple[str, dict]:
    kind = alert["alert_type"]
    params = alert["params"]
    if kind == "concentration":
        symbol = alert["symbol"]
        position = positions.get(symbol)
        if position is None or total_basis <= 0:
            return "clear", {"reason": "no_position"}
        weight = Decimal(position["cost_basis"]) / total_basis
        threshold = Decimal(params.get("threshold", "0.20"))
        return ("triggered" if weight >= threshold else "clear"), {
            "weight": str(weight), "threshold": str(threshold),
            "basis": "cost_basis_only"}
    if kind == "data_staleness":
        max_age = int(params.get("max_age_days", 30))
        newest = max((p.get("last_date") for p in positions.values() if p.get("last_date")), default=None)
        if newest is None:
            return "unavailable", {"reason": "no_transactions"}
        age = (today - date.fromisoformat(newest)).days
        return ("triggered" if age > max_age else "clear"), {
            "last_trade_date": newest, "age_days": age, "max_age_days": max_age}
    if kind == "data_quality":
        missing = [s for s, p in positions.items() if not p.get("cost_basis")]
        return ("triggered" if missing else "clear"), {
            "symbols_missing_cost_basis": missing}
    return "unavailable", {"reason": "ledger_rule_not_implemented"}


def evaluate_alerts(owner: str, portfolio_id: str, *, marks=None,
                    as_of: str | None = None,
                    record_provider=None,
                    quarantine_keys=evidence._UNSET,
                    security_master=evidence._UNSET) -> dict | None:
    """Evaluate active alerts once. Evidence-requiring alerts without verified
    marks report unavailable and never fire. Ledger-derived alerts always
    evaluate. Cooldowns suppress repeat events; every evaluation is logged."""
    today = date.fromisoformat(_iso_date(as_of)) if as_of else date.today()
    verified = _verified_marks(marks, as_of=today.isoformat(),
                               record_provider=record_provider,
                               quarantine_keys=quarantine_keys,
                               security_master=security_master)
    now = datetime.now(timezone.utc).isoformat()
    with service._connect() as con:
        _ensure_schema(con)
        if not _owns(con, owner, portfolio_id):
            return None
        alerts = [_alert(r) for r in con.execute(
            "SELECT * FROM portfolio_alerts WHERE owner=? AND portfolio_id=? AND state='active' "
            "ORDER BY created_at,id", (owner, portfolio_id)).fetchall()]
        positions = _positions_with_dates(con, owner, portfolio_id)
        total_basis = sum(Decimal(p["cost_basis"]) for p in positions.values())
        results = []
        for alert in alerts:
            kind = alert["alert_type"]
            evaluation_id = str(uuid4())
            if kind in EVIDENCE_ALERT_TYPES:
                mark = verified.get(alert["symbol"] or "")
                if kind == "breakout":
                    status, payload = _evaluate_breakout(alert, mark,
                        as_of=today.isoformat(), record_provider=record_provider,
                        quarantine_keys=quarantine_keys,
                        security_master=security_master)
                elif kind in {"corporate_action", "market_risk"}:
                    status, payload = ("unavailable",
                        {"reason": "requires_verified_external_evidence_feed"})
                else:
                    status, payload = _evaluate_price_alert(alert, mark)
            else:
                status, payload = _evaluate_ledger_alert(alert, positions, total_basis, today)
            event_id = None
            fired = status == "triggered"
            if fired:
                cooldown = alert["cooldown_minutes"]
                in_cooldown = False
                if alert["last_fired_at"] and cooldown:
                    try:
                        last = datetime.fromisoformat(alert["last_fired_at"])
                        in_cooldown = (datetime.now(timezone.utc) - last).total_seconds() < cooldown * 60
                    except ValueError:
                        in_cooldown = False
                if in_cooldown:
                    status = "cooldown"
                    fired = False
            if fired:
                con.execute("UPDATE portfolio_alerts SET last_fired_at=?,updated_at=? WHERE id=?",
                            (now, now, alert["id"]))
                event_id = evaluation_id
            con.execute("""INSERT INTO portfolio_alert_events
                (id,alert_id,owner,portfolio_id,fired_at,payload,acknowledged_at,evaluation)
                VALUES (?,?,?,?,?,?,NULL,?)""",
                (evaluation_id, alert["id"], owner, portfolio_id, now,
                 json.dumps(payload, sort_keys=True), status))
            if fired:
                from . import portfolio_notifications as notifications
                notifications.enqueue_alert_notification(
                    con, owner=owner, portfolio_id=portfolio_id,
                    alert_event_id=evaluation_id, alert_id=alert["id"],
                    alert_type=kind, symbol=alert["symbol"], payload=payload)
            results.append({"alert_id": alert["id"], "alert_type": kind,
                            "symbol": alert["symbol"], "status": status,
                            "event_id": event_id, "payload": payload})
    return {"portfolio_id": portfolio_id, "evaluated_at": now,
            "results": results,
            "note": "Evaluation uses only supplied verified marks and ledger data; "
                    "unavailable evidence never produces a trigger."}


def alert_history(owner: str, portfolio_id: str, *, alert_id: str | None = None) -> list[dict] | None:
    with service._connect() as con:
        _ensure_schema(con)
        if not _owns(con, owner, portfolio_id):
            return None
        if alert_id is not None:
            rows = con.execute(
                "SELECT * FROM portfolio_alert_events WHERE owner=? AND portfolio_id=? AND alert_id=? "
                "ORDER BY fired_at,id", (owner, portfolio_id, alert_id)).fetchall()
        else:
            rows = con.execute(
                "SELECT * FROM portfolio_alert_events WHERE owner=? AND portfolio_id=? "
                "ORDER BY fired_at,id", (owner, portfolio_id)).fetchall()
    return [{"id": r["id"], "alert_id": r["alert_id"], "fired_at": r["fired_at"],
             "evaluation": r["evaluation"], "payload": json.loads(r["payload"]),
             "acknowledged_at": r["acknowledged_at"]} for r in rows]


# ---------- export and reporting ----------

_CSV_DANGEROUS = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe(value):
    """Neutralize spreadsheet formula injection in exported cells.

    A leading ``=``, ``+``, ``-``, ``@``, tab or carriage return makes a
    spreadsheet evaluate the cell, so every such cell is quoted with an
    apostrophe and stays text.
    """
    if value is None:
        return ""
    text = str(value)
    if text.startswith(_CSV_DANGEROUS):
        return "'" + text
    return text


def export_transactions_csv(owner: str, portfolio_id: str) -> str | None:
    rows = service.portfolio_transactions(owner, portfolio_id)
    if rows is None:
        return None
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "portfolio_id", "symbol", "side", "quantity", "price",
                     "fees", "trade_date", "created_at"])
    for row in rows:
        writer.writerow([_csv_safe(row["id"]), _csv_safe(row["portfolio_id"]),
                         _csv_safe(row["symbol"]), _csv_safe(row["side"]),
                         _csv_safe(row["quantity"]), _csv_safe(row["price"]),
                         _csv_safe(row["fees"]), _csv_safe(row["trade_date"]),
                         _csv_safe(row["created_at"])])
    return buf.getvalue()


def export_positions_csv(owner: str, portfolio_id: str, *,
                         marks=None, sector_map=None,
                         as_of: str | None = None,
                         record_provider=None,
                         quarantine_keys=evidence._UNSET,
                         security_master=evidence._UNSET) -> str | None:
    dash = portfolio_dashboard(owner, portfolio_id, marks=marks, sector_map=sector_map,
                               as_of=as_of, record_provider=record_provider,
                               quarantine_keys=quarantine_keys,
                               security_master=security_master)
    if dash is None:
        return None
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["symbol", "quantity", "cost_basis", "weight", "realized_pnl",
                     "market_value", "unrealized_pnl", "valuation_status",
                     "first_trade_date", "last_trade_date", "holding_days",
                     "holding_period", "sector", "horizon", "risk_preference"])
    for p in dash["positions"]:
        writer.writerow([_csv_safe(p["symbol"]), _csv_safe(p["quantity"]),
                         _csv_safe(p["cost_basis"]), _csv_safe(p["weight"]),
                         _csv_safe(p["realized_pnl"]), _csv_safe(p["market_value"] or ""),
                         _csv_safe(p["unrealized_pnl"] or ""),
                         _csv_safe(p["valuation_status"]), _csv_safe(p["first_trade_date"] or ""),
                         _csv_safe(p["last_trade_date"] or ""),
                         _csv_safe(p["holding_days"] if p["holding_days"] is not None else ""),
                         _csv_safe(p["holding_period"]), _csv_safe(p["sector"] or ""),
                         _csv_safe(p["horizon"] or ""),
                         _csv_safe(p["risk_preference"] or "")])
    return buf.getvalue()


def portfolio_report(owner: str, portfolio_id: str, *, marks=None,
                     sector_map=None, as_of: str | None = None,
                     record_provider=None,
                     quarantine_keys=evidence._UNSET,
                     security_master=evidence._UNSET) -> dict | None:
    """Review-only portfolio report combining ledger aggregates, alerts state
    and explicit evidence caveats. Never a recommendation."""
    dash = portfolio_dashboard(owner, portfolio_id, marks=marks, sector_map=sector_map,
                               as_of=as_of, record_provider=record_provider,
                               quarantine_keys=quarantine_keys,
                               security_master=security_master)
    if dash is None:
        return None
    with service._connect() as con:
        _ensure_schema(con)
        alerts = con.execute(
            "SELECT state, COUNT(*) AS n FROM portfolio_alerts WHERE owner=? AND portfolio_id=? "
            "GROUP BY state", (owner, portfolio_id)).fetchall()
        plans = con.execute(
            "SELECT COUNT(*) AS n FROM portfolio_holding_plans WHERE owner=? AND portfolio_id=?",
            (owner, portfolio_id)).fetchone()["n"]
    return {
        "portfolio_id": portfolio_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dashboard": dash,
        "alerts": {row["state"]: row["n"] for row in alerts},
        "holding_plans": plans,
        "caveats": [
            "All figures derive from the private transaction ledger and "
            "caller-supplied verified marks only.",
            "Cost-basis concentration is not market exposure or a risk score.",
            "Unverified, stale or missing market evidence remains UNKNOWN.",
            "Corporate-action adjustments are not applied unless a verified "
            "event is recorded.",
            "This report is review-only and contains no recommendations.",
        ],
        "recommendation": None,
        "production_eligible": False,
    }
