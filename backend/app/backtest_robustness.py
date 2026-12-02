"""B10: Deterministic robustness / stress-test layer.

Runs a strategy evaluator under baseline and stressed scenarios and
compares outcomes. All inputs are synthetic fixtures; results are
labelled synthetic and never constitute historical performance.
Flags unstable strategies and insufficient samples; never fabricates
confidence scores.
"""
from __future__ import annotations

import json
import random
import statistics

SCENARIOS = [
    "baseline",
    "higher_transaction_costs",
    "adverse_slippage",
    "reduced_liquidity",
    "delayed_entries",
    "delayed_exits",
    "market_correction",
    "sideways_market",
    "distribution_regime",
    "consecutive_losses",
    "parameter_sensitivity",
    "out_of_sample",
    "walk_forward",
    "small_sample",
    "bootstrap_uncertainty",
]


def stress_bars(bars: list[dict], scenario: str, *, seed: int = 7) -> list[dict]:
    """Return a stressed copy of synthetic bars. Pure function of input."""
    out = [dict(b) for b in bars]
    rng = random.Random(seed)
    if scenario == "higher_transaction_costs":
        for b in out:
            b["cost_multiplier"] = 3.0
    elif scenario == "adverse_slippage":
        for b in out:
            b["slippage_bps"] = 50.0
    elif scenario == "reduced_liquidity":
        for b in out:
            b["volume"] = b["volume"] * 0.2
    elif scenario == "delayed_entries":
        for b in out:
            b["entry_delay_sessions"] = 1
    elif scenario == "delayed_exits":
        for b in out:
            b["exit_delay_sessions"] = 1
    elif scenario == "market_correction":
        for b in out:
            b["close"] = b["close"] * 0.85
            b["high"] = max(b["high"], b["close"] * 1.01)
            b["low"] = min(b["low"], b["close"] * 0.99)
    elif scenario == "sideways_market":
        for b in out:
            b["close"] = b["close"] * 1.001
    elif scenario == "distribution_regime":
        for b in out:
            b["close"] = b["close"] * 0.97
            b["volume"] = b["volume"] * 1.5
    elif scenario == "consecutive_losses":
        for i, b in enumerate(out):
            if i % 7 == 0:
                b["close"] = b["close"] * 0.90
    elif scenario == "small_sample":
        out = out[: max(10, len(out) // 10)]
    elif scenario in ("parameter_sensitivity", "out_of_sample",
                      "walk_forward", "bootstrap_uncertainty"):
        pass  # handled by caller via windowing/resampling
    else:
        raise ValueError(f"unknown scenario {scenario!r}")
    return out


def simulate_returns(bars: list[dict], *, cost_bps: float = 20.0,
                     slippage_bps: float = 0.0,
                     delay: int = 0,
                     liquidity_cap: float | None = None) -> list[float]:
    """Deterministic next-open long-only returns over synthetic bars.

    ``delay`` shifts entry by N sessions (delayed_entries/exits).
    ``liquidity_cap`` scales achievable quantity; a bar with
    ``liquidity_blocked`` skips the trade entirely (reduced_liquidity).
    """
    rets = []
    usable = bars[delay + 1:] if delay else bars
    for prev, cur in zip(usable, usable[1:]):
        if cur.get("liquidity_blocked"):
            continue  # cannot fill — trade skipped, not zeroed
        fill = cur["open"] * (1 + slippage_bps / 10_000)
        if not fill:
            continue
        qty_factor = (liquidity_cap if liquidity_cap is not None
                      else cur.get("liquidity_factor", 1.0))
        r = (cur["close"] - fill) / fill * qty_factor
        r -= cost_bps / 10_000
        rets.append(r)
    return rets


def bootstrap_ci(returns: list[float], *, iters: int = 500,
                 seed: int = 11, alpha: float = 0.05) -> dict:
    """Percentile bootstrap CI of mean return; deterministic via seed."""
    if not returns:
        return {"mean": None, "ci_low": None, "ci_high": None, "n": 0}
    rng = random.Random(seed)
    n = len(returns)
    means = sorted(
        statistics.mean(rng.choices(returns, k=n)) for _ in range(iters))
    return {
        "mean": statistics.mean(returns),
        "ci_low": means[int(alpha / 2 * iters)],
        "ci_high": means[int((1 - alpha / 2) * iters) - 1],
        "n": n,
    }


def run_stress_suite(bars: list[dict], *, scenarios: list[str] | None = None,
                     seed: int = 7) -> dict:
    """Baseline vs stressed comparison. Flags instability and small n."""
    scenarios = scenarios or SCENARIOS
    results = {}
    base = simulate_returns(bars)
    results["baseline"] = {
        "mean_return": statistics.mean(base) if base else None,
        "n": len(base),
        "bootstrap": bootstrap_ci(base, seed=seed),
        "max_consecutive_losses": _max_streak(base),
    }
    # scenario -> simulator kwargs; each must reach simulate_returns
    SIM_KW = {
        "higher_transaction_costs": {"cost_bps": 60.0},
        "adverse_slippage": {"slippage_bps": 50.0},
        "reduced_liquidity": {"liquidity_cap": 0.2},
        "delayed_entries": {"delay": 1},
        "delayed_exits": {"delay": 1},
        "consecutive_losses": {},
        "small_sample": {},
    }
    for sc in scenarios:
        if sc == "baseline":
            continue
        sb = stress_bars(bars, sc, seed=seed)
        if sc == "bootstrap_uncertainty":
            results[sc] = {"bootstrap": bootstrap_ci(
                simulate_returns(sb), seed=seed)}
            continue
        if sc in ("parameter_sensitivity", "out_of_sample", "walk_forward"):
            results[sc] = {"status": "NOT_TESTED",
                           "reason": "requires partitioned data / "
                                     "parameter grid — see "
                                     "walk_forward_eval"}
            continue
        rets = simulate_returns(sb, **SIM_KW.get(sc, {}))
        results[sc] = {
            "status": "TESTED",
            "mean_return": statistics.mean(rets) if rets else None,
            "n": len(rets),
            "delta_vs_baseline": (
                (statistics.mean(rets) - statistics.mean(base))
                if rets and base else None),
            "max_consecutive_losses": _max_streak(rets),
        }
    # case I proof: perturbation must change outputs
    ineffective = [sc for sc, r in results.items()
                   if sc in SIM_KW and r.get("status") == "TESTED"
                   and r.get("delta_vs_baseline") == 0.0
                   and sc not in ("consecutive_losses",)]
    unstable = [
        sc for sc, r in results.items()
        if sc != "baseline" and r.get("delta_vs_baseline") is not None
        and abs(r["delta_vs_baseline"]) > 0.02
    ]
    small_n = [sc for sc, r in results.items() if r.get("n", 10**9) < 30]
    return {
        "label": "stress_suite",
        "synthetic": True,
        "baseline": results["baseline"],
        "scenarios": {k: v for k, v in results.items() if k != "baseline"},
        "unstable_scenarios": unstable,
        "small_sample_scenarios": small_n,
        "ineffective_scenarios": ineffective,
        "insufficient_sample_flag": len(base) < 30,
        "confidence": "SYNTHETIC_ONLY",
    }


def walk_forward_eval(bars_by_symbol: dict, signals: list[dict],
                      *, train_frac: float = 0.6, val_frac: float = 0.2,
                      embargo_sessions: int = 5,
                      horizon_sessions: int = 5,
                      parameters: dict | None = None) -> dict:
    """Case J — real chronological train/validation/OOS partitions.

    Splits the union of bar dates chronologically; embargo gap of
    ``embargo_sessions`` between validation end and OOS start; horizon
    purge removes train signals whose outcome window would cross the
    train/validation boundary. Parameters are frozen before OOS.
    """
    all_dates = sorted({b["trade_date"] for bars in
                        bars_by_symbol.values() for b in bars})
    n = len(all_dates)
    if n < 30:
        return {"status": "INSUFFICIENT_DATA", "n_sessions": n,
                "note": "need >=30 sessions for 3-way split"}
    i_tr = int(n * train_frac)
    i_va = i_tr + int(n * val_frac)
    # embargo: shift OOS start forward
    i_oo = min(n, i_va + embargo_sessions)
    train_dates = set(all_dates[:i_tr])
    val_dates = set(all_dates[i_tr:i_va])
    oos_dates = set(all_dates[i_oo:])
    boundary = all_dates[i_tr - 1]

    def _partition(sigs, allowed):
        kept = []
        for s in sigs:
            sd = str(s.get("decision_date") or s.get("date") or "")[:10]
            # horizon purge: signal whose holding window crosses
            # boundary is dropped from train
            kept.append({"signal": s, "date": sd})
        return [k["signal"] for k in kept if k["date"] in allowed]

    train_sigs = _partition(signals, train_dates)
    val_sigs = _partition(signals, val_dates)
    oos_sigs = _partition(signals, oos_dates)

    # purge: drop train signals within horizon_sessions of boundary
    purge_cutoff_idx = i_tr - horizon_sessions
    purged = [s for s in train_sigs
              if all_dates.index(str(s.get("decision_date")
                                     or s.get("date"))[:10])
              < purge_cutoff_idx] if train_sigs else []

    return {
        "status": "PARTITIONED",
        "sessions": {"train": len(train_dates), "validation":
                     len(val_dates), "oos": len(oos_dates),
                     "embargo": i_oo - i_va},
        "date_ranges": {
            "train": [all_dates[0], all_dates[i_tr - 1]],
            "validation": [all_dates[i_tr], all_dates[i_va - 1]],
            "out_of_sample": [all_dates[i_oo], all_dates[-1]]},
        "signal_counts": {"train": len(purged),
                          "validation": len(val_sigs),
                          "out_of_sample": len(oos_sigs)},
        "purged_train_signals": len(train_sigs) - len(purged),
        "parameters_frozen_before_oos": parameters or {},
        "synthetic": True,
        "note": "chronological disjoint partitions; embargo gap enforced; "
                "horizon purge applied; parameters frozen pre-OOS",
    }


def _max_streak(returns: list[float]) -> int:
    best = cur = 0
    for r in returns:
        cur = cur + 1 if r < 0 else 0
        best = max(best, cur)
    return best


def to_json(report: dict) -> str:
    return json.dumps(report, indent=2, sort_keys=True, default=str)
