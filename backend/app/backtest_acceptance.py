"""Run deterministic V3.1 acceptance scenarios using synthetic inputs only."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date, timedelta
from pathlib import Path

from . import (backtest_qa_bias, backtest_robustness, backtesting_engine,
               horizon_performance, portfolio_simulation, scanner_backtest,
               signal_evaluation)
from .signal_tracking import freeze_signal
from .v31_orchestrator import HORIZONS, evaluate_candidate

SCHEMA = "v31-backtest-acceptance/1"
HORIZON_LABEL = {"t_plus_2": "T+2", "swing": "SWING",
                 "positional": "POSITIONAL", "investment": "INVESTMENT"}
START = date(2015, 1, 1)
BLOCKERS = {
    "ohlcv": "Independently admitted Agent 8 generation with exact approved values, rights and availability.",
    "identity": "Effective-dated historical listing, suspension, merger, delisting and ticker coverage.",
    "chronology": "Exchange-certified session calendar, opening/closing semantics and available-at timestamps.",
    "corporate_actions": "Date-effective ex-dates, adjustment basis and cash/share distributions.",
    "execution": "Dated settlement, price limits, tick/lot rules, market depth and suspension status.",
    "costs": "Dated fee, regulatory, DP and taxpayer-specific CGT coverage.",
    "holdout": "Independently controlled untouched holdout and frozen parameters.",
}
VARIANTS = {
    "bull": {}, "bear": {"bear_market": True}, "sideways": {"flat": True},
    "liquidity_contraction": {"depth": 20}, "higher_transaction_costs": {"cost_pct": "1.8"},
    "adverse_slippage": {"slippage_pct": "1", "impact": "10"},
    "price_gap": {"stop_gap": True}, "false_breakout": {"false_breakout": True},
    "missing_observation": {"missing_bar": True}, "delayed_execution": {"closed_entry": True},
    "corporate_action_uncertainty": {"ca_unknown": True},
}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


def rolling_sessions(sessions, years):
    """Return the explicit certified-calendar input window, with a primary scope floor."""
    if years not in (3, 5):
        raise ValueError("unsupported_rolling_window")
    parsed = [date.fromisoformat(day) for day in sessions]
    if not parsed or parsed != sorted(set(parsed)):
        raise ValueError("invalid_session_calendar")
    end = parsed[-1]
    year = end.year - years
    day = min(end.day, 28) if end.month == 2 and end.day == 29 else end.day
    start = max(START, end.replace(year=year, day=day))
    return [day.isoformat() for day in parsed if day >= start]


def _fixture(options):
    sessions = [(date(2025, 1, 1) + timedelta(days=i)).isoformat() for i in range(150)]
    cutoff = sessions[16] + "T16:00:00+05:45"

    def evidence(value, **extra):
        return {"status": "verified", "value": value, "available_at": cutoff, **extra}

    risk = {
        "market_regime": evidence("bear" if options.get("bear_market") else "bull"),
        "sector_participation": evidence("leading_or_improving", excess_return="0.05"),
        "candidate_classification": evidence("early_accumulation_candidate"),
        "late_stage_advance": evidence(False),
        "false_breakout": evidence(options.get("false_breakout", False)),
        "relative_strength": evidence("0.03"),
        "reward_risk": evidence("3"),
        "position_concentration_pct": evidence("5"),
        "corporate_action_status": evidence("uncertain" if options.get("ca_unknown") else "clear"),
        "data_freshness": evidence(sessions[16]),
        "chronology_status": evidence("verified"),
        "quarantine_status": evidence("clean"),
        "broker_identity_status": evidence("verified"),
        "execution_constraints": evidence("clear"),
        "liquidity": evidence({"turnover": "5000000", "spread_pct": "1.0"}),
    }
    bundle = {key: {"status": "observed", "score": 95} for key in
              ("wyckoff", "trend", "relative_strength", "broker", "volume", "liquidity", "sector", "smc")}
    candidate = {
        "symbol": "SYNTHETIC", "feature_bundle": bundle, "risk_evidence": risk,
        "stage1_quality": "HIGH", "structure_confirmed": True,
        "liquidity_ok": True, "market_tradeable": True,
        "trade_plan": {
            "entry_zone": {"low": "100", "high": "100"}, "structural_stop": "90",
            "targets": [{"price": "130"}], "invalidation_conditions": ["close_below_stop"],
            "evidence": {"level_status": "inferred_chart_level", "evidence_dates": [sessions[16]]},
        },
    }
    bars = []
    for i, day in enumerate(sessions):
        if i == 17 and options.get("missing_bar"):
            continue
        gap = options.get("stop_gap") and i == 19
        bars.append({
            "date": day, "open": 80 if gap else 100, "high": 108 if options.get("flat") or i < 19 else 133,
            "low": 79 if gap else 99, "close": 82 if gap else 102, "volume": 4000,
            "evidence_status": "verified", "source_id": "synthetic-fixture",
            "evidence_id": "synthetic-bar-" + day, "available_at": day + "T16:00:00+05:45",
            "opening_depth": options.get("depth", 100),
            "execution_status": "unknown" if options.get("closed_entry") and i == 17 else "clear",
        })
    return sessions, cutoff, candidate, bars


def _eval_bars(bars, symbol):
    """QA-module view of fixture bars (symbol + trade_date keys)."""
    return [{**b, "symbol": symbol, "trade_date": b["date"]} for b in bars]


def _qa_bars(bars, symbol):
    return [backtest_qa_bias.Bar(
        symbol=symbol, trade_date=b["date"], open=float(b["open"]),
        high=float(b["high"]), low=float(b["low"]), close=float(b["close"]),
        volume=float(b["volume"]), source="synthetic") for b in bars]


def _signal_inputs(outputs, symbol, cutoff):
    """Map frozen horizon signals to signal_evaluation.Signal objects."""
    signals = []
    for horizon, out in outputs.items():
        record = out.get("signal") or {}
        det = (record.get("record") or record).get("details") or {}
        action = det.get("research_action")
        if action not in signal_evaluation.ACTIONS:
            continue
        plan = det.get("trade_plan") or {}
        zone = plan.get("entry_zone") or {}
        targets = plan.get("targets") or plan.get("objectives") or []
        try:
            signals.append(signal_evaluation.Signal(
                symbol=symbol, action=action, signal_ts=cutoff,
                methodology_version=SCHEMA,
                evidence_ref=str(out["signal"].get("signal_id", "")),
                entry_zone_low=(float(zone["low"]) if zone.get("low") is not None else None),
                entry_zone_high=(float(zone["high"]) if zone.get("high") is not None else None),
                stop_price=(float(plan["structural_stop"]) if plan.get("structural_stop") is not None else None),
                target_price=(float(targets[0]["price"]) if targets and targets[0].get("price") is not None else None),
                horizon=HORIZON_LABEL.get(horizon, horizon)))
        except (KeyError, TypeError, ValueError):
            continue
    return signals


def _horizon_trades(replay, horizon):
    """Map replay trades to horizon_performance.Trade (COMPLETED only;
    pending exits carry no prices and are counted, not fabricated)."""
    trades = []
    for t in replay.get("trades") or []:
        try:
            ep, xp = float(t["entry_price"]), float(t["exit_price"])
            shares = float(t.get("filled_quantity") or 1)
        except (KeyError, TypeError, ValueError):
            continue
        gross = float(t.get("gross_return_pct") or 0) / 100 * ep * shares
        net = float(t.get("net_return_pct") or 0) / 100 * ep * shares
        trades.append(horizon_performance.Trade(
            symbol=t["symbol"], entry_date=t["entry_date"],
            exit_date=t.get("exit_date"), entry_price=ep, exit_price=xp,
            shares=shares, horizon=HORIZON_LABEL[horizon],
            status="COMPLETED", costs=max(0.0, gross - net)))
    return trades


def _portfolio_sim(replay, eval_bars, sessions, horizon):
    """Drive PortfolioSim over the scenario calendar with replay fills.
    Synthetic only; unresolved pending exits are never released."""
    cfg = portfolio_simulation.PortfolioConfig(initial_cash=100000.0)
    sim = portfolio_simulation.PortfolioSim(
        config=cfg, cash=cfg.initial_cash)
    fills = {}
    skipped = 0
    for t in replay.get("trades") or []:
        try:
            shares = float(t.get("filled_quantity") or 0)
            ep, xp = float(t["entry_price"]), float(t["exit_price"])
        except (KeyError, TypeError, ValueError):
            skipped += 1
            continue
        if shares <= 0:
            skipped += 1
            continue
        fills.setdefault(t["entry_date"], []).append(
            ("open", t["symbol"], shares, ep))
        if t.get("exit_date"):
            fills.setdefault(t["exit_date"], []).append(
                ("close", t["symbol"], shares, xp))
    price_by_date = {}
    for b in eval_bars:
        price_by_date.setdefault(b["trade_date"], {})[b["symbol"]] = float(b["close"])
    opened = set()
    for day in sessions:
        sim.step_day()
        for kind, sym, qty, px in fills.get(day, []):
            if kind == "open":
                if sym not in opened:
                    sim.open_position(sym, "synthetic", qty, px, day)
                    opened.add(sym)
            elif sym in opened:
                sim.close_position(sym, px, day)
                opened.discard(sym)
        sim.mark_to_market(price_by_date.get(day, {}))
    rep = sim.report()
    rep["horizon"] = HORIZON_LABEL[horizon]
    rep["skipped_trades_without_fill"] = skipped
    rep["unresolved_positions_marked"] = sum(
        1 for p in sim.positions.values() if p.status == "OPEN")
    return rep


def run_synthetic_suite():
    results = {}
    for name, options in VARIANTS.items():
        sessions, cutoff, candidate, bars = _fixture(options)
        # Place the decision in a declared untouched final holdout. Discard
        # any earlier label already known to overlap its start.
        folds = backtesting_engine.walk_forward_partitions(
            sessions, n_folds=1, min_train=8, min_val=4, min_oos=134, embargo_sessions=2)
        holdout = folds[0]["out_of_sample"]
        assert cutoff[:10] == holdout[0]
        configuration = {"strategy": "trend_momentum", "partitions": folds, "horizons": scanner_backtest.HOLDING_SESSIONS,
                         "minimum_order_rules": dict(order_quantity=100, lot_size=10, participation_pct=5,
                                                     price_increment="0.10", impact_bps_at_cap=options.get("impact", "0")),
                         "round_trip_cost_pct": options.get("cost_pct", "0.8"),
                         "round_trip_slippage_pct": options.get("slippage_pct", "0.2"),
                         "sellable_after_sessions": 2}
        manifest = {"schema": SCHEMA, "classification": "synthetic_research_only",
                    "dataset_sha256": digest({"bars": bars, "sessions": sessions}),
                    "scanner_input_sha256": digest(candidate), "configuration_sha256": digest(configuration),
                    "methodology_version": backtesting_engine.METHODOLOGY_VERSION,
                    "configuration": configuration}
        outputs = {}
        for horizon in HORIZONS:
            view = evaluate_candidate(candidate, horizon=horizon, decision_time=cutoff)
            plan = (view.get("trade_plan") or {}).get("plan")
            record = freeze_signal(
                symbol=candidate["symbol"], decision_time=cutoff, horizon=horizon, action="NO TRADE",
                methodology=SCHEMA, evidence=[], details={"research_action": view["horizon_action"],
                    "dataset_sha256": manifest["dataset_sha256"], "component_scores": view["score"],
                    "risk_gates": view["risk_gates"], "trade_plan": plan, "reasons": view["reasons"]})
            signals = []
            if view["horizon_action"] == "BUY" and plan:
                def level(price):
                    return {"price": price, "evidence_status": "verified", "available_at": cutoff,
                            "source_id": "synthetic-fixture", "evidence_id": record["signal_id"]}
                signals.append({
                    "symbol": candidate["symbol"], "horizon": horizon, "decision_time": cutoff,
                    "decision_date": cutoff[:10], "signal_id": record["signal_id"],
                    "strategy_id": configuration["strategy"], "sample_partition": "out_of_sample",
                    "stop": level(plan["structural_stop"]), "target": level(plan["objectives"][0]["price"]),
                })
            replay = scanner_backtest.replay_strategy_horizon(
                strategy_id=configuration["strategy"], horizon=horizon, signals=signals,
                bars_by_symbol={candidate["symbol"]: bars}, partition="out_of_sample", sessions=sessions,
                execution=configuration["minimum_order_rules"],
                round_trip_cost_pct=configuration["round_trip_cost_pct"],
                round_trip_slippage_pct=configuration["round_trip_slippage_pct"],
                sellable_after_sessions=configuration["sellable_after_sessions"])
            outputs[horizon] = {"signal": record, "replay": replay}
        eval_bars = _eval_bars(bars, candidate["symbol"])
        qa_bars = _qa_bars(bars, candidate["symbol"])
        hp_trades = []
        for horizon, out in outputs.items():
            hp_trades.extend(_horizon_trades(out["replay"], horizon))
        qa = {
            "dataset_audit": backtest_qa_bias.audit_bars(
                qa_bars, label=name,
                calendar_dates=set(sessions)).to_dict(),
            "stress_suite": backtest_robustness.run_stress_suite(eval_bars),
            "signal_evaluation": signal_evaluation.signal_report(
                _signal_inputs(outputs, candidate["symbol"], cutoff),
                eval_bars),
            "horizon_performance": horizon_performance.full_report(
                hp_trades, label=name),
            "portfolio_simulation": {
                horizon: _portfolio_sim(out["replay"], eval_bars,
                                        sessions, horizon)
                for horizon, out in outputs.items()},
        }
        results[name] = {"assumptions": options, "manifest": manifest,
                         "horizons": outputs, "qa": qa}
    return {"schema": SCHEMA, "status": "BACKTEST_BLOCKED_DATA", "production_eligible": False,
            "certified_backtest": False, "historical_performance_claimed": False,
            "admitted_records": 0, "data_dependencies": BLOCKERS, "synthetic_scenarios": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = json.dumps(run_synthetic_suite(), indent=2, sort_keys=True, allow_nan=False) + "\n"
    if args.output:
        with args.output.open("x") as file:
            file.write(report)
    else:
        print(report, end="")


if __name__ == "__main__":
    main()
