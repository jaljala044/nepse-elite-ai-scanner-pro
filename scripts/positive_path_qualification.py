#!/usr/bin/env python3
"""T12 — positive-path scanner & backtesting qualification.

Drives the REAL consumer chain with a rich synthetic point-in-time
dataset (no certified bundle required — this exercises the research
decision layer, not admission):

  verified OHLCV + floorsheet broker rows + sector membership +
  session calendar evidence
    -> build_feature_snapshot (real contracts/admission gates)
    -> component_feature_bundles / aggregate_scores
    -> adapt_feature_snapshot_to_strategy_evidence
    -> evaluate_strategy  (6 strategies x 4 horizons)
    -> qualify_scanner_signal (8 components, 7 gates, trade plan,
       cost/slippage -> net reward:risk) for all 4 horizons
    -> calculate_risk_limited_position + evaluate_execution_constraints
    -> settlement_aware_exit_status + portfolio_ledger settlement
    -> scanner_backtest.replay_strategy_horizon (real fills, T+2 lock,
       stop-gap, costs) -> orders -> portfolio_ledger -> reconciliation

Every reported number is recomputed independently inside this script
(Decimal math) and compared to the module output. All outputs remain
RESEARCH_ONLY; production flags must stay False/disabled.

Usage: python3 scripts/positive_path_qualification.py \
    [--evidence deploy/staging/evidence/positive_path_qualification.json]
Exit 0 only if every check passes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.feature_pipeline import build_feature_snapshot            # noqa: E402
from app.scanner_strategy_integration import (                     # noqa: E402
    adapt_feature_snapshot_to_strategy_evidence)
from app.scanner_strategy_lab import (                             # noqa: E402
    STRATEGIES, evaluate_strategy, settlement_aware_exit_status)
from app.scanner_signal_qualification import (                     # noqa: E402
    WEIGHTS as Q_WEIGHTS, HORIZONS as Q_HORIZONS,
    qualify_scanner_signal)
from app.scanner_trade_plan import build_evidence_backed_trade_plan  # noqa: E402
from app.scanner_risk_engine import (                              # noqa: E402
    calculate_risk_limited_position, evaluate_execution_constraints)
from app.scanner_backtest import replay_strategy_horizon           # noqa: E402
from app import backtesting_engine as be                           # noqa: E402

DIGEST = "d" * 64
N_SESSIONS = 260
START = date(2025, 10, 1)
SESSIONS = [(START + timedelta(days=i)).isoformat() for i in range(N_SESSIONS)]
LAST = SESSIONS[-1]
DECISION_TIME = (date.fromisoformat(LAST) + timedelta(days=1)).isoformat() + "T12:00:00Z"
# Provenance timestamp for harness-supplied evidence: after the last
# session's available_at (2026-06-17T16:00Z) but BEFORE the decision
# cutoff (2026-06-18T12:00Z) — anything later is correctly rejected.
AVAILABLE = "2026-06-18T10:00:00Z"
NPT = timezone(timedelta(hours=5, minutes=45))

# Bundle feature -> qualification component name. The pipeline emits
# minervini_trend_template as "trend", volume_vsa_features as "volume"
# and broker_footprint_features as "broker"; the qualification layer
# names the same upstream outputs minervini/vsa/broker_footprint.
# smc stays experimental_only upstream and is never admitted.
BUNDLE_TO_QUAL = {
    "wyckoff": "wyckoff",
    "trend": "minervini",
    "relative_strength": "relative_strength",
    "broker": "broker_footprint",
    "volume": "vsa",
    "liquidity": "liquidity",
    "sector": "sector",
    "smc": "smc",
}

RATES = {"AAA": 0.0, "BBB": 0.0005, "CCC": -0.0002, "DDD": 0.0003}


def _px(symbol: str, i: int) -> float:
    """Deterministic synthetic close. AAA follows an accumulation range
    (i<150), a volume-backed markup breakout (150-160), a dry-up retest
    of the breakout zone (161-168) and a steady markup leg (169+); the
    final bar carries a volume surge closing near its high so the VSA
    layer observes real bullish evidence. Other symbols stay flat."""
    if symbol == "AAA":
        if i < 150:
            c = 100 + (((i * 37) % 13) - 6) * 0.35
        elif i < 161:
            c = 101 + (i - 149) * 1.2
        elif i < 169:
            c = 114.5 - (i - 160) * 1.35
        else:
            c = 104 + (i - 168) * 1.0
        return round(c + ((i % 7) - 3) * 0.05, 2)
    base = {"BBB": 200.0, "CCC": 50.0, "DDD": 80.0}[symbol]
    return round(base * (1 + RATES[symbol]) ** i + (i % 7) * 0.05, 2)


def _vol(symbol: str, i: int) -> int:
    """AAA volume: expansion through the breakout, dry-up on the retest,
    spike on the final bar; other symbols linear."""
    base = 5000 + i * 11
    if symbol == "AAA":
        if 148 <= i <= 162:
            return int(base * 2.2)
        if 163 <= i <= 172:
            return int(base * 0.55)
        if i == N_SESSIONS - 1:
            return int(base * 2.5)
    return base


def build_records():
    rows = []
    for i, day in enumerate(SESSIONS):
        avail = day + "T16:00:00Z"
        for sym in RATES:
            c = _px(sym, i)
            prev = _px(sym, i - 1) if i else c
            o = round(prev * 1.001, 2)
            h = round(max(o, c) * 1.005, 2)
            lo = round(min(o, c) * 0.995, 2)
            vol = _vol(sym, i)
            row = {
                "record_type": "ohlcv", "symbol": sym, "session_date": day,
                "available_at": avail, "open": o, "high": h, "low": lo,
                "close": c, "previous_close": prev, "volume": vol,
                "source_validation_status": "verified", "source_id": "syn-ohlcv-v1",
                "source_payload_sha256": DIGEST,
                "price_basis_status": "verified_unadjusted_no_actions",
                "corporate_action_status": "clear",
            }
            # liquidity_tradability_features requires verified quote/
            # turnover fields on the last 20 sessions for >=80% of the
            # expected universe — supply them for every symbol.
            if i >= N_SESSIONS - 20:
                row.update({
                    "turnover": round(c * vol, 2),
                    "trade_count": vol // 10,
                    "best_bid": round(c * 0.999, 2),
                    "best_ask": round(c * 1.001, 2),
                    "bid_depth": 10000, "ask_depth": 10000,
                })
            rows.append(row)
        idx_close = round(1000 * (1 + 0.001) ** i, 2)
        rows.append({
            "record_type": "index_ohlcv", "index_code": "NEPSE",
            "session_date": day, "available_at": avail, "close": idx_close,
            "source_validation_status": "verified", "finality_status": "final",
            "source_id": "syn-nepse-index-v1", "source_payload_sha256": DIGEST,
        })
    # verified floorsheet broker party rows for AAA, last 20 sessions.
    # B1 persistent net buyer, B2 net seller -> nonzero footprint.
    for i in range(N_SESSIONS - 20, N_SESSIONS):
        day, avail = SESSIONS[i], SESSIONS[i] + "T16:00:00Z"
        for broker, side, amount in (("B1", "buy", "60"), ("B1", "sell", "20"),
                                     ("B2", "buy", "20"), ("B2", "sell", "60")):
            rows.append({
                "record_type": "broker", "available_at": avail,
                "trade_date": day, "symbol": "AAA", "side": side,
                "amount": amount, "quantity": "10",
                "identity_status": "verified",
                "broker_entity_id": broker, "source_broker_code": broker,
                "session_calendar_status": "confirmed_open",
                "floorsheet_coverage_status": "verified_complete",
                "source_validation_status": "verified",
                "source_id": "syn-floorsheet-v1",
                "source_payload_sha256": DIGEST,
            })
    return rows


def calendar_manifest(days):
    return {
        "manifest_id": "syn-calendar-v1", "status": "verified_complete",
        "source_id": "syn-primary-calendar", "source_payload_sha256": DIGEST,
        "evidence_tier": "primary_exchange", "reviewed": True,
        "expected_session_count": len(days),
        "session_dates_sha256": hashlib.sha256(
            "\n".join(days).encode()).hexdigest(),
        "first_session_date": days[0], "last_session_date": days[-1],
        "available_at": days[-1] + "T16:00:00Z",
    }


def calendar_evidence(days):
    return [{
        "date": d, "status": "verified", "session_status": "confirmed_open",
        "evidence_id": "sess-" + d, "source_id": "syn-primary-calendar",
        "source_payload_sha256": DIGEST, "evidence_tier": "primary_exchange",
        "reviewed": True, "available_at": d + "T16:00:00Z",
    } for d in days]


def sector_membership():
    out = {}
    for sym, sector in (("AAA", "BANK"), ("BBB", "BANK"),
                        ("CCC", "INSURANCE"), ("DDD", "INSURANCE")):
        out[sym] = {
            "sector_code": sector, "status": "verified",
            "as_of_status": "verified",
            "effective_from": "2020-01-01", "effective_to": None,
            "source_id": "syn-sector-master-v1",
            "source_payload_sha256": DIGEST,
        }
    return out


def evidence_manifest(features):
    """Synthetic trusted-ledger provenance for each bundle feature."""
    return {"AAA": {f: {"status": "verified",
                       "source_id": "syn-evidence-ledger-v1",
                       "evidence_id": f"EV-{f}-AAA",
                       "available_at": AVAILABLE}
                    for f in features}}


def prov(eid, avail=AVAILABLE):
    return {"price": None, "evidence_status": "verified",
            "source_id": "syn-levels-v1", "evidence_id": eid,
            "available_at": avail}


def independent_weighted(components):
    """Independent recomputation of qualify's weighted score/coverage."""
    cov = Decimal(0); weighted = Decimal(0)
    for name, w in Q_WEIGHTS.items():
        item = components.get(name)
        if not isinstance(item, dict):
            continue
        score = Decimal(str(item["score"]))
        cov += Decimal(w); weighted += score * Decimal(w)
    coverage = cov / Decimal(100)
    score = weighted / cov if cov else None
    return coverage, score


