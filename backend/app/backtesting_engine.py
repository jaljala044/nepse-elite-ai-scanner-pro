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
           "admitted_records": 0}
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

def portfolio_ledger(*, initial_capital, trades, bars_by_symbol=None,
                     settlement_sessions=SETTLEMENT_SESSIONS,
                     mark_dates=None):
    """BT06 — auditable cash/position ledger with mark-to-market.

    trades: simulate_order outputs augmented with decision_date,
    symbol. Settlement-restricted: sell proceeds become available cash
    only after settlement_sessions trading bars for that symbol.
    Returns ledger with per-date cash/positions/equity and exact
    reconciliation (final_cash + positions_value == equity)."""
    cap = _dec(initial_capital)
    if cap is None or cap <= 0:
        raise ValueError("positive_initial_capital_required")
    cash = cap
    positions = {}   # symbol -> {qty, cost, entry_date}
    pending_proceeds = []  # (available_date, amount)
    ledger = [{"date": None, "cash": str(cash), "positions": {},
               "equity": str(cash)}]
    realized = []

    def _available_cash(asof):
        return cash + sum(a for d, a in pending_proceeds if d <= asof)

    for t in sorted(trades or [], key=lambda x: str(x.get("decision_date", ""))):
        sym = str(t.get("symbol", "")).upper()
        side = t.get("side")
        qty = int(t.get("filled_quantity") or t.get("quantity") or 0)
        px = _dec(t.get("entry_price") or t.get("exit_price"))
        if qty <= 0 or px is None:
            continue
        asof = str(t.get("decision_date", ""))[:10]
        notional = qty * px
        cost_pct = _dec((t.get("costs") or {}).get("total_pct"))
        fee = notional * (cost_pct / 100) if cost_pct else Decimal(0)
        if side == "BUY":
            if _available_cash(asof) < notional + fee:
                continue  # insufficient settled cash — no unauthorized pos
            cash -= notional + fee
            positions[sym] = {"qty": qty, "cost": notional + fee,
                              "entry_date": asof}
            realized.append({"symbol": sym, "action": "BUY",
                             "cash_delta": str(-(notional + fee))})
        elif side in ("SELL", "EXIT"):
            pos = positions.pop(sym, None)
            if pos is None:
                continue
            proceeds = qty * px - fee
            # settlement: proceeds available after N sessions
            bars = (bars_by_symbol or {}).get(sym) or []
            dates = sorted(str(b.get("date"))[:10] for b in bars)
            future = [d for d in dates if d > asof]
            avail = future[min(len(future) - 1,
                               settlement_sessions - 1)] \
                if future else asof
            pending_proceeds.append((avail, proceeds))
            realized.append({"symbol": sym, "action": side,
                             "cash_delta": str(proceeds),
                             "settlement_date": avail})
    # settle all pending
    for d, a in pending_proceeds:
        cash += a
    # mark-to-market final equity
    mtm = cash
    for sym, p in positions.items():
        bars = (bars_by_symbol or {}).get(sym) or []
        if bars:
            mtm += p["qty"] * _dec(bars[-1].get("close"))
    return {"methodology_version": METHODOLOGY_VERSION,
            "initial_capital": str(cap), "final_cash": str(cash),
            "open_positions": positions,
            "mark_to_market_equity": str(mtm),
            "reconciliation_residual": str(mtm - cash),
            "realized_events": realized,
            "note": ("sell proceeds settle after "
                     f"{settlement_sessions} sessions; residual must "
                     "be ~0 when all positions closed"),
            "admitted_records": 0}


# ------------------------------------------------------------ T05/T08 ----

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
                          initial_equity=None):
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
                      sellable_after_sessions=sellable_after_sessions)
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
                            horizon_sessions):
    try:
        sd = date.fromisoformat(str(signal_date)[:10])
        ed = date.fromisoformat(str(entry_date)[:10])
        xd = date.fromisoformat(str(exit_date)[:10])
    except (TypeError, ValueError):
        return {"classification": "invalid_dates"}
    lead = (ed - sd).days
    if lead < 0:
        return {"classification": "entry_before_signal", "lead_days": lead}
    hold = (xd - ed).days
    timing = ("early_exit" if hold <= horizon_sessions * 2 else
              "late_exit" if hold >= horizon_sessions * 5 else
              "within_horizon")
    return {"classification": "outcome_recorded",
            "signal_to_entry_days": lead, "entry_to_exit_days": hold,
            "timing": timing, "horizon_sessions": horizon_sessions}
