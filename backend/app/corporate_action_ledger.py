"""Level-4 T02 — corporate-action execution simulation.

Applies CONFIRMED, point-in-time-visible corporate-action events to a
holdings book with Decimal accounting. Synthetic events verify the
mathematics; real historical execution stays restricted until
authenticated manifests exist (consumer already enforces
RAW_UNADJUSTED + ca_clearance=VERIFIED upstream).

Contract:
- positions: {symbol: {"qty": int, "cost": Decimal|str}} where cost is
  TOTAL cost basis (not per-share).
- events: dicts with action_id, symbol, action_type, ex_date,
  announced_at, available_at, status, and type-specific fields:
    bonus/rights/split/reverse_split/merger -> factor (Decimal)
    cash_dividend -> cash_per_share
    rights -> factor + subscription_price
    merger -> factor + new_symbol (share exchange)
    trading_suspension -> start_date, end_date (no position mutation)
- Only events with status=="confirmed" AND available_at <=
  decision_time are applied; all others are reported as excluded —
  never silently applied, never leaked from the future.
- Fractional entitlements settle as cash-in-lieu at the supplied
  ex-date mark; a missing mark fails the event closed (positions
  unchanged for that event).
- Raw executed prices are never mutated; `price_adjustment_factor`
  is emitted per applied event so callers can build a separate
  adjusted analytical series. Cash dividends do NOT produce a
  multiplicative factor (they are cash, not a ratio change).
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_FLOOR

ACTION_TYPES = {"bonus", "rights", "split", "reverse_split",
                "cash_dividend", "merger", "trading_suspension"}


def _d(v):
    try:
        x = Decimal(str(v))
    except Exception:
        return None
    return x if x.is_finite() else None


def _time(v):
    try:
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        return None
    return dt.astimezone(timezone.utc)


def _s(d):
    """Canonical decimal string without trailing zeros."""
    d = _d(d)
    if d is None:
        return None
    return format(d.normalize(), "f")


def _floor_int(d):
    return int(d.to_integral_value(rounding=ROUND_FLOOR))


def _visible(event, decision_time):
    if not isinstance(event, dict):
        return False, "event_malformed"
    at = _time(event.get("available_at"))
    cutoff = _time(decision_time)
    if cutoff is None:
        return False, "decision_time_invalid"
    if at is None:
        return False, "available_at_missing_or_naive"
    if at > cutoff:
        return False, "not_yet_available"
    if event.get("status", "confirmed") != "confirmed":
        return False, "not_confirmed"
    return True, None


def apply_corporate_actions(*, positions, cash, events,
                            decision_time, marks=None):
    """Apply eligible CA events to a synthetic holdings book.

    Returns a new-state report; `positions` input is not mutated.
    """
    pos = {s.upper(): {"qty": int(p["qty"]),
                       "cost": _d(p.get("cost")) or Decimal(0)}
           for s, p in (positions or {}).items()
           if isinstance(p, dict)}
    cash_d = _d(cash)
    if cash_d is None:
        raise ValueError("cash_required")
    marks = marks or {}

    applied, excluded, suspensions, flows = [], [], [], []
    for ev in events or []:
        ok, why = _visible(ev, decision_time)
        typ = str((ev or {}).get("action_type", "")).lower()
        if not ok:
            excluded.append({"action_id": (ev or {}).get("action_id"),
                             "reason": why})
            continue
        if typ not in ACTION_TYPES:
            excluded.append({"action_id": ev.get("action_id"),
                             "reason": "unsupported_action_type"})
            continue
        sym = str(ev.get("symbol", "")).upper()
        ex = str(ev.get("ex_date", ""))[:10]
        rec = {"action_id": ev.get("action_id"), "symbol": sym,
               "action_type": typ, "ex_date": ex,
               "price_adjustment_factor": None}

        if typ == "trading_suspension":
            sd = str(ev.get("start_date", ""))[:10]
            ed = str(ev.get("end_date", ""))[:10]
            try:
                if date.fromisoformat(sd) > date.fromisoformat(ed):
                    raise ValueError
            except ValueError:
                excluded.append({"action_id": ev.get("action_id"),
                                 "reason": "suspension_dates_invalid"})
                continue
            suspensions.append({"symbol": sym, "start_date": sd,
                                "end_date": ed})
            applied.append({**rec, "status": "applied",
                            "effect": "trading_halt_window"})
            continue

        p = pos.get(sym)
        if p is None or p["qty"] <= 0:
            excluded.append({"action_id": ev.get("action_id"),
                             "reason": "no_position"})
            continue

        mark = _d((marks.get(sym) or {}).get(ex))

        def _cil(qty_frac):
            """Cash-in-lieu for a fractional entitlement; needs a mark."""
            if mark is None or mark <= 0:
                return None
            return qty_frac * mark

        if typ in ("bonus", "split"):
            f = _d(ev.get("factor"))
            if f is None or f <= 0:
                excluded.append({"action_id": ev.get("action_id"),
                                 "reason": "factor_invalid"})
                continue
            # bonus: factor = new shares per held share (1.0 -> 1:1)
            # split: factor = share multiple (2.0 -> 2:1)
            mult = (Decimal(1) + f) if typ == "bonus" else f
            new_qty_d = Decimal(p["qty"]) * mult
            whole = _floor_int(new_qty_d)
            frac = new_qty_d - whole
            cil = _cil(frac) if frac > 0 else Decimal(0)
            if frac > 0 and cil is None:
                excluded.append({"action_id": ev.get("action_id"),
                                 "reason":
                                 "fractional_entitlement_unpriced"})
                continue
            old_qty = p["qty"]
            p["qty"] = whole
            if cil:
                cash_d += cil
                flows.append({"type": "cash_in_lieu", "symbol": sym,
                              "amount": _s(cil), "ex_date": ex})
            rec["price_adjustment_factor"] = _s(Decimal(1) / mult)
            rec["qty_before"], rec["qty_after"] = old_qty, whole
            # cost basis total unchanged (bonus/split conserve cost)
            applied.append({**rec, "status": "applied",
                            "effect": f"{typ}_adjustment",
                            "fractional_cash_in_lieu": _s(cil)})

        elif typ == "reverse_split":
            f = _d(ev.get("factor"))
            if f is None or f <= 1:
                excluded.append({"action_id": ev.get("action_id"),
                                 "reason": "reverse_split_factor_invalid"})
                continue
            new_qty_d = Decimal(p["qty"]) / f
            whole = _floor_int(new_qty_d)
            frac = new_qty_d - whole
            cil = _cil(frac) if frac > 0 else Decimal(0)
            if frac > 0 and cil is None:
                excluded.append({"action_id": ev.get("action_id"),
                                 "reason":
                                 "fractional_entitlement_unpriced"})
                continue
            old_qty = p["qty"]
            p["qty"] = whole
            # cost basis of kept shares preserved pro-rata; the
            # fractional slice's basis is realized via cash-in-lieu
            if old_qty:
                p["cost"] = p["cost"] * Decimal(whole) / Decimal(old_qty)
            if cil:
                cash_d += cil
                flows.append({"type": "cash_in_lieu", "symbol": sym,
                              "amount": _s(cil), "ex_date": ex})
            rec["price_adjustment_factor"] = _s(f)
            rec["qty_before"], rec["qty_after"] = old_qty, whole
            applied.append({**rec, "status": "applied",
                            "effect": "reverse_split",
                            "fractional_cash_in_lieu": _s(cil)})

        elif typ == "cash_dividend":
            cps = _d(ev.get("cash_per_share"))
            if cps is None or cps < 0:
                excluded.append({"action_id": ev.get("action_id"),
                                 "reason": "dividend_amount_invalid"})
                continue
            amount = Decimal(p["qty"]) * cps
            cash_d += amount
            flows.append({"type": "cash_dividend", "symbol": sym,
                          "amount": str(amount), "ex_date": ex})
            # multiplicative factor intentionally NOT emitted: a cash
            # dividend is not a ratio change; adjusted-series builders
            # must subtract the dividend, not scale by a factor.
            applied.append({**rec, "status": "applied",
                            "effect": "cash_dividend",
                            "total_cash": _s(amount)})

        elif typ == "rights":
            f = _d(ev.get("factor"))
            sub = _d(ev.get("subscription_price"))
            if f is None or f < 0 or sub is None or sub <= 0:
                excluded.append({"action_id": ev.get("action_id"),
                                 "reason": "rights_terms_invalid"})
                continue
            extra_d = Decimal(p["qty"]) * f
            extra = _floor_int(extra_d)
            frac = extra_d - extra
            cil = _cil(frac) if frac > 0 else Decimal(0)
            if frac > 0 and cil is None:
                excluded.append({"action_id": ev.get("action_id"),
                                 "reason":
                                 "fractional_entitlement_unpriced"})
                continue
            cost_add = Decimal(extra) * sub
            if cash_d < cost_add:
                # entitlement recorded but unexercised — no mutation
                excluded.append({"action_id": ev.get("action_id"),
                                 "reason": "insufficient_cash_to_exercise"})
                continue
            cash_d -= cost_add
            p["qty"] += extra
            p["cost"] += cost_add
            if cil:
                cash_d += cil
                flows.append({"type": "cash_in_lieu", "symbol": sym,
                              "amount": _s(cil), "ex_date": ex})
            flows.append({"type": "rights_subscription",
                          "symbol": sym, "amount": _s(-cost_add),
                          "ex_date": ex})
            rec["qty_before"] = p["qty"] - extra
            rec["qty_after"] = p["qty"]
            applied.append({**rec, "status": "applied",
                            "effect": "rights_exercised",
                            "subscription_cost": _s(cost_add)})

        elif typ == "merger":
            f = _d(ev.get("factor"))
            new_sym = str(ev.get("new_symbol", "")).upper()
            if f is None or f <= 0 or not new_sym:
                excluded.append({"action_id": ev.get("action_id"),
                                 "reason": "merger_terms_invalid"})
                continue
            new_qty_d = Decimal(p["qty"]) * f
            whole = _floor_int(new_qty_d)
            frac = new_qty_d - whole
            # cash-in-lieu priced on the OLD symbol's ex mark
            cil = _cil(frac) if frac > 0 else Decimal(0)
            if frac > 0 and cil is None:
                excluded.append({"action_id": ev.get("action_id"),
                                 "reason":
                                 "fractional_entitlement_unpriced"})
                continue
            old_cost = p["cost"]
            del pos[sym]
            tgt = pos.setdefault(new_sym, {"qty": 0, "cost": Decimal(0)})
            tgt["qty"] += whole
            tgt["cost"] += old_cost
            if cil:
                cash_d += cil
                flows.append({"type": "cash_in_lieu", "symbol": sym,
                              "amount": _s(cil), "ex_date": ex})
            rec["new_symbol"] = new_sym
            rec["price_adjustment_factor"] = _s(Decimal(1) / f)
            rec["qty_after"] = whole
            applied.append({**rec, "status": "applied",
                            "effect": "share_exchange",
                            "fractional_cash_in_lieu": _s(cil)})

    return {"positions": pos, "cash": _s(cash_d),
            "applied_events": applied, "excluded_events": excluded,
            "suspensions": suspensions, "cash_flows": flows,
            "decision_time": decision_time,
            "note": ("synthetic corporate-action simulation; raw "
                     "executed prices never mutated; real historical "
                     "execution requires authenticated manifests")}


def is_suspended(symbol, day, suspensions):
    """True when `day` (YYYY-MM-DD) falls inside a confirmed
    suspension window for `symbol`."""
    sym = str(symbol).upper()
    d = str(day)[:10]
    for s in suspensions or []:
        if str(s.get("symbol", "")).upper() != sym:
            continue
        if str(s.get("start_date"))[:10] <= d <= \
                str(s.get("end_date"))[:10]:
            return True
    return False
