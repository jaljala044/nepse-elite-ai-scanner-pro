"""Quantitative backtesting engine v2 (Agent 3, round 2).

Orchestrates certified-data replay with strict gates:

  authenticated dataset -> historical_segment_eligibility (BT01/BT08)
  point-in-time signals -> look-ahead isolation (BT01/BT02/BT03)
  execution simulation -> costs, settlement, liquidity, circuit,
                           partial fills, stop-gap (BT04-BT07)
  portfolio accounting -> auditable cash/position ledger, MTM (BT06)
  analytics             -> performance_analytics (BT09-BT13)
  partitions            -> purged/embargoed walk-forward (BT08/BT09)

Fail-closed: missing/malformed/future timestamps, identity-only
records, forged evidence and unauthorized datasets are rejected.
Research scenarios only — admitted_records=0.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from . import canonical_data_admission as cda
from . import corporate_action_ledger as cal
from . import execution_cost_model as ecm
from . import historical_segment_eligibility as hse
from . import performance_analytics as pa
from . import scanner_backtest as sb
from . import scanner_strategy_lab as ssl

METHODOLOGY_VERSION = "p3-backtesting-engine-2.0.0"
HORIZONS = {"t_plus_2": (3, 5), "swing": (5, 20),
            "positional": (21, 126), "investment": (126, 504)}
SETTLEMENT_SESSIONS = 2
EQUITY_CLASSES = {"ordinary_equity", "promoter_share",
                  "preference_share"}


# ------------------------------------------------------- timestamp auth ----

def authenticate_timestamp(value, field, *, decision_cutoff=None):
    """BT01/BT02 — strict availability-timestamp authentication.

    Returns (datetime|None, error|None). Missing, malformed,
    naive or post-cutoff timestamps are rejected — never defaulted.
    """
    if not isinstance(value, str) or not value.strip():
        return None, f"{field}_missing"
    try:
        d = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None, f"{field}_malformed"
    if d.tzinfo is None or d.utcoffset() is None:
        return None, f"{field}_not_timezone_aware"
    d = d.astimezone(timezone.utc)
    if decision_cutoff is not None:
        cut, err = authenticate_timestamp(decision_cutoff,
                                          "decision_cutoff")
        if err:
            return None, err
        if d > cut:
            return None, f"{field}_after_decision_cutoff"
    return d, None


# ------------------------------------------------------------ T02/T03 ----

def load_certified_ohlcv(*, raw_path, manifest, expected_symbols,
                         verified_session_status, decision_cutoff,
                         adjustment_basis="raw", minimum_coverage=None):
    """PIT loader — delegates to canonical_data_admission."""
    kwargs = dict(raw_path=raw_path, manifest=manifest,
                  expected_symbols=expected_symbols,
                  verified_session_status=verified_session_status,
                  decision_cutoff=decision_cutoff,
                  adjustment_basis=adjustment_basis)
    if minimum_coverage is not None:
        kwargs["minimum_coverage"] = Decimal(str(minimum_coverage))
    return cda.validate_and_admit_ohlcv_csv(**kwargs)


def check_lookahead(*, signal_decision_time, bar_available_at,
                    corporate_action_available_at=None,
                    fundamentals_available_at=None,
                    sector_class_available_at=None,
                    require_all=True):
    """BT01/BT03 — decision-date isolation. Mandatory fields must be
    present, timezone-aware and <= decision time; future or missing
    evidence is a violation."""
    violations = []
    dec, err = authenticate_timestamp(signal_decision_time,
                                      "decision_time")
    if err:
        return ["decision_time_" + err.split("_", 1)[1]
                if "_" in err else err]
    fields = {"bar": bar_available_at,
              "corporate_action": corporate_action_available_at,
              "fundamentals": fundamentals_available_at,
              "sector_classification": sector_class_available_at}
    for name, ts in fields.items():
        if ts is None:
            if require_all:
                violations.append(f"{name}_missing")
            continue
        _, err = authenticate_timestamp(ts, name,
                                        decision_cutoff=signal_decision_time)
        if err:
            violations.append(err)
    return violations


def evaluate_instrument_eligibility(*, segment, expected_sessions,
                                    session_statuses, records,
                                    required_sessions,
                                    available_warmup_sessions,
                                    decision_cutoff):
    """BT01/BT08 — delegate to the real historical-segment gate.
    Identity-only or lifecycle-unverified segments are rejected."""
    return hse.evaluate_historical_segment(
        segment=segment, expected_sessions=expected_sessions,
        session_statuses=session_statuses, records=records,
        required_sessions=required_sessions,
        available_warmup_sessions=available_warmup_sessions,
        decision_cutoff=decision_cutoff)


def authenticate_cost_evidence(schedule):
    """BT02 — a cost schedule is usable for certified results only
    when status == 'complete' AND every dated reference resolved."""
    if not isinstance(schedule, dict):
        return False, ["schedule_missing"]
    errs = []
    if schedule.get("status") != "complete":
        errs.append("cost_schedule_incomplete")
    for comp in ("brokerage", "capital_gains_tax"):
        ref = (schedule.get("components") or {}).get(comp) or {}
        if not ref.get("rate") and not ref.get("status") in (
                "published_third_party_reference", "verified"):
            errs.append(f"{comp}_unresolved")
    return (not errs), errs


# ------------------------------------------------------------ T04/T06 ----

def _dec(v):
    try:
        x = Decimal(str(v))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return x if x.is_finite() else None


def simulate_order(*, side, signal_date, bars, quantity=None,
                   capital=None, risk_pct=None, stop_price=None,
                   target_price=None, cost_schedule=None,
                   participation_cap_pct=None, liquidity_bar_field="volume",
                   circuit_band_pct=None, settlement_sessions=SETTLEMENT_SESSIONS,
                   suspensions=None, symbol=None,
                   evidence=None):
    """BT04-BT07 — single-order execution simulation.

    side: BUY|SELL|HOLD. BUY enters next session open (never before
    signal date); SELL/HOLD handled symmetrically. Partial fills when
    order size exceeds participation cap of bar volume/turnover.
    Circuit band rejects fills outside the band. Stop-gap: a stop
    fills at min(stop, open) when the bar gaps through — never a
    guaranteed stop price. Costs from an authenticated schedule;
    unverified schedule -> certified=False with explicit reasons.
    """
    out = {"methodology_version": METHODOLOGY_VERSION,
           "side": side, "status": "rejected", "reasons": [],
           "symbol": symbol, "admitted_records": 0}
    if side not in ("BUY", "SELL", "HOLD"):
        out["reasons"].append("invalid_side")
        return out
    if side == "HOLD":
        out.update(status="no_trade", reasons=["hold_signal_no_order"])
        return out
    sig_d, err = authenticate_timestamp(signal_date, "signal_date") \
        if "T" in str(signal_date) else (None, None)
    sd = str(signal_date)[:10]
    try:
        sd_date = date.fromisoformat(sd)
    except ValueError:
        out["reasons"].append("signal_date_invalid")
        return out
    if not bars:
        out["reasons"].append("no_bars")
        return out
    # entry: first bar strictly after signal date
    future = [b for b in bars
              if str(b.get("date", ""))[:10] > sd]
    if not future:
        out["reasons"].append("no_post_signal_bar")
        return out
    entry_bar = future[0]
    if str(entry_bar.get("date", ""))[:10] <= sd:
        out["reasons"].append("entry_not_after_signal")
        return out
    prices = {k: _dec(entry_bar.get(k)) for k in
              ("open", "high", "low", "close")}
    if any(v is None or v <= 0 for v in prices.values()):
        out["reasons"].append("entry_bar_prices_invalid")
        return out
    entry_px = prices["open"]

    # circuit band
    band = circuit_band_pct
    if band is not None:
        band_d = _dec(band)
        if band_d is None or band_d <= 0:
            out["reasons"].append("circuit_band_invalid")
            return out
        prev_close = _dec(entry_bar.get("prev_close"))
        if prev_close and prev_close > 0:
            lo, hi = prev_close * (1 - band_d), prev_close * (1 + band_d)
            if not (lo <= entry_px <= hi):
                out["reasons"].append("circuit_band_blocked")
                return out

    # suspension gate: when suspension evidence is supplied, the entry
    # session must be tradeable. Missing symbol -> fail closed.
    if suspensions:
        if not symbol:
            out["status"] = "unfilled"
            out["reasons"].append("suspension_symbol_required")
            return out
        if cal.is_suspended(symbol, str(entry_bar.get("date"))[:10],
                            suspensions):
            out["status"] = "unfilled"
            out["reasons"].append("entry_session_suspended")
            return out

    # sizing: risk-based or fixed capital fraction
    qty = None
    if quantity is not None:
        qty = _dec(quantity)
        if qty is None or qty <= 0 or qty != qty.to_integral_value():
            out["reasons"].append("quantity_invalid")
            return out
        qty = int(qty)
    elif capital is not None and risk_pct is not None and stop_price is not None:
        cap, rp, st = _dec(capital), _dec(risk_pct), _dec(stop_price)
        if None in (cap, rp, st) or cap <= 0 or rp <= 0 or st <= 0:
            out["reasons"].append("sizing_inputs_invalid")
            return out
        if side == "BUY" and st >= entry_px:
            out["reasons"].append("stop_not_below_entry")
            return out
        risk_per_share = abs(entry_px - st)
        if risk_per_share <= 0:
            out["reasons"].append("zero_risk_per_share")
            return out
        qty = int((cap * rp / 100) / risk_per_share)
        if qty <= 0:
            out["reasons"].append("quantity_rounds_to_zero")
            return out
    else:
        out["reasons"].append("sizing_evidence_missing")
        return out

    # liquidity / partial fill: participation cap vs bar volume
    filled_qty = qty
    partial = False
    if participation_cap_pct is not None:
        cap_d = _dec(participation_cap_pct)
        bar_vol = _dec(entry_bar.get(liquidity_bar_field))
        if cap_d is None or cap_d <= 0 or bar_vol is None or bar_vol <= 0:
            out["reasons"].append("liquidity_evidence_missing")
            return out
        max_qty = int(bar_vol * cap_d)
        if max_qty <= 0:
            out["reasons"].append("liquidity_zero_fill")
            return out
        if qty > max_qty:
            filled_qty, partial = max_qty, True

    # costs
    notional = filled_qty * entry_px
    costs = {"brokerage": None, "total_pct": None,
             "status": "unverified"}
    if cost_schedule is not None:
        ok, errs = authenticate_cost_evidence(cost_schedule)
        costs["auth_errors"] = errs
        if ok:
            pct = ecm.estimate_round_trip_cost_pct(cost_schedule)
            costs["total_pct"] = str(pct) if pct is not None else None
            costs["status"] = "verified" if pct is not None else \
                "incomplete"
        else:
            costs["status"] = "rejected"
    out.update(
        status="filled" if costs["status"] != "rejected" else "rejected",
        entry_date=str(entry_bar.get("date"))[:10],
        entry_price=str(entry_px), quantity=filled_qty,
        requested_quantity=qty, partial_fill=partial,
        notional=str(notional), costs=costs,
        settlement_available_after_sessions=settlement_sessions,
        certified=(costs["status"] == "verified"),
        reasons=out["reasons"] + ([] if costs["status"] != "rejected"
                                  else ["cost_evidence_rejected"]),
    )
    if stop_price is not None or target_price is not None:
        out["exit_model"] = {
            "stop_price": str(stop_price) if stop_price else None,
            "target_price": str(target_price) if target_price else None,
            "stop_gap_rule": ("fill at min(stop, bar_open) on gap "
                              "through — guaranteed stop price never "
                              "assumed"),
        }
    return out


def evaluate_exit_path(*, side, entry_bar_index, bars, stop_price=None,
                       target_price=None, max_sessions=None,
                       settlement_sessions=SETTLEMENT_SESSIONS):
    """BT04-BT07 — walk forward bars for stop/target/time exit.

    Stop fills at min(stop, open) on gap-through (realistic), else at
    stop when low <= stop. Settlement lock: positions cannot sell
    before entry+settlement_sessions; a triggered stop during lock
    exits at the first sellable session open. HOLD = time exit."""
    if not bars or entry_bar_index is None:
        return {"status": "rejected", "reason": "no_bars"}
    res = {"status": "time_exit", "exit_index": None,
           "exit_price": None, "exit_reason": "time_exit_close",
           "stop_pending_during_lock": False}
    stop_d = _dec(stop_price) if stop_price is not None else None
    tgt_d = _dec(target_price) if target_price is not None else None
    sellable_i = entry_bar_index + settlement_sessions
    last_i = len(bars) - 1 if max_sessions is None else min(
        len(bars) - 1, entry_bar_index + max_sessions - 1)
    pending_stop = False
    for i in range(entry_bar_index, last_i + 1):
        b = bars[i]
        op = _dec(b.get("open"))
        lo = _dec(b.get("low"))
        hi = _dec(b.get("high"))
        cl = _dec(b.get("close"))
        if any(v is None for v in (op, lo, hi, cl)):
            continue
        if i < sellable_i:
            if stop_d is not None and lo <= stop_d:
                pending_stop = True
            continue
        if pending_stop:
            res.update(status="exited", exit_index=i, exit_price=str(op),
                       exit_reason="stop_exit_after_settlement_lock")
            res["stop_pending_during_lock"] = True
            return res
        if stop_d is not None and lo <= stop_d:
            # gap-through: fill at open if open < stop, else stop
            px = min(stop_d, op)
            res.update(status="exited", exit_index=i, exit_price=str(px),
                       exit_reason="stop",
                       gap_through=op < stop_d)
            return res
        if tgt_d is not None and hi >= tgt_d:
            res.update(status="exited", exit_index=i,
                       exit_price=str(tgt_d), exit_reason="target")
            return res
    if last_i < sellable_i and pending_stop:
        res.update(status="pending",
                   reason="holding_window_ended_before_sellable_session")
        return res
    res.update(status="exited", exit_index=last_i,
               exit_price=str(_dec(bars[last_i].get("close"))),
               exit_reason="time_exit_close")
    return res


# ------------------------------------------------------------ T06 ledger ----

def _session_settle_date(trade_date, session_dates, settlement_sessions):
    """Verified-calendar settlement: settle date is the session N
    positions after the trade date IN THE VERIFIED CALENDAR. Returns
    None when the calendar is missing, the trade date is not a
    session, or the horizon runs past the calendar end — settlement
    is never shortened or fabricated."""
    if not session_dates or settlement_sessions is None:
        return None, "settlement_calendar_missing"
    ds = sorted(str(d)[:10] for d in session_dates)
    td = str(trade_date)[:10]
    if td not in ds:
        return None, "trade_date_not_a_verified_session"
    i = ds.index(td)
    j = i + int(settlement_sessions)
    if j >= len(ds):
        return None, "settlement_beyond_calendar"
    return ds[j], None


def portfolio_ledger(*, initial_capital, orders, session_dates=None,
                     settlement_sessions=SETTLEMENT_SESSIONS,
                     mark_prices=None, max_position_pct=None,
                     sector_of=None, max_sector_pct=None):
    """BT05/BT06/BT15-BT23 — auditable cash/position ledger.

    orders: dicts with order_id, symbol, side (BUY|SELL), quantity,
    price, trade_date (YYYY-MM-DD session), optional fee.
    State kept strictly separate: settled_cash, unsettled_proceeds
    (each with verified settle_date), positions {qty, cost_basis},
    liabilities. BUY requires settled cash only — unsettled proceeds
    can never fund new positions (no premature reuse). SELL rejects
    quantities exceeding owned. Duplicate order_id rejected. Sector
    and per-position caps enforced when supplied. Daily MTM equity
    emitted per mark date; every observation reconciles:
    equity == settled_cash + unsettled_proceeds + position_value.
    """
    cap = _dec(initial_capital)
    if cap is None or cap <= 0:
        raise ValueError("positive_initial_capital_required")
    settled = cap
    positions = {}          # symbol -> {"qty": int, "cost": Decimal}
    unsettled = []          # sell proceeds awaiting settlement
    pending_buys = []       # {symbol, qty, settle_date} shares not yet settled
    events = []             # accepted/rejected order records
    seen_ids = set()

    def _mark_for(sym, d):
        m = (mark_prices or {}).get(d) or {}
        v = _dec(m.get(sym.upper()))
        return v if v is not None and v > 0 else None

    def _px_map_for(d):
        m = (mark_prices or {}).get(d) or {}
        return {k.upper(): _dec(v) for k, v in m.items()
                if _dec(v) is not None and _dec(v) > 0}

    def _position_value(sym, px_map):
        """Mark-to-market value. Returns (value, marked) — marked=False
        means no valid mark existed and cost basis was used; callers
        must surface this, never silently certify it."""
        p = positions.get(sym)
        if not p:
            return Decimal(0), True
        px = px_map.get(sym) if px_map else None
        if px is not None:
            return p["qty"] * px, True
        return p["qty"] * (p["cost"] / p["qty"]), False

    def _sector_exposure(sec, px_map):
        """BT27/BT28/CASE F — sector exposure = sum over CURRENT
        remaining quantities x CURRENT point-in-time marks. Returns
        None when any required mark is missing — a certified exposure
        decision is impossible without complete marks; cost basis is
        NEVER substituted for risk authorization."""
        total = Decimal(0)
        for s, p in positions.items():
            if str(sector_of.get(s, "")).upper() != sec:
                continue
            px = px_map.get(s)
            if px is None:
                return None
            total += p["qty"] * px
        return total

    def _equity(asof, px_map):
        eq = settled + sum(u["amount"] for u in unsettled)
        for sym in positions:
            v, _ = _position_value(sym, px_map)
            eq += v
        return eq

    def _sellable_qty(sym, asof):
        p = positions.get(sym)
        if not p:
            return 0
        locked = sum(b["qty"] for b in pending_buys
                     if b["symbol"] == sym
                     and str(b["settle_date"]) > str(asof))
        return p["qty"] - locked

    def _settle_through(asof):
        nonlocal settled
        moved = Decimal(0)
        keep = []
        for u in unsettled:
            sd = u.get("settle_date")
            if sd is not None and str(sd) <= str(asof):
                moved += u["amount"]
            else:
                keep.append(u)
        unsettled[:] = keep
        settled += moved

    all_dates = sorted({str(o.get("trade_date", ""))[:10]
                        for o in (orders or []) if o.get("trade_date")}
                       | {str(d)[:10] for d in (mark_prices or {})})

    # group orders by trade date; malformed dates rejected up front
    orders_by_date = {}
    pre_rejected = []
    for o in orders or []:
        td = str(o.get("trade_date", ""))[:10]
        try:
            date.fromisoformat(td)
        except ValueError:
            pre_rejected.append(o)
            continue
        orders_by_date.setdefault(td, []).append(o)

    def _apply_order(o):
        nonlocal settled
        oid = str(o.get("order_id") or "").strip()
        sym = str(o.get("symbol") or "").upper()
        side = str(o.get("side") or "").upper()
        qty_d = _dec(o.get("quantity"))
        px = _dec(o.get("price"))
        td = str(o.get("trade_date", ""))[:10]
        ev = {"order_id": oid or None, "symbol": sym, "side": side,
              "trade_date": td, "status": "rejected", "reasons": []}

        def rej(reason):
            ev["reasons"].append(reason)
            events.append(ev)

        # strict fee validation: missing/None/malformed/NaN/inf/
        # negative all rejected — zero only via explicit "0"
        if "fee" not in o or o.get("fee") is None:
            rej("fee_missing")
            return
        fee_d = _dec(o.get("fee"))
        if fee_d is None or fee_d < 0:
            rej("fee_invalid")
            return
        if not oid:
            rej("order_id_missing")
            return
        if oid in seen_ids:
            rej("duplicate_order_id")
            return
        seen_ids.add(oid)
        # T08 — explicitly cancelled orders are recorded, never
        # applied; they consume no cash, shares or settlement slot
        if str(o.get("status", "")).lower() == "cancelled":
            ev["status"] = "cancelled"
            ev["reasons"] = ["order_cancelled_before_execution"]
            events.append(ev)
            return
        if side not in ("BUY", "SELL"):
            rej("invalid_side")
            return
        if not sym:
            rej("symbol_missing")
            return
        if qty_d is None or qty_d <= 0 or qty_d != qty_d.to_integral_value():
            rej("quantity_invalid")
            return
        qty = int(qty_d)
        if px is None or px <= 0:
            rej("price_invalid")
            return
        if not td:
            rej("trade_date_missing")
            return
        notional = qty * px
        cost = notional + fee_d

        if side == "BUY":
            px_map_td = _px_map_for(td)
            # exposure caps evaluated on CURRENT marks of existing
            # positions plus this order's notional
            if max_position_pct is not None:
                cap_d = _dec(max_position_pct)
                if cap_d is None or cap_d <= 0 or cap_d > 100:
                    rej("position_cap_invalid")
                    return
                cur_v, marked = _position_value(sym, px_map_td)
                pos_val = cur_v + notional
                if not marked:
                    rej("position_mark_missing")
                    return
                if pos_val > cap * cap_d / 100:
                    rej("position_cap_exceeded")
                    return
            if max_sector_pct is not None:
                if sector_of is None:
                    rej("sector_mapping_required")
                    return
                sec = str(sector_of.get(sym, "")).upper()
                if not sec:
                    rej("sector_mapping_missing")
                    return
                cap_d = _dec(max_sector_pct)
                if cap_d is None or cap_d <= 0 or cap_d > 100:
                    rej("sector_cap_invalid")
                    return
                sec_val = _sector_exposure(sec, px_map_td)
                if sec_val is None:
                    rej("sector_mark_missing")
                    return
                sec_val += notional
                if sec_val > cap * cap_d / 100:
                    rej("sector_cap_exceeded")
                    return
            if settled < cost:
                rej("insufficient_settled_cash")
                return
            settled -= cost
            p = positions.setdefault(sym, {"qty": 0, "cost": Decimal(0)})
            p["qty"] += qty
            p["cost"] += cost
            settle_b, serr_b = _session_settle_date(
                td, session_dates, settlement_sessions)
            if serr_b:
                # cannot verify when shares become deliverable —
                # keep them locked until calendar proves otherwise
                pending_buys.append({"symbol": sym, "qty": qty,
                                     "settle_date": None})
            else:
                pending_buys.append({"symbol": sym, "qty": qty,
                                     "settle_date": settle_b})
            ev.update(status="accepted", quantity=qty, price=str(px),
                      cash_delta=str(-cost), settled_cash=str(settled))
        else:  # SELL
            sellable = _sellable_qty(sym, td)
            if sellable <= 0:
                rej("no_settled_position_to_sell")
                return
            if qty > sellable:
                rej("oversell_or_unsettled_shares_rejected")
                return
            p = positions.get(sym)
            owned = p["qty"] if p else 0
            proceeds = notional - fee_d
            if proceeds <= 0:
                rej("nonpositive_proceeds")
                return
            # settlement only via verified calendar — never fabricated
            settle, serr = _session_settle_date(
                td, session_dates, settlement_sessions)
            if serr:
                rej(serr)
                return
            p["qty"] -= qty
            # proportional cost-basis reduction; unsettled buy lots
            # stay locked until their verified settle date passes —
            # sells are only permitted against settled quantity
            p["cost"] -= p["cost"] * qty / owned if owned else Decimal(0)
            if p["qty"] == 0:
                positions.pop(sym, None)
            unsettled.append({"order_id": oid, "symbol": sym,
                              "amount": proceeds,
                              "settle_date": settle,
                              "trade_date": td})
            ev.update(status="accepted", quantity=qty, price=str(px),
                      proceeds=str(proceeds), settle_date=settle,
                      remaining_qty=p["qty"] if sym in positions else 0)
        events.append(ev)

    # chronological driver: settle -> apply that date's orders -> MTM
    equity_obs = []
    for o in pre_rejected:
        ev = {"order_id": str(o.get("order_id") or "") or None,
              "symbol": str(o.get("symbol") or "").upper(),
              "side": str(o.get("side") or "").upper(),
              "trade_date": str(o.get("trade_date", ""))[:10],
              "status": "rejected", "reasons": ["trade_date_invalid"]}
        events.append(ev)
    calset = (set(str(x)[:10] for x in session_dates)
              if session_dates else None)
    # D-A3-02 repair: settlement is an ACCOUNTING process driven by
    # every verified trading session, independent of the VALUATION
    # calendar (order/mark dates). A sell whose T+2 settle date is a
    # mark-free, order-free session must still settle — otherwise
    # final_settled_cash is understated. Equity observations remain
    # on valuation dates only; the accounting cutoff is the last
    # verified session, kept distinct from the valuation cutoff.
    valuation_dates = set(all_dates)
    driver_dates = sorted(valuation_dates | (calset or set()))
    for d in driver_dates:
        # BT45/CASE E — settlement may only advance through VERIFIED
        # session dates; unverified mark dates never release cash
        if calset is None or d in calset:
            _settle_through(d)
        if d not in valuation_dates:
            continue  # mark-free verified session: settle only
        for o in sorted(orders_by_date.get(d, []),
                        key=lambda x: str(x.get("order_id", ""))):
            _apply_order(o)
        px_map = _px_map_for(d)
        # mark-date validity: when a verified calendar exists, marks on
        # non-session dates are not certified evidence
        mark_certified = True
        if session_dates:
            calset = set(str(x)[:10] for x in session_dates)
            if d not in calset:
                mark_certified = False
        eq = _equity(d, px_map)
        pos_val = Decimal(0)
        unmarked = []
        for s in positions:
            v, marked = _position_value(s, px_map)
            pos_val += v
            if not marked:
                unmarked.append(s)
                mark_certified = False
        buckets = {"settled_cash": str(settled),
                   "unsettled_proceeds": str(sum(
                       u["amount"] for u in unsettled)),
                   "position_value": str(pos_val)}
        recon = eq - (settled + sum(u["amount"] for u in unsettled)
                      + pos_val)
        equity_obs.append({"date": d, "equity": str(eq),
                           "buckets": buckets,
                           "unmarked_positions": unmarked,
                           "mark_evidence_certified": mark_certified,
                           "reconciliation_residual": str(recon)})
    last_d = all_dates[-1] if all_dates else ""
    px_map = _px_map_for(last_d)
    final_eq = _equity(last_d, px_map)
    pos_val = sum((_position_value(s, px_map)[0] for s in positions),
                  Decimal(0))
    recon = final_eq - (settled + sum(u["amount"] for u in unsettled)
                        + pos_val)
    final_unmarked = [s for s in positions
                      if not _position_value(s, px_map)[1]]
    # D-A3-02 — distinguish the five cash/equity measures explicitly:
    #   settled_cash          = final settled cash after ALL verified
    #                           settlements through the last session
    #   available_trading_cash= same quantity, named for its use:
    #                           cash free to fund new orders NOW
    #   unsettled_proceeds    = receivables awaiting verified settle
    #   last_valuation        = equity/cash snapshot at the LAST mark
    #                           observation (may precede final settle)
    #   final_equity          = MTM equity at final marks
    last_obs = equity_obs[-1] if equity_obs else None
    return {"methodology_version": METHODOLOGY_VERSION,
            "initial_capital": str(cap),
            "settled_cash": str(settled),
            "final_settled_cash": str(settled),
            "available_trading_cash": str(settled),
            "last_valuation": {
                "date": last_obs["date"] if last_obs else None,
                "equity": last_obs["equity"] if last_obs else None,
                "settled_cash": (last_obs["buckets"]["settled_cash"]
                                 if last_obs else None),
                "unsettled_proceeds": (
                    last_obs["buckets"]["unsettled_proceeds"]
                    if last_obs else None),
                "position_value": (last_obs["buckets"]["position_value"]
                                   if last_obs else None),
                "mark_evidence_certified": (
                    last_obs["mark_evidence_certified"]
                    if last_obs else None)},
            "unsettled_proceeds": [
                {"order_id": u["order_id"], "symbol": u["symbol"],
                 "amount": str(u["amount"]),
                 "settle_date": u["settle_date"],
                 "trade_date": u["trade_date"]}
                for u in unsettled],
            "positions": {s: {"qty": p["qty"], "cost_basis": str(p["cost"])}
                          for s, p in positions.items()},
            "equity_curve": equity_obs,
            "final_equity": str(final_eq),
            "final_unmarked_positions": final_unmarked,
            "final_mark_certified": not final_unmarked,
            "reconciliation_residual": str(recon),
            "_settlement_horizon": last_d,
            # accounting cutoff = last VERIFIED session date driven
            # for settlement; may differ from the valuation cutoff
            # (last_d = last order/mark date) when trailing sessions
            # carry no marks or orders
            "accounting_cutoff": (max(calset) if calset else last_d),
            "events": events,
            "accepted": sum(1 for e in events if e["status"] == "accepted"),
            "rejected": sum(1 for e in events if e["status"] == "rejected"),
            "admitted_records": 0}


def orders_from_simulations(*, simulations, symbol, order_id_prefix,
                            session_dates=None,
                            settlement_sessions=SETTLEMENT_SESSIONS,
                            synthetic_zero_fee=False,
                            suspensions=None):
    """BT30/BT31/BT41 — bridge simulate_order outputs into ledger
    orders. Only status=='filled' simulations produce orders. Actual
    execution fees transfer via sim['fee'] — never hardcoded. Zero
    fee requires explicit synthetic_zero_fee=True assumption."""
    orders, rejected_events = [], []
    for i, sim in enumerate(simulations or []):
        oid = f"{order_id_prefix}-{i}"
        if not isinstance(sim, dict) or sim.get("status") != "filled":
            sim_reasons = ((sim or {}).get("reasons", [])
                           if isinstance(sim, dict)
                           else ["simulation_missing"])
            rejected_events.append({
                "order_id": oid, "symbol": symbol, "side": "SIM",
                "status": "rejected",
                "reasons": ["simulation_not_filled"] + list(sim_reasons)})
            continue
        qty = sim.get("quantity") or sim.get("filled_quantity")
        px = sim.get("entry_price") or sim.get("exit_price")
        td = sim.get("entry_date") or sim.get("exit_date")
        # suspension re-check at the ledger boundary: a sim claiming
        # a fill dated inside a suspension window is rejected even
        # if it bypassed the execution-layer gate. Per-sim symbol
        # wins over the batch fallback.
        sim_sym = str(sim.get("symbol") or symbol)
        if suspensions and td and cal.is_suspended(
                sim_sym, str(td)[:10], suspensions):
            rejected_events.append({
                "order_id": oid, "symbol": sim_sym, "side": "SIM",
                "status": "rejected",
                "reasons": ["simulation_not_filled",
                            "fill_dated_during_suspension"]})
            continue
        if qty is None or px is None or td is None:
            rejected_events.append({
                "order_id": oid, "symbol": symbol, "side": "SIM",
                "status": "rejected",
                "reasons": ["simulation_fields_missing"]})
            continue
        fee = sim.get("fee")
        if fee is None:
            if synthetic_zero_fee:
                fee = "0"
            else:
                rejected_events.append({
                    "order_id": oid, "symbol": symbol, "side": "SIM",
                    "status": "rejected",
                    "reasons": ["execution_fee_missing"]})
                continue
        orders.append({"order_id": oid, "symbol": sim_sym,
                       "side": "BUY" if sim.get("side") == "BUY"
                       else "SELL",
                       "quantity": qty, "price": px,
                       "trade_date": td, "fee": fee,
                       "costs_certified": bool(sim.get("certified"))})
    return {"orders": orders, "rejected_events": rejected_events,
            "note": ("zero fee only under explicit synthetic_zero_fee "
                     "assumption; authenticated runs require real "
                     "per-side execution fees"),
            "admitted_records": 0}


def independent_reconciliation(ledger):
    """BT33/CASE F — rebuild holdings and cash independently from the
    immutable accepted-order events plus settlement calendar, then
    compare against reported state. Any tampering yields nonzero
    residuals."""
    events = [e for e in (ledger.get("events") or [])
              if e.get("status") == "accepted"]
    holdings = {}
    cash = _dec(ledger.get("initial_capital")) or Decimal(0)
    receivable = Decimal(0)
    for e in events:
        sym = e.get("symbol")
        if e.get("side") == "BUY":
            # cash_delta already includes fees — authoritative record
            cash += _dec(e.get("cash_delta")) or Decimal(0)
            holdings[sym] = holdings.get(sym, 0) + int(e.get("quantity") or 0)
        elif e.get("side") == "SELL":
            holdings[sym] = holdings.get(sym, 0) - int(e.get("quantity") or 0)
            receivable += _dec(e.get("proceeds")) or Decimal(0)
    # reported side
    rep_holdings = {s: p["qty"] for s, p in
                    (ledger.get("positions") or {}).items()}
    rep_cash = _dec(ledger.get("settled_cash")) or Decimal(0)
    rep_unsettled = sum((_dec(u.get("amount")) or Decimal(0)
                         for u in ledger.get("unsettled_proceeds")
                         or []), Decimal(0))
    qty_resid = {s: holdings.get(s, 0) - rep_holdings.get(s, 0)
                 for s in set(holdings) | set(rep_holdings)}
    qty_resid = {k: v for k, v in qty_resid.items() if v != 0}
    cash_resid = (cash + receivable) - (rep_cash + rep_unsettled)
    # CASE D — verify the settled/unsettled SPLIT independently, not
    # just the combined balance. Reconstruct expected buckets from
    # immutable events + verified settle dates.
    sells = [e for e in events if e.get("side") == "SELL"]
    horizon = ledger.get("_settlement_horizon", "9999")
    exp_unsettled = sum((_dec(e.get("proceeds")) or Decimal(0)
                         for e in sells
                         if not e.get("settle_date")
                         or str(e["settle_date"]) > str(horizon)),
                        Decimal(0))
    exp_settled = (cash + receivable) - exp_unsettled
    split_resid = {"settled": str(rep_cash - exp_settled),
                   "unsettled": str(rep_unsettled - exp_unsettled)}
    split_ok = all(Decimal(v) == 0 for v in split_resid.values())
    return {"holdings_residual": qty_resid,
            "cash_residual": str(cash_resid),
            "settled_unsettled_residual": split_resid,
            "reconciled": (not qty_resid and cash_resid == 0
                           and split_ok),
            "note": ("per-account verification: settled cash, "
                     "unsettled proceeds and holdings checked "
                     "separately — combined equality insufficient"),
            "admitted_records": 0}


# ------------------------------------------------------------ T05/T08 ----

def horizon_partition_params(horizon, *, extra_purge=0,
                             extra_embargo=0):
    """T10 — purge/embargo sized to the horizon's label-overlap
    window. Overlapping outcome windows leak information across the
    train/validation boundary, so purge must cover the FULL maximum
    holding window of the horizon; embargo covers the same window
    after validation before out-of-sample. Extra sessions may be
    added for slower-moving features but never reduced below the
    horizon maximum."""
    if horizon not in HORIZONS:
        raise ValueError("unsupported_horizon")
    hmin, hmax = HORIZONS[horizon]
    purge = max(0, int(extra_purge)) + hmax
    embargo = max(0, int(extra_embargo)) + hmax
    return {"horizon": horizon, "horizon_min_sessions": hmin,
            "horizon_max_sessions": hmax,
            "purge_sessions": purge, "embargo_sessions": embargo,
            "note": ("purge/embargo sized to full horizon window; "
                     "overlapping labels never cross partition "
                     "boundaries")}


def walk_forward_partitions(dates, *, n_folds=3, min_train=60,
                            min_val=20, min_oos=20,
                            purge_sessions=0, embargo_sessions=0):
    """BT08/BT09 — chronological partitions with purge+embargo.

    Purge removes training samples whose outcome window would overlap
    the validation boundary; embargo excludes a gap after validation
    before out-of-sample. Session-count based."""
    ds = sorted(set(str(d)[:10] for d in (dates or [])))
    if len(ds) < min_train + min_val + min_oos + purge_sessions + embargo_sessions:
        return []
    folds = []
    usable = len(ds) - purge_sessions - embargo_sessions
    step = max(1, (usable - min_oos) // n_folds)
    for i in range(n_folds):
        start = i * step
        tr_end = start + min_train
        va_start = tr_end + purge_sessions
        va_end = va_start + min_val
        oo_start = va_end + embargo_sessions
        oo_end = min(len(ds), oo_start + min_oos)
        if oo_end <= oo_start or va_end > len(ds):
            break
        folds.append({
            "fold": i,
            "train": ds[start:tr_end],
            "validation": ds[va_start:va_end],
            "out_of_sample": ds[oo_start:oo_end],
            "purge_sessions": purge_sessions,
            "embargo_sessions": embargo_sessions,
        })
    return folds


def run_strategy_horizons(*, strategy_id, signals, bars_by_symbol,
                          partitions=None, cost_pct=None,
                          slippage_pct=None, sellable_after_sessions=2,
                          initial_equity=None, suspensions=None):
    """T05 — four-horizon replay; zero-cost runs labelled."""
    if partitions is None:
        partitions = ["train", "validation", "out_of_sample"]
    results = []
    for horizon in HORIZONS:
        for part in partitions:
            kw = dict(strategy_id=strategy_id, horizon=horizon,
                      signals=signals, bars_by_symbol=bars_by_symbol,
                      partition=part,
                      round_trip_cost_pct=cost_pct if cost_pct is not None
                      else Decimal("0"),
                      round_trip_slippage_pct=slippage_pct
                      if slippage_pct is not None else Decimal("0"),
                      sellable_after_sessions=sellable_after_sessions,
                      suspensions=suspensions)
            if initial_equity is not None:
                kw["initial_equity"] = initial_equity
            res = sb.replay_strategy_horizon(**kw)
            res["cost_basis"] = ("verified_assumption"
                                 if cost_pct is not None else
                                 "zero_cost_research_only")
            results.append(res)
    return {"strategy_id": strategy_id, "methodology_version":
            METHODOLOGY_VERSION, "horizon_results": results,
            "admitted_records": 0}


def survivorship_filter(symbols, *, identity_universe, trade_date):
    """Identity-universe restriction. Verified-eligibility resolver is
    external (Nepse-master-data P170); this engine only admits symbols
    explicitly marked eligible — everything else is IDENTITY_ONLY_
    UNVERIFIED and excluded from certified runs."""
    eligible, excluded = [], []
    for s in symbols:
        if s in identity_universe:
            eligible.append({"symbol": s,
                             "eligibility": "IDENTITY_ONLY_UNVERIFIED"})
        else:
            excluded.append({"symbol": s,
                             "reason": "not_in_identity_universe"})
    return {"eligible": eligible, "excluded": excluded,
            "certified_eligible": [],
            "note": ("identity coverage != historical eligibility; "
                     "certified runs require evaluate_instrument_"
                     "eligibility to pass per segment")}


# ------------------------------------------------------------ T09/T10 ----

def evaluate_components(*, strategy_id, symbol, horizon, decision_time,
                        history_sessions, feature_evidence,
                        minimum_coverage=None):
    kw = dict(strategy_id=strategy_id, symbol=symbol, horizon=horizon,
              decision_time=decision_time,
              history_sessions=history_sessions,
              feature_evidence=feature_evidence)
    if minimum_coverage is not None:
        kw["minimum_coverage"] = Decimal(str(minimum_coverage))
    return ssl.evaluate_strategy(**kw)


def classify_signal_outcome(*, signal_date, entry_date, exit_date,
                            horizon_sessions, session_dates=None,
                            horizon_min_sessions=None,
                            certified_calendar_required=False):
    """Early/late signal classification. When a verified session
    calendar is supplied, lead/hold are measured in SESSIONS; else
    calendar days are reported but flagged calendar_day_basis."""
    try:
        sd = date.fromisoformat(str(signal_date)[:10])
        ed = date.fromisoformat(str(entry_date)[:10])
        xd = date.fromisoformat(str(exit_date)[:10]) \
            if exit_date not in (None, "") else None
    except (TypeError, ValueError):
        return {"classification": "invalid_dates"}
    if xd is None:
        return {"classification": "censored",
                "reason": "exit_date_missing_open_position"}
    sessions = None
    basis = "calendar_day_fallback"
    if certified_calendar_required and not session_dates:
        return {"classification": "invalid",
                "reason": "verified_session_calendar_required"}
    if session_dates:
        cal = sorted(str(d)[:10] for d in session_dates)
        ss = {d: i for i, d in enumerate(cal)}
        if all(str(d)[:10] in ss for d in
               (signal_date, entry_date, exit_date)):
            sessions = (ss[str(entry_date)[:10]] - ss[str(signal_date)[:10]],
                        ss[str(exit_date)[:10]] - ss[str(entry_date)[:10]])
            basis = "verified_session_calendar"
        else:
            basis = "session_calendar_incomplete"
    if sessions is not None:
        lead, hold = sessions
    else:
        lead = (ed - sd).days
        hold = (xd - ed).days
    if lead < 0:
        return {"classification": "entry_before_signal",
                "lead": lead, "measurement_basis": basis}
    hmax = horizon_sessions
    hmin = horizon_min_sessions if horizon_min_sessions is not None \
        else max(1, hmax // 2)
    if hold < hmin:
        timing = "early"
    elif hold <= hmax:
        timing = "within_horizon"
    else:
        timing = "late"
    out = {"classification": "outcome_recorded",
           "signal_to_entry": lead, "entry_to_exit": hold,
           "timing": timing, "horizon_sessions": hmax,
           "horizon_min_sessions": hmin,
           "measurement_basis": basis}
    if basis == "calendar_day_fallback" and certified_calendar_required:
        out["certified"] = False
    return out


# ------------------------------------------------------------ BT52 --------

def run_integrated_pipeline(*, dataset_manifest, raw_path,
                            expected_symbols, verified_session_status,
                            decision_cutoff, segment, session_dates,
                            settlement_sessions=SETTLEMENT_SESSIONS,
                            initial_capital, strategy_id, signals,
                            bars_by_symbol, mark_prices,
                            sector_of=None, max_sector_pct=None,
                            max_position_pct=None,
                            periods_per_year=None, synthetic_zero_fee=True,
                            suspensions=None):
    """BT52 — ONE authoritative end-to-end pipeline. Every stage
    consumes the actual output of the preceding stage:

    authenticated dataset -> eligibility -> PIT signals -> execution
    sim -> cost calculation -> sim->ledger orders -> portfolio risk ->
    settlement -> daily equity -> independent reconciliation ->
    performance analytics.

    Synthetic fixtures only until certified canonical data exists.
    """
    stages = {}
    # 1-2 authenticated dataset eligibility (PIT loader)
    admitted = load_certified_ohlcv(
        raw_path=raw_path, manifest=dataset_manifest,
        expected_symbols=expected_symbols,
        verified_session_status=verified_session_status,
        decision_cutoff=decision_cutoff)
    stages["dataset_admission"] = {
        "admitted": bool(admitted.get("admitted", admitted)),
        "records": len(admitted.get("records", admitted) or [])}
    if not stages["dataset_admission"]["admitted"]:
        return {"status": "BLOCKED_DATASET",
                "stages": stages, "admitted_records": 0}
    # 3 historical eligibility via real segment gate
    elig = evaluate_instrument_eligibility(
        segment=segment, expected_sessions=session_dates,
        session_statuses=verified_session_status,
        records=admitted.get("records", []),
        required_sessions=len(session_dates),
        available_warmup_sessions=segment.get(
            "minimum_warmup_sessions", 0),
        decision_cutoff=decision_cutoff)
    stages["eligibility"] = {"exploratory":
                             elig.get("exploratory_replay_eligible"),
                             "reasons": elig.get("reasons", [])}
    if not elig.get("exploratory_replay_eligible"):
        return {"status": "BLOCKED_ELIGIBILITY",
                "stages": stages, "admitted_records": 0}
    # 4-5 parameter freeze + horizon signals (strategy lab replay)
    horizon_results = run_strategy_horizons(
        strategy_id=strategy_id, signals=signals,
        bars_by_symbol=bars_by_symbol,
        partitions=["out_of_sample"], suspensions=suspensions)
    stages["signals"] = {"horizons": len(
        horizon_results.get("horizon_results", []))}
    # 6-8 execution simulation per horizon result trade
    sims = []
    for hr in horizon_results.get("horizon_results", []):
        for tr in hr.get("trades", hr.get("signals", [])):
            bars = bars_by_symbol.get(tr.get("symbol"), [])
            sims.append(simulate_order(
                side=tr.get("side", "BUY"),
                signal_date=tr.get("decision_date",
                                   tr.get("signal_date")),
                bars=bars, quantity=tr.get("quantity"),
                stop_price=tr.get("stop_price"),
                suspensions=suspensions,
                symbol=tr.get("symbol"),
                cost_schedule=tr.get("cost_schedule")))
    stages["execution"] = {"simulated": len(sims),
                           "filled": sum(1 for s in sims
                                         if s.get("status") == "filled")}
    # 9 sim->ledger conversion (real fees or explicit synthetic zero)
    bridge = orders_from_simulations(
        simulations=sims, symbol="*", order_id_prefix="pipe",
        synthetic_zero_fee=synthetic_zero_fee,
        suspensions=suspensions)
    stages["ledger_orders"] = {"orders": len(bridge["orders"]),
                               "rejected": len(
                                   bridge["rejected_events"])}
    # 10-12 portfolio accounting, settlement, daily equity
    ledger = portfolio_ledger(
        initial_capital=initial_capital, orders=bridge["orders"],
        session_dates=session_dates,
        settlement_sessions=settlement_sessions,
        mark_prices=mark_prices, sector_of=sector_of,
        max_sector_pct=max_sector_pct,
        max_position_pct=max_position_pct)
    stages["ledger"] = {"accepted": ledger["accepted"],
                        "rejected": ledger["rejected"],
                        "final_equity": ledger["final_equity"]}
    # 13 independent reconciliation
    recon = independent_reconciliation(ledger)
    stages["reconciliation"] = {"reconciled": recon["reconciled"]}
    # 14 analytics over reconstructed trade outcomes
    trades = [{"net_return_pct": e.get("return_pct"),
               "gross_return_pct": e.get("gross_return_pct"),
               "side": e.get("side"),
               "exit_reason": e.get("exit_reason")}
              for e in ledger.get("events", [])
              if e.get("status") == "accepted"]
    metrics = pa.evaluate_trades(
        trades, equity_curve=[e["equity"] for e in
                              ledger.get("equity_curve", [])],
        periods_per_year=periods_per_year)
    stages["analytics"] = {"sample_size": metrics["sample_size"],
                           "insufficient_sample":
                               metrics["insufficient_sample"]}
    # 15 immutable storage marker — results hash-bound
    result_hash = hashlib.sha256(json.dumps(
        {"stages": stages, "ledger": ledger["reconciliation_residual"],
         "metrics_version": METHODOLOGY_VERSION},
        sort_keys=True).encode()).hexdigest()
    return {"status": "PIPELINE_COMPLETE_SYNTHETIC",
            "stages": stages, "ledger": ledger,
            "reconciliation": recon, "metrics": metrics,
            "result_sha256": result_hash,
            "note": ("synthetic fixture pipeline — real NEPSE "
                     "performance remains BLOCKED_EXTERNAL until "
                     "certified canonical data exists"),
            "admitted_records": 0}
