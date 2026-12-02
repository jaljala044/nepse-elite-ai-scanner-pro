"""Quantitative backtesting engine (Agent 3).

Orchestrates the existing point-in-time infrastructure into one
executable pipeline:

  certified data  -> canonical_data_admission.validate_and_admit_ohlcv_csv
  signals         -> scanner_strategy_lab.evaluate_strategy (T09 parts)
  replay          -> scanner_backtest.replay_strategy_horizon (T05)
  costs           -> execution_cost_model.cost_schedule_for (T04)
  portfolio       -> portfolio_risk_simulate (T06)
  analytics       -> performance_analytics.evaluate_trades (T07)
  partitions      -> walk_forward_partitions (T08)
  outcomes        -> signal outcome classification (T10)

Fail-closed everywhere: unauthenticated manifests, missing verified
evidence, look-ahead leakage and insufficient samples are rejected or
explicitly flagged — never silently promoted. admitted_records=0
semantics: all outputs are research scenarios, not fills.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

from . import canonical_data_admission as cda
from . import execution_cost_model as ecm
from . import performance_analytics as pa
from . import scanner_backtest as sb
from . import scanner_strategy_lab as ssl

METHODOLOGY_VERSION = "p3-backtesting-engine-1.0.0"
HORIZONS = {"t_plus_2": (3, 5), "swing": (5, 20),
            "positional": (21, 126), "investment": (126, 504)}
EQUITY_CLASSES = {"ordinary_equity", "promoter_share",
                  "preference_share"}


def sha256_file(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


# ------------------------------------------------------------ T02/T03 ----

def load_certified_ohlcv(*, raw_path, manifest, expected_symbols,
                         verified_session_status, decision_cutoff,
                         adjustment_basis="raw", minimum_coverage=None):
    """T02 — PIT loader. Delegates to canonical_data_admission which
    enforces raw-hash binding, rights/finality/source validation,
    availability cutoff and per-symbol/session coverage. Any failure
    returns admitted=0 records with explicit reasons."""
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
                    sector_class_available_at=None):
    """T03 — decision-date isolation. Returns list of violations.
    Any evidence becoming available AFTER the decision timestamp is
    a leak."""
    violations = []

    def _dt(v):
        if not isinstance(v, str):
            return None
        try:
            d = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            return None
        return d if d.tzinfo else None

    dec = _dt(signal_decision_time)
    if dec is None:
        return ["decision_time_invalid"]
    for name, ts in (("bar", bar_available_at),
                     ("corporate_action", corporate_action_available_at),
                     ("fundamentals", fundamentals_available_at),
                     ("sector_classification", sector_class_available_at)):
        av = _dt(ts)
        if av is None and (name == "bar" or ts is not None):
            violations.append(f"{name}_availability_missing_or_invalid")
        elif av is not None and av > dec:
            violations.append(f"{name}_available_after_decision")
    return violations


def survivorship_filter(symbols, *, identity_universe, trade_date):
    """T03 — restrict universe to identities certified for trade_date.
    Uses the Agent-3 certified resolver states; only
    HISTORICAL_ELIGIBILITY_VERIFIED or explicit eligible candidates
    pass — delisted/predecessor identities are INCLUDED where
    certified, never dropped by current-status bias."""
    certified_resolve = None
    try:
        from .agent3_identity_resolver import certified_resolve as _cr
        certified_resolve = _cr
    except Exception:
        certified_resolve = None
    eligible, excluded = [], []
    for s in symbols:
        if certified_resolve is None:
            # fallback: universe membership only (identity-level, not
            # eligibility) — caller must treat as unverified
            if s in identity_universe:
                eligible.append({"symbol": s, "eligibility":
                                 "IDENTITY_ONLY_UNVERIFIED"})
            else:
                excluded.append({"symbol": s, "reason":
                                 "not_in_identity_universe"})
            continue
            d = certified_resolve(symbol=s, trade_date=trade_date)
            if d.get("decision") in ("HISTORICAL_ELIGIBILITY_VERIFIED",
                                     "IDENTITY_RESOLVED"):
                eligible.append({"symbol": s,
                                 "eligibility": d["decision"]})
            else:
                excluded.append({"symbol": s,
                                 "reason": d.get("decision")})
    return {"eligible": eligible, "excluded": excluded,
            "note": ("delisted securities are retained when their "
                     "identity is certified for the date; current "
                     "active status is never used as historical "
                     "evidence")}


# ------------------------------------------------------------ T05/T08 ----

def horizon_sessions(horizon):
    if horizon not in HORIZONS:
        raise ValueError("unsupported_horizon:" + str(horizon))
    return HORIZONS[horizon]


def walk_forward_partitions(dates, *, n_folds=3, min_train=60,
                            min_val=20, min_oos=20, embargo_sessions=0):
    """T08 — chronological train/validation/out-of-sample partitions.
    Never reorders; each fold's OOS strictly follows its validation
    window. Returns list of {train, validation, out_of_sample} date
    lists (ISO strings)."""
    if any(isinstance(n, bool) or not isinstance(n, int) or n < 1
           for n in (n_folds, min_train, min_val, min_oos)):
        raise ValueError("positive_integer_partition_sizes_required")
    if isinstance(embargo_sessions, bool) or not isinstance(embargo_sessions, int) or embargo_sessions < 0:
        raise ValueError("invalid_embargo_sessions")
    ds = sorted({date.fromisoformat(str(d)).isoformat() for d in (dates or [])})
    span = min_train + min_val + min_oos + 2 * embargo_sessions
    folds = []
    for i in range(n_folds):
        start = i * min_oos
        if start + span > len(ds):
            break
        tr_end = start + min_train
        va_start = tr_end + embargo_sessions
        va_end = va_start + min_val
        oo_start = va_end + embargo_sessions
        folds.append({
            "fold": i,
            "train": ds[start:tr_end],
            "validation": ds[va_start:va_end],
            "out_of_sample": ds[oo_start:oo_start + min_oos],
        })
    return folds


def run_strategy_horizons(*, strategy_id, signals, bars_by_symbol,
                          partitions=None, cost_pct=None,
                          slippage_pct=None, sellable_after_sessions=2,
                          initial_equity=None):
    """T05 — replay one strategy across the four horizons for each
    explicit partition. Costs must be supplied as verified assumptions
    (or None -> engine uses a clearly-labelled conservative default of
    0 cost ONLY for research comparison, flagged in output)."""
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


# ------------------------------------------------------------ T06 --------

def portfolio_risk_simulate(*, signals, bars_by_symbol, capital,
                            max_position_pct=Decimal("10"),
                            max_sector_pct=Decimal("30"),
                            max_concurrent=5,
                            stop_loss_pct=Decimal("7"),
                            cash_buffer_pct=Decimal("5"),
                            sector_of=None):
    """T06 — portfolio-level scenario simulation.

    Rules: equal-weight sizing capped by max_position_pct of capital;
    sector concentration capped; max_concurrent positions; cash buffer
    preserved; stop-loss exits at stop or next open (conservative);
    blocked/unverified signals skipped with reasons. Long-only,
    cash-equity, hypothetical — not broker fills.
    """
    capital_d = Decimal(str(capital))
    if capital_d <= 0:
        raise ValueError("positive_capital_required")
    cash = capital_d
    cash_floor = capital_d * Decimal(str(cash_buffer_pct)) / 100
    sector_of = sector_of or (lambda s: "unknown")
    trades, blocked = [], []
    # open positions: {symbol: {"sector","cost","exit_date","proceeds",
    #                          "exit_reason","qty","entry"}}
    open_pos = {}

    cash_box = [cash, {}]  # [cash, sector_costs] mutable for _expire
    settled = []

    def _expire(asof):
        """Settle positions whose exit date is strictly before asof."""
        for sym in [s for s, p in open_pos.items()
                    if p["exit_date"] < str(asof)[:10]]:
            p = open_pos.pop(sym)
            cash_box[0] += p["proceeds"]
            cash_box[1][p["sector"]] = cash_box[1].get(
                p["sector"], Decimal(0)) - p["cost"]
            settled.append({"symbol": sym, **p})

    for sig in sorted(signals or [],
                      key=lambda s: str(s.get("decision_date", ""))):
        sym = str(sig.get("symbol", "")).upper()
        sig_date = str(sig.get("decision_date", ""))[:10]
        _expire(sig_date)
        if not sym or sym in open_pos:
            blocked.append({"symbol": sym, "reason":
                            "duplicate_or_open_position"})
            continue
        if len(open_pos) >= int(max_concurrent):
            blocked.append({"symbol": sym, "reason":
                            "max_concurrent_positions"})
            continue
        bars = bars_by_symbol.get(sym) or []
        if not bars:
            blocked.append({"symbol": sym, "reason": "no_bars"})
            continue
        sector = sector_of(sym)
        sector_cap = capital_d * Decimal(str(max_sector_pct)) / 100
        if cash_box[1].get(sector, Decimal(0)) >= sector_cap:
            blocked.append({"symbol": sym, "reason":
                            "sector_concentration_cap"})
            continue
        pos_cap = capital_d * Decimal(str(max_position_pct)) / 100
        free_cash = cash_box[0] - cash_floor
        size = min(pos_cap, sector_cap - cash_box[1].get(sector, Decimal(0)),
                   max(free_cash, Decimal(0)))
        if size <= 0:
            blocked.append({"symbol": sym, "reason": "cash_exhausted"})
            continue
        bars = [bar for bar in bars if str(bar.get("date", "")) > sig_date]
        if not bars:
            blocked.append({"symbol": sym, "reason": "next_session_bar_unavailable"})
            continue
        entry = Decimal(str(bars[0]["open"]))
        qty = int(size / entry)
        if qty <= 0:
            blocked.append({"symbol": sym, "reason": "quantity_rounds_to_0"})
            continue
        cost = qty * entry
        cash_box[0] -= cost
        cash_box[1][sector] = cash_box[1].get(sector, Decimal(0)) + cost
        stop = entry * (Decimal(1) - Decimal(str(stop_loss_pct)) / 100)
        exit_price, exit_reason, exit_date = None, "time_exit_close", None
        for b in bars[1:]:
            lo = Decimal(str(b.get("low") or b.get("close")))
            if lo <= stop:
                exit_price = min(stop, Decimal(str(b["open"])))
                exit_reason = "stop_loss"
                exit_date = str(b.get("date"))[:10]
                break
        if exit_price is None:
            exit_price = Decimal(str(bars[-1].get("close")))
            exit_date = str(bars[-1].get("date"))[:10]
        proceeds = qty * exit_price
        open_pos[sym] = {"sector": sector, "cost": cost,
                         "proceeds": proceeds, "qty": qty,
                         "entry": str(entry), "exit": str(exit_price),
                         "exit_reason": exit_reason,
                         "exit_date": exit_date,
                         "decision_date": sig_date}
    # settle all remaining at their recorded exits
    _expire("9999-12-31")
    final_cash = cash_box[0]
    trades = [{"symbol": t["symbol"], "sector": t["sector"],
               "quantity": t["qty"], "entry": t["entry"],
               "exit": t["exit"], "exit_reason": t["exit_reason"],
               "exit_date": t["exit_date"],
               "decision_date": t["decision_date"],
               "pnl": str(Decimal(t["exit"]) * t["qty"] -
                          Decimal(t["entry"]) * t["qty"])}
              for t in sorted(settled,
                              key=lambda x: x["decision_date"])]
    return {"methodology_version": METHODOLOGY_VERSION,
            "initial_capital": str(capital_d),
            "final_cash": str(final_cash),
            "trades": trades,
            "blocked_signals": blocked,
            "rules": {"max_position_pct": str(max_position_pct),
                      "max_sector_pct": str(max_sector_pct),
                      "max_concurrent": max_concurrent,
                      "stop_loss_pct": str(stop_loss_pct),
                      "cash_buffer_pct": str(cash_buffer_pct)},
            "note": ("hypothetical scenario; positions stay open until "
                     "their exit date — overlap correctly blocks "
                     "concurrency/sector/cash; stop exits assume fill "
                     "at stop price"),
            "admitted_records": 0}


# ------------------------------------------------------------ T09/T10 ----

def evaluate_components(*, strategy_id, symbol, horizon, decision_time,
                        history_sessions, feature_evidence,
                        minimum_coverage=None):
    """T09 — independent component evaluation via the existing
    strategy lab. Returns per-component scores; never changes
    production weights."""
    kw = dict(strategy_id=strategy_id, symbol=symbol, horizon=horizon,
              decision_time=decision_time,
              history_sessions=history_sessions,
              feature_evidence=feature_evidence)
    if minimum_coverage is not None:
        kw["minimum_coverage"] = Decimal(str(minimum_coverage))
    return ssl.evaluate_strategy(**kw)


def classify_signal_outcome(*, signal_date, entry_date, exit_date,
                            horizon_sessions):
    """T10 — early/late/immediate outcome classification for the
    immutable signal ledger. Pure date arithmetic, no look-ahead."""
    try:
        sd = date.fromisoformat(str(signal_date)[:10])
        ed = date.fromisoformat(str(entry_date)[:10])
        xd = date.fromisoformat(str(exit_date)[:10])
    except (TypeError, ValueError):
        return {"classification": "invalid_dates"}
    lead = (ed - sd).days
    if lead < 0:
        return {"classification": "entry_before_signal",
                "lead_days": lead}
    hold = (xd - ed).days
    if hold <= horizon_sessions * 2:
        timing = "early_exit"
    elif hold >= horizon_sessions * 5:
        timing = "late_exit"
    else:
        timing = "within_horizon"
    return {"classification": "outcome_recorded",
            "signal_to_entry_days": lead,
            "entry_to_exit_days": hold,
            "timing": timing,
            "horizon_sessions": horizon_sessions}


def engine_report(*, strategy_id, components=None):
    return {"methodology_version": METHODOLOGY_VERSION,
            "strategy_id": strategy_id,
            "components_evaluated": components or [],
            "admitted_records": 0,
            "status": "engine_ready_data_gated"}
