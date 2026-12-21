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
    if event.get("status") != "confirmed":
        return False, "not_confirmed"
    return True, None


def _entitlement_base(p):
    """Record-date eligible shares: settled holdings only. Pending
    (unsettled T+2) shares carry no entitlement."""
    ent = p.get("settled_qty")
    return int(ent) if ent is not None else int(p["qty"])


def _iso_day(v):
    try:
        return date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


def apply_corporate_actions(*, positions, cash, events,
                            decision_time, marks=None):
    """Apply eligible CA events to a synthetic holdings book.

    Returns a new-state report; `positions` input is not mutated.
    """
    pos = {}
    for s, p in (positions or {}).items():
        if not isinstance(p, dict):
            continue
        row = {"qty": int(p["qty"]),
               "cost": _d(p.get("cost")) or Decimal(0)}
        for k in ("settled_qty", "pending_qty"):
            if p.get(k) is not None:
                row[k] = int(p[k])
        pos[s.upper()] = row
    cash_d = _d(cash)
    if cash_d is None:
        raise ValueError("cash_required")
    marks = marks or {}
    # T06: holdings may carry a settled/pending split — entitlements
    # accrue on RECORD-DATE settled holdings only; pending (unsettled
    # T+2) shares carry no entitlement until settlement.
    for p in pos.values():
        p.setdefault("settled_qty", p["qty"])
        p.setdefault("pending_qty", 0)

    applied, excluded, suspensions, flows = [], [], [], []
    for ev in events or []:
        ok, why = _visible(ev, decision_time)
        action_id = ev.get("action_id") if isinstance(ev, dict) else None
        typ = str(ev.get("action_type", "")).lower() if isinstance(ev, dict) else ""
        if not ok:
            excluded.append({"action_id": action_id, "reason": why})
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
        # Position/cash mutations occur on the ex-date, not when the
        # announcement becomes visible. Suspensions are informational and
        # may be reported ahead of their future start window.
        cutoff_dt = _time(decision_time)
        if typ != "trading_suspension":
            if exd := _iso_day(ex):
                if cutoff_dt is not None and exd > cutoff_dt.date():
                    excluded.append({"action_id": action_id,
                                     "reason": "not_yet_effective"})
                    continue
            else:
                excluded.append({"action_id": action_id,
                                 "reason": "effective_date_missing_or_invalid"})
                continue
        # T06: optional record/payment/subscription-window dates —
        # all must be valid ISO dates when supplied; record_date may
        # not post-date the ex date.
        rec_date = ev.get("record_date")
        pay_date = ev.get("payment_date")
        rd, pd_, exd = (_iso_day(rec_date), _iso_day(pay_date),
                        _iso_day(ex))
        if rec_date is not None and rd is None:
            excluded.append({"action_id": ev.get("action_id"),
                             "reason": "record_date_invalid"})
            continue
        if pay_date is not None and pd_ is None:
            excluded.append({"action_id": ev.get("action_id"),
                             "reason": "payment_date_invalid"})
            continue
        if rd is not None and exd is not None and rd > exd:
            excluded.append({"action_id": ev.get("action_id"),
                             "reason": "record_date_after_ex_date"})
            continue
        sub_s, sub_e = (_iso_day(ev.get("subscription_start")),
                        _iso_day(ev.get("subscription_end")))
        if (ev.get("subscription_start") is not None
                and sub_s is None) or            (ev.get("subscription_end") is not None and sub_e is None):
            excluded.append({"action_id": ev.get("action_id"),
                             "reason": "subscription_window_invalid"})
            continue
        if sub_s is not None and sub_e is not None and sub_s > sub_e:
            excluded.append({"action_id": ev.get("action_id"),
                             "reason": "subscription_window_invalid"})
            continue
        rec["record_date"] = str(rd) if rd else None
        rec["payment_date"] = str(pd_) if pd_ else None
        if sub_s is not None:
            rec["subscription_window"] = [str(sub_s), str(sub_e)]
            # ex-date must fall inside the subscription window
            if exd is not None and not (sub_s <= exd <= (sub_e or exd)):
                excluded.append({"action_id": ev.get("action_id"),
                                 "reason":
                                 "ex_date_outside_subscription_window"})
                continue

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
            # entitlement accrues on SETTLED (record-date eligible)
            # shares only; pending shares carry no entitlement
            ent = _entitlement_base(p)
            pend = int(p.get("pending_qty") or 0)
            rec["entitled_qty"] = ent
            new_qty_d = Decimal(ent) * mult
            whole = _floor_int(new_qty_d)
            frac = new_qty_d - whole
            cil = _cil(frac) if frac > 0 else Decimal(0)
            if frac > 0 and cil is None:
                excluded.append({"action_id": ev.get("action_id"),
                                 "reason":
                                 "fractional_entitlement_unpriced"})
                continue
            old_qty = p["qty"]
            p["qty"] = whole + pend
            p["settled_qty"] = whole
            if cil:
                cash_d += cil
                flows.append({"type": "cash_in_lieu", "symbol": sym,
                              "amount": _s(cil), "ex_date": ex})
            rec["price_adjustment_factor"] = _s(Decimal(1) / mult)
            rec["qty_before"], rec["qty_after"] = old_qty, p["qty"]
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
            ent = _entitlement_base(p)
            pend = int(p.get("pending_qty") or 0)
            rec["entitled_qty"] = ent
            new_qty_d = Decimal(ent) / f
            whole = _floor_int(new_qty_d)
            frac = new_qty_d - whole
            cil = _cil(frac) if frac > 0 else Decimal(0)
            if frac > 0 and cil is None:
                excluded.append({"action_id": ev.get("action_id"),
                                 "reason":
                                 "fractional_entitlement_unpriced"})
                continue
            old_qty = p["qty"]
            old_ent = ent
            p["qty"] = whole + pend
            p["settled_qty"] = whole
            # cost basis of kept shares preserved pro-rata over the
            # ENTITLED base; pending shares keep their basis
            if old_ent:
                total = Decimal(old_ent + pend)
                ent_cost = (p["cost"] * Decimal(old_ent) / total
                            if total else Decimal(0))
                pending_cost = p["cost"] - ent_cost
                kept = (ent_cost * Decimal(whole) / new_qty_d
                        if new_qty_d else Decimal(0))
                # pending shares keep their full basis untouched
                p["cost"] = kept + pending_cost
            if cil:
                cash_d += cil
                flows.append({"type": "cash_in_lieu", "symbol": sym,
                              "amount": _s(cil), "ex_date": ex})
            rec["price_adjustment_factor"] = _s(f)
            rec["qty_before"], rec["qty_after"] = old_qty, whole + pend
            applied.append({**rec, "status": "applied",
                            "effect": "reverse_split",
                            "fractional_cash_in_lieu": _s(cil)})

        elif typ == "cash_dividend":
            cps = _d(ev.get("cash_per_share"))
            if cps is None or cps < 0:
                excluded.append({"action_id": ev.get("action_id"),
                                 "reason": "dividend_amount_invalid"})
                continue
            ent = _entitlement_base(p)
            rec["entitled_qty"] = ent
            amount = Decimal(ent) * cps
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
            ent = _entitlement_base(p)
            pend = int(p.get("pending_qty") or 0)
            rec["entitled_qty"] = ent
            extra_d = Decimal(ent) * f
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
            p["settled_qty"] = ent + extra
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
            ent = _entitlement_base(p)
            pend = int(p.get("pending_qty") or 0)
            rec["entitled_qty"] = ent
            rec["pending_qty_carried"] = pend
            new_qty_d = Decimal(ent) * f
            whole = _floor_int(new_qty_d)
            frac = new_qty_d - whole
            # cash-in-lieu priced on the OLD symbol's ex mark
            cil = _cil(frac) if frac > 0 else Decimal(0)
            if frac > 0 and cil is None:
                excluded.append({"action_id": ev.get("action_id"),
                                 "reason":
                                 "fractional_entitlement_unpriced"})
                continue
            # Pending source shares cannot be assigned safely to the
            # successor security without an explicit settlement mapping.
            # Do not delete the source position or partially apply the merger.
            if pend:
                excluded.append({"action_id": ev.get("action_id"),
                                 "reason": "merger_pending_holdings_unresolved"})
                continue
            old_cost = p["cost"]
            del pos[sym]
            tgt = pos.setdefault(new_sym, {
                "qty": 0, "settled_qty": 0, "pending_qty": 0,
                "cost": Decimal(0)})
            target_pending = int(tgt.get("pending_qty") or 0)
            target_settled = int(tgt.get("settled_qty")
                                 if tgt.get("settled_qty") is not None
                                 else int(tgt["qty"]) - target_pending)
            tgt["qty"] = int(tgt["qty"]) + whole
            tgt["settled_qty"] = target_settled + whole
            tgt["pending_qty"] = target_pending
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
    """True when day falls inside a confirmed, valid suspension window."""
    sym = str(symbol).strip().upper()
    try:
        current = date.fromisoformat(str(day).strip()[:10])
    except (TypeError, ValueError):
        return True
    for item in suspensions or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("symbol", "")).strip().upper() != sym:
            continue
        try:
            start = date.fromisoformat(str(item.get("start_date")).strip()[:10])
            end = date.fromisoformat(str(item.get("end_date")).strip()[:10])
        except (TypeError, ValueError):
            return True
        if end < start or start <= current <= end:
            return True
    return False
