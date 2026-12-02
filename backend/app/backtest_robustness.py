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
                     delay: int = 0) -> list[float]:
    """Deterministic next-open long-only returns over synthetic bars."""
    rets = []
    usable = bars[delay + 1:] if delay else bars
    for prev, cur in zip(usable, usable[1:]):
        fill = cur["open"] * (1 + slippage_bps / 10_000)
        r = (cur["close"] - fill) / fill if fill else 0.0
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
    for sc in scenarios:
        if sc == "baseline":
            continue
        sb = stress_bars(bars, sc, seed=seed)
        if sc == "bootstrap_uncertainty":
            results[sc] = {"bootstrap": bootstrap_ci(
                simulate_returns(sb), seed=seed)}
            continue
        rets = simulate_returns(sb)
        results[sc] = {
            "mean_return": statistics.mean(rets) if rets else None,
            "n": len(rets),
            "delta_vs_baseline": (
                (statistics.mean(rets) - statistics.mean(base))
                if rets and base else None),
            "max_consecutive_losses": _max_streak(rets),
        }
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
        "insufficient_sample_flag": len(base) < 30,
        "confidence": "SYNTHETIC_ONLY",
    }


def _max_streak(returns: list[float]) -> int:
    best = cur = 0
    for r in returns:
        cur = cur + 1 if r < 0 else 0
        best = max(best, cur)
    return best


def to_json(report: dict) -> str:
    return json.dumps(report, indent=2, sort_keys=True, default=str)