def independent_net_rr(entry, stop, t1, costs, slip):
    rate = (Decimal(str(costs)) + Decimal(str(slip))) / Decimal(100)
    e, s, t = Decimal(str(entry)), Decimal(str(stop)), Decimal(str(t1))
    loss = e - s + (e + s) * rate / 2
    reward = t - e - (t + e) * rate / 2
    return reward / loss if loss > 0 else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--evidence",
                    default=str(ROOT / "deploy/staging/evidence/"
                                "positive_path_qualification.json"))
    args = ap.parse_args()
    checks, failures = [], []

    def check(name, ok, detail=""):
        checks.append({"check": name, "pass": bool(ok), "detail": detail})
        if not ok:
            failures.append(name)
        return ok

    # ---------- A. point-in-time feature pipeline ----------
    records = build_records()
    snap = build_feature_snapshot(
        records, DECISION_TIME, ["AAA", "BBB", "CCC", "DDD"],
        sector_membership=sector_membership(),
        expected_sector_members={"BANK": ["AAA", "BBB"],
                                 "INSURANCE": ["CCC", "DDD"]},
        session_dates=SESSIONS,
        session_calendar_evidence=calendar_evidence(SESSIONS),
        session_calendar_manifest=calendar_manifest(SESSIONS))
    ic = snap["input_contracts"]
    check("calendar_verified", ic["canonical_session_calendar"] == "verified")
    check("ohlcv_contract_score_eligible",
          ic["ohlcv"]["score_eligible"] is True,
          f"admitted={ic['ohlcv']['admitted_rows']}/{ic['ohlcv']['input_rows']}")
    check("broker_contract_score_eligible",
          ic["broker_floorsheet"]["score_eligible"] is True)
    check("sector_membership_contract_ok",
          ic["sector_membership"]["score_eligible"] is True)

    bundle = snap["component_feature_bundles"]["AAA"]
    observed = {k: v.get("score") for k, v in bundle.items()
                if isinstance(v, dict) and v.get("status") == "observed"
                and v.get("score") is not None}
    check("aaa_components_observed", len(observed) >= 6,
          f"observed={sorted(observed)}")
    check("smc_never_admitted",
          bundle["smc"].get("status") == "experimental_only"
          and bundle["smc"].get("score") is None)

    # strategy adapter + all 6 strategies x 4 horizons
    manifest = evidence_manifest(list(bundle.keys()))
    adapted = adapt_feature_snapshot_to_strategy_evidence(
        feature_snapshot=snap, evidence_manifest=manifest,
        decision_time=DECISION_TIME)
    strat_results = {}
    for sid in STRATEGIES:
        for hz in Q_HORIZONS:
            r = evaluate_strategy(
                strategy_id=sid, symbol="AAA", horizon=hz,
                decision_time=DECISION_TIME, history_sessions=N_SESSIONS,
                feature_evidence=adapted["symbols"]["AAA"][sid]["feature_evidence"])
            strat_results[f"{sid}/{hz}"] = {
                "status": r["status"], "action": r["action"],
                "score": r["score"], "coverage_pct": r["evidence_coverage_pct"],
                "history_passed": r["history_passed"]}
            check(f"strategy_{sid}_{hz}_research_only",
                  r["action"] in ("RESEARCH_ONLY_NO_TRADE", "NO_TRADE")
                  and r["production_enabled"] is False
                  and r["history_passed"] is True)

    # independent recomputation for trend_momentum/swing
    fe = adapted["symbols"]["AAA"]["trend_momentum"]["feature_evidence"]
    spec = STRATEGIES["trend_momentum"]
    clusters = {}
    for feat, w in spec["weights"].items():
        item = fe.get(feat)
        if isinstance(item, dict):
            clusters.setdefault(spec["clusters"][feat], []).append(
                (feat, Decimal(w), Decimal(str(item["score"]))))
    exp_cov = Decimal(0); exp_pts = Decimal(0)
    for members in clusters.values():
        cap = max(m[1] for m in members)
        sel = max(members, key=lambda m: (m[2], m[1]))
        exp_cov += cap; exp_pts += sel[2] * cap
    exp_cov_pct = exp_cov / Decimal(sum(spec["weights"].values())) * 100
    exp_score = exp_pts / exp_cov if exp_cov else None
    got = strat_results["trend_momentum/swing"]
    check("strategy_score_independent",
          got["score"] is not None and exp_score is not None
          and abs(Decimal(got["score"]) - exp_score) < Decimal("0.000001")
          and abs(Decimal(got["coverage_pct"]) - exp_cov_pct) < Decimal("0.000001"),
          f"expected score={exp_score} cov={exp_cov_pct} got={got}")

    # ---------- B. signal qualification: 8 components, 4 horizons ----------
    component_evidence = {}
    for bname, qname in BUNDLE_TO_QUAL.items():
        feat = bundle.get(bname)
        if isinstance(feat, dict) and feat.get("status") == "observed" \
                and feat.get("score") is not None:
            component_evidence[qname] = {
                "score": feat["score"], "status": "verified",
                "source_id": "syn-evidence-ledger-v1",
                "evidence_id": f"EV-{bname}-AAA",
                "available_at": AVAILABLE}
    gates = {g: {"status": "verified", "source_id": "syn-gates-v1",
                 "evidence_id": f"GATE-{g}", "available_at": AVAILABLE}
             for g in ("market", "sector", "broker", "liquidity",
                       "execution", "corporate_actions", "source_quality")}

    # trade-plan levels derived from REAL synthetic bars (last 20 sessions)
    last_bars = []
    for i in range(N_SESSIONS - 20, N_SESSIONS):
        c = _px("AAA", i); prev = _px("AAA", i - 1)
        last_bars.append({"open": round(prev * 1.001, 2),
                          "high": round(max(prev, c) * 1.005, 2),
                          "low": round(min(prev, c) * 0.995, 2),
                          "close": c})
    entry_low = min(b["low"] for b in last_bars[-5:])
    entry_high = max(b["high"] for b in last_bars[-5:])
    # swing-structure stop: below the recent 5-session low; targets far
    # enough to clear the >=2 net reward:risk gate at 0.4%/0.2% costs.
    stop_px = round(min(b["low"] for b in last_bars[-5:]) * 0.995, 2)
    t1_px = round(entry_high * 1.18, 2)
    t2_px = round(entry_high * 1.30, 2)
    t3_px = round(entry_high * 1.45, 2)

    def lvl(price, eid):
        return {"price": f"{price:.2f}", "evidence_status": "verified",
                "source_id": "syn-levels-v1", "evidence_id": eid,
                "available_at": AVAILABLE}

    plan = build_evidence_backed_trade_plan(
        symbol="AAA", horizon="swing", decision_time=DECISION_TIME,
        levels={
            "entry": {"low": f"{entry_low:.2f}", "high": f"{entry_high:.2f}",
                      "price": f"{entry_high:.2f}",
                      "evidence_status": "verified", "source_id": "syn-levels-v1",
                      "evidence_id": "LVL-ENTRY", "available_at": AVAILABLE},
            "stop": lvl(stop_px, "LVL-STOP"),
            "T1": lvl(t1_px, "LVL-T1"), "T2": lvl(t2_px, "LVL-T2"),
            "T3": lvl(t3_px, "LVL-T3"),
        },
        round_trip_cost_pct="0.40", slippage_pct="0.20")
    check("trade_plan_ready",
          plan["status"] == "research_plan_ready_for_human_review",
          f"errors={plan['errors']}")

    qual_results = {}
    for hz in Q_HORIZONS:
        tp = {
            "entry": f"{entry_high:.2f}", "stop": f"{stop_px:.2f}",
            "T1": f"{t1_px:.2f}", "T2": f"{t2_px:.2f}", "T3": f"{t3_px:.2f}",
            "round_trip_cost_pct": "0.40", "slippage_pct": "0.20",
            "invalidation": f"close below {stop_px:.2f}"}
        r = qualify_scanner_signal(
            symbol="AAA", decision_time=DECISION_TIME, horizon=hz,
            component_evidence=component_evidence, gates=gates,
            trade_plan=tp)
        exp_cov, exp_score = independent_weighted(component_evidence)
        exp_rr = independent_net_rr(entry_high, stop_px, t1_px, "0.40", "0.20")
        ok_math = (
            exp_cov is not None and exp_score is not None
            and Decimal(r["score_coverage_pct"]) == (exp_cov * 100)
            and Decimal(r["overall_score"]) == exp_score
            and r["trade_plan"]["net_reward_risk"] is not None
            and abs(Decimal(r["trade_plan"]["net_reward_risk"]) - exp_rr)
            < Decimal("0.000001"))
        check(f"qualify_{hz}_math_verified", ok_math,
              f"cov={r['score_coverage_pct']} score={r['overall_score']} "
              f"rr={r['trade_plan']['net_reward_risk']}")
        check(f"qualify_{hz}_research_only",
              r["production_recommendations_enabled"] is False
              and r["production_promotion_allowed"] is False)
        check(f"qualify_{hz}_smc_honestly_missing",
              "smc" not in r["component_scores"]
              and Decimal(r["score_coverage_pct"]) < 100)
        qual_results[hz] = {"action": r["action"], "status": r["status"],
                            "score": r["overall_score"],
                            "coverage_pct": r["score_coverage_pct"],
                            "net_rr": r["trade_plan"]["net_reward_risk"],
                            "gate_failures": r["gate_failures"]}
    n_qualified = sum(1 for v in qual_results.values()
                      if v["action"] == "BUY")
    check("positive_path_qualified", n_qualified >= 1,
          f"qualified_horizons={n_qualified}/4 {qual_results}")

    # ---------- C. cost sensitivity ----------
    base = dict(symbol="AAA", decision_time=DECISION_TIME, horizon="swing",
                component_evidence=component_evidence, gates=gates)
    flips = []
    for costs, slip in (("0", "0"), ("0.4", "0.2"), ("1.0", "0.5"),
                        ("2.0", "1.0"), ("5.0", "2.5")):
        tp = {"entry": f"{entry_high:.2f}", "stop": f"{stop_px:.2f}",
              "T1": f"{t1_px:.2f}", "round_trip_cost_pct": costs,
              "slippage_pct": slip}
        r = qualify_scanner_signal(trade_plan=tp, **base)
        exp = independent_net_rr(entry_high, stop_px, t1_px, costs, slip)
        got_rr = (Decimal(r["trade_plan"]["net_reward_risk"])
                  if r["trade_plan"]["net_reward_risk"] is not None else None)
        check(f"cost_sensitivity_{costs}_{slip}_math",
              exp is not None and got_rr is not None
              and abs(got_rr - exp) < Decimal("0.000001"))
        flips.append({"cost": costs, "slip": slip, "action": r["action"],
                      "net_rr": str(got_rr) if got_rr else None,
                      "plan_errors": r["trade_plan_errors"]})
    check("cost_sensitivity_blocks_low_rr",
          any(f["action"] == "NO_TRADE"
              and "net_T1_reward_risk_below_2" in f["plan_errors"]
              for f in flips[1:]),
          f"flips={flips}")
    check("zero_cost_still_requires_structure",
          flips[0]["action"] == "BUY" or flips[0]["plan_errors"] == [])

    # ---------- D. portfolio risk + execution constraints ----------
    adv = sum(5000 + i * 11 for i in range(N_SESSIONS - 20, N_SESSIONS)) / 20
    risk = calculate_risk_limited_position(
        equity="100000", available_cash="100000",
        entry_price=f"{entry_high:.2f}", structural_stop=f"{stop_px:.2f}",
        average_daily_volume=f"{adv:.2f}",
        round_trip_cost_pct="0.4", slippage_pct="0.2",
        settlement_gap_stress_pct="5")
    # independent recomputation of the four caps
    half = (Decimal("0.4") + Decimal("0.2")) / Decimal(200)
    stressed = Decimal(f"{stop_px:.2f}") * (Decimal("1") - Decimal("5") / 100)
    eff_e = Decimal(f"{entry_high:.2f}") * (1 + half)
    eff_x = stressed * (1 - half)
    rps = eff_e - eff_x
    caps = {
        "risk": int((Decimal(100000) * Decimal("1") / 100) / rps),
        "cash": int(Decimal(100000) / (Decimal(f"{entry_high:.2f}") * (1 + half))),
        "allocation": int((Decimal(100000) * Decimal("20") / 100)
                          / (Decimal(f"{entry_high:.2f}") * (1 + half))),
        "liquidity": int(Decimal(f"{adv:.2f}") * Decimal("5") / 100),
    }
    caps["liquidity_adv"] = caps.pop("liquidity")
    exp_qty = min(caps.values())
    check("risk_sizing_quantity_independent",
          risk["status"] == "sized_for_human_review"
          and risk["quantity"] == exp_qty
          and risk["quantity_caps"] == caps,
          f"got={risk.get('quantity')} caps={risk.get('quantity_caps')} "
          f"expected={exp_qty}")

    exec_ok = evaluate_execution_constraints(
        quote_available=True, quote_age_seconds=5, max_quote_age_seconds=30,
        circuit_state="normal", spread_pct="0.5", max_spread_pct="2",
        bid_depth_value="5000000", required_exit_value="2000000",
        broker_confirmed_sellable_quantity=10)
    exec_bad = evaluate_execution_constraints(
        quote_available=True, quote_age_seconds=120, max_quote_age_seconds=30,
        circuit_state="halted", spread_pct="9", max_spread_pct="2",
        bid_depth_value="100", required_exit_value="2000000",
        broker_confirmed_sellable_quantity=0)
    check("execution_gate_pass", exec_ok["status"]
          == "execution_checks_passed_for_human_review")
    check("execution_gate_fail_closed",
          exec_bad["status"] == "blocked"
          and set(exec_bad["failures"]) >=
          {"quote_stale", "circuit_or_halt_restriction",
           "spread_unavailable_or_excessive",
           "bid_depth_insufficient_for_exit"})

    # ---------- E. settlement-aware exits ----------
    st = settlement_aware_exit_status(
        stop_triggered=False, position_quantity=10,
        broker_confirmed_sellable_quantity=10,
        sellable_from_date=LAST, decision_date=LAST,
        current_price=str(entry_high))
    check("settlement_hold", st["state"] == "HOLD_OR_MONITOR")
    st2 = settlement_aware_exit_status(
        stop_triggered=True, position_quantity=10,
        broker_confirmed_sellable_quantity=0,
        sellable_from_date="2026-12-31", decision_date=LAST,
        current_price=str(entry_high))
    check("settlement_exit_pending", st2["state"] == "EXIT_PENDING")
    st3 = settlement_aware_exit_status(
        stop_triggered=True, position_quantity=10,
        broker_confirmed_sellable_quantity=4,
        sellable_from_date=LAST, decision_date=LAST,
        current_price=str(entry_high))
    check("settlement_partial", st3["state"]
          == "PARTIAL_EXIT_POSSIBLE_REMAINDER_PENDING")
    st4 = settlement_aware_exit_status(
        stop_triggered=True, position_quantity=10,
        broker_confirmed_sellable_quantity=10,
        sellable_from_date=LAST, decision_date=LAST,
        current_price=str(entry_high))
    check("settlement_executable", st4["state"]
          == "EXIT_EXECUTABLE_SUBJECT_TO_MARKET_LIQUIDITY")

    # ---------- F. historical replay: all 4 horizons, real costs ----------
    bars = []
    for i, day in enumerate(SESSIONS):
        c = _px("AAA", i); prev = _px("AAA", i - 1)
        bars.append({"date": day,
                     "open": round(prev * 1.001, 2),
                     "high": round(max(prev, c) * 1.005, 2),
                     "low": round(min(prev, c) * 0.995, 2),
                     "close": c, "volume": _vol("AAA", i),
                     "evidence_status": "verified",
                     "source_id": "syn-ohlcv-v1",
                     "evidence_id": f"BAR-{day}",
                     "available_at": day + "T16:00:00Z"})
    replay = {}
    all_trades = []
    for hz in Q_HORIZONS:
        # signal early enough that the full holding window fits
        sig_idx = {"t_plus_2": 200, "swing": 180,
                   "positional": 120, "investment": 60}[hz]
        sig_day = SESSIONS[sig_idx]
        # Derive both levels only from completed bars available before the
        # decision cutoff. The next-session open is an execution price and
        # must never be used to construct a pre-decision target.
        entry_i = sig_idx + 1
        sig_entry = bars[entry_i]["open"]
        # The signal-day candle closes at 16:00 UTC, after the 15:00 NPT
        # decision cutoff (09:15 UTC). Build stop support from the 15
        # completed sessions strictly before the signal day.
        stop_source_bars = bars[sig_idx - 15:sig_idx]
        sig_stop = round(min(b["low"] for b in stop_source_bars) * 0.98, 2)
        decision_dt = datetime.fromisoformat(sig_day + "T15:00:00+05:45")
        check(f"replay_{hz}_stop_levels_pre_cutoff",
              len(stop_source_bars) == 15
              and all(datetime.fromisoformat(
                  b["available_at"].replace("Z", "+00:00")) <= decision_dt
                      for b in stop_source_bars))
        level_available_at = bars[sig_idx - 1]["available_at"]
        sig_target = round(bars[sig_idx - 1]["close"] * 1.15, 2)
        check(f"replay_{hz}_risk_levels_available_before_decision",
              datetime.fromisoformat(
                  level_available_at.replace("Z", "+00:00")) <= decision_dt)
        sig = {"strategy_id": "trend_momentum", "horizon": hz,
               "symbol": "AAA", "decision_date": sig_day,
               "decision_time": sig_day + "T15:00:00+05:45",
               "sample_partition": "out_of_sample",
               "signal_id": f"SIG-{hz}",
               "stop": {"price": f"{sig_stop:.2f}",
                        "evidence_status": "verified",
                        "source_id": "syn-levels-v1",
                        "evidence_id": f"STP-{hz}",
                        "available_at": level_available_at},
               "target": {"price": f"{sig_target:.2f}",
                          "evidence_status": "verified",
                          "source_id": "syn-levels-v1",
                          "evidence_id": f"TGT-{hz}",
                          "available_at": level_available_at}}
        rep = replay_strategy_horizon(
            strategy_id="trend_momentum", horizon=hz, signals=[sig],
            bars_by_symbol={"AAA": bars}, partition="out_of_sample",
            round_trip_cost_pct="0.40", round_trip_slippage_pct="0.20",
            sellable_after_sessions=2)
        replay[hz] = {"sample_size": rep["metrics"]["sample_size"],
                      "rejected": rep["metrics"]["rejected_signals"],
                      "trades": rep["trades"]}
        trade = rep["trades"][0] if rep["trades"] else {}
        check(f"replay_{hz}_one_trade_after_settlement_lock",
              rep["metrics"]["sample_size"] == 1
              and bool(trade)
              and trade["exit_reason"]
              in ("target", "stop", "time_exit_close",
                  "stop_exit_after_settlement_lock")
              and trade["holding_sessions"] > trade["settlement_lock_sessions"]
              and (trade["exit_reason"] != "stop_exit_after_settlement_lock"
                   or trade["stop_triggered_during_lock"] is True))
        all_trades.extend(rep["trades"])

    # zero-cost control: net must equal gross exactly (same swing signal)
    sig_day0 = SESSIONS[180]
    z_idx = 181
    z_stop = round(min(b["low"] for b in bars[165:180]) * 0.98, 2)
    z_target = round(bars[z_idx - 2]["close"] * 1.15, 2)

    def _sig(sid, day, idx, stop, target, level_available_at):
        return {"strategy_id": "trend_momentum", "horizon": "swing",
                "symbol": "AAA", "decision_date": day,
                "decision_time": day + "T15:00:00+05:45",
                "sample_partition": "out_of_sample", "signal_id": sid,
                "stop": {"price": f"{stop:.2f}", "evidence_status": "verified",
                         "source_id": "syn-levels-v1", "evidence_id": "STP-" + sid,
                         "available_at": level_available_at},
                "target": {"price": f"{target:.2f}", "evidence_status": "verified",
                           "source_id": "syn-levels-v1", "evidence_id": "TGT-" + sid,
                           "available_at": level_available_at}}

    # Adversarial settlement-lock case: use only the prior completed close
    # to place a stop that is below the next-session entry but breached by
    # the entry-session low. The replay must hold the triggered exit until
    # the first sellable session and fill at that session's open.
    lock_sig_day = SESSIONS[180]
    lock_entry_idx = 181
    lock_first_sellable_idx = lock_entry_idx + 2
    lock_prior_close = bars[179]["close"]
    lock_stop = round(lock_prior_close * 1.005, 2)
    lock_target = round(lock_prior_close * 1.50, 2)
    lock_sig = _sig("SIG-SETTLEMENT-LOCK", lock_sig_day,
                    lock_entry_idx, lock_stop, lock_target,
                    bars[lock_entry_idx - 2]["available_at"])
    lock_rep = replay_strategy_horizon(
        strategy_id="trend_momentum", horizon="swing", signals=[lock_sig],
        bars_by_symbol={"AAA": bars}, partition="out_of_sample",
        round_trip_cost_pct="0.40", round_trip_slippage_pct="0.20",
        sellable_after_sessions=2)
    lock_trade = lock_rep["trades"][0] if lock_rep["trades"] else {}
    check("settlement_lock_stop_waits_for_first_sellable_open",
          lock_rep["metrics"]["sample_size"] == 1
          and bool(lock_trade)
          and lock_trade["exit_reason"] == "stop_exit_after_settlement_lock"
          and lock_trade["stop_triggered_during_lock"] is True
          and lock_trade["exit_date"] == bars[lock_first_sellable_idx]["date"]
          and Decimal(lock_trade["exit_price"])
              == Decimal(str(bars[lock_first_sellable_idx]["open"]))
          and lock_trade["holding_sessions"] == 3)

    sig0 = _sig("SIG-ZERO", sig_day0, z_idx, z_stop, z_target,
                bars[z_idx - 2]["available_at"])
    rep0 = replay_strategy_horizon(
        strategy_id="trend_momentum", horizon="swing", signals=[sig0],
        bars_by_symbol={"AAA": bars}, partition="out_of_sample",
        round_trip_cost_pct="0", round_trip_slippage_pct="0",
        sellable_after_sessions=2)
    t0 = rep0["trades"][0]
    check("zero_cost_net_equals_gross",
          Decimal(t0["net_return_pct"]) == Decimal(t0["gross_return_pct"]),
          f"gross={t0['gross_return_pct']} net={t0['net_return_pct']}")
    # cost drag vs the 0.4/0.2 run on the same decision date
    rep_c = replay_strategy_horizon(
        strategy_id="trend_momentum", horizon="swing", signals=[sig0],
        bars_by_symbol={"AAA": bars}, partition="out_of_sample",
        round_trip_cost_pct="0.40", round_trip_slippage_pct="0.20",
        sellable_after_sessions=2)
    tc = rep_c["trades"][0]
    half = (Decimal("0.4") + Decimal("0.2")) / Decimal(200)
    e_px, x_px = Decimal(t0["entry_price"]), Decimal(t0["exit_price"])
    exp_net = (x_px * (1 - half) / (e_px * (1 + half)) - 1) * 100
    check("cost_drag_independent",
          abs(Decimal(tc["net_return_pct"]) - exp_net) < Decimal("0.000001"),
          f"expected={exp_net} got={tc['net_return_pct']}")

    # ledger: buy at first trade entry, sell at its exit
    tr = all_trades[0]
    sessions = [b["date"] for b in bars]
    marks = {b["date"]: {"AAA": b["close"]} for b in bars}
    qty = 40
    orders = [
        {"order_id": "PP-B", "symbol": "AAA", "side": "BUY",
         "quantity": qty, "price": tr["entry_price"],
         "trade_date": tr["entry_date"], "fee": "0"},
        {"order_id": "PP-S", "symbol": "AAA", "side": "SELL",
         "quantity": qty, "price": tr["exit_price"],
         "trade_date": tr["exit_date"], "fee": "0"},
    ]
    led = be.portfolio_ledger(
        initial_capital="100000", orders=orders, session_dates=sessions,
        settlement_sessions=2, mark_prices=marks,
        sector_of={"AAA": "BANK"}, max_position_pct="25",
        max_sector_pct="40")
    exp_eq = (Decimal(100000) - Decimal(tr["entry_price"]) * qty
              + Decimal(tr["exit_price"]) * qty)
    check("ledger_equity_independent",
          Decimal(led["final_equity"]) == exp_eq,
          f"expected={exp_eq} got={led['final_equity']}")
    recon = be.independent_reconciliation(led)
    check("ledger_reconciled",
          recon.get("reconciled") is True
          and recon.get("cash_residual") in ("0", "0.00", 0)
          and not recon.get("holdings_residual"),
          f"recon={recon}")

    # ---------- G. corporate-action admission restriction ----------
    ca_records = [dict(r) for r in records]
    ca_idx = max(i for i, r in enumerate(ca_records)
                 if r.get("symbol") == "AAA" and r.get("record_type") == "ohlcv")
    ca_records[ca_idx] = dict(ca_records[ca_idx],
                              corporate_action_status="pending_review")
    ca_snap = build_feature_snapshot(
        ca_records, DECISION_TIME, ["AAA"], session_dates=SESSIONS,
        session_calendar_evidence=calendar_evidence(SESSIONS),
        session_calendar_manifest=calendar_manifest(SESSIONS))
    ca_contract = ca_snap["input_contracts"]["ohlcv"]["symbols"].get("AAA", {})
    check("ca_pending_row_excluded",
          ca_contract.get("admitted_rows", 0) < ca_contract.get("input_rows", 1)
          and ca_snap["input_contracts"]["ohlcv"]["symbols"]["AAA"]
          .get("score_eligible") is False)

    evidence = {
        "schema": "agent9_positive_path_qualification/1",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "decision_time": DECISION_TIME,
        "sessions": N_SESSIONS,
        "observed_components": observed,
        "strategy_results": strat_results,
        "qualification": qual_results,
        "cost_sensitivity": flips,
        "risk_sizing": {"quantity": risk.get("quantity"),
                        "status": risk.get("status"),
                        "limiting": risk.get("limiting_constraint")},
        "execution_gate": {"pass": exec_ok["status"],
                           "failures": exec_bad["failures"]},
        "settlement_states": {"hold": st["state"], "pending": st2["state"],
                              "partial": st3["state"],
                              "executable": st4["state"]},
        "replay": replay,
        "zero_cost_control": {"gross": t0["gross_return_pct"],
                              "net": t0["net_return_pct"]},
        "cost_drag": {"expected": str(exp_net), "got": tc["net_return_pct"]},
        "ledger": {"final_equity": led["final_equity"],
                   "expected": str(exp_eq),
                   "reconciliation_residual":
                       led.get("reconciliation_residual")},
        "checks": checks,
        "passed": len(checks) - len(failures),
        "failed": len(failures),
        "failures": failures,
        "notes": [
            "All inputs synthetic; scores are REAL pipeline outputs, "
            "not fixtures. smc is experimental_only upstream and is "
            "honestly reported missing by the qualification layer.",
            "BUY/qualified_for_human_review is research review status "
            "only; production_recommendations_enabled=False everywhere.",
            "admitted_records=0; no certified bundle involved.",
        ],
    }
    out = Path(args.evidence)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(evidence, indent=2, default=str))
    print(json.dumps({"passed": evidence["passed"],
                      "failed": evidence["failed"],
                      "failures": failures,
                      "observed_components": sorted(observed),
                      "qualified_horizons": n_qualified}, indent=2))
    print(f"evidence -> {out}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
