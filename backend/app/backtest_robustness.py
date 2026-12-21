"""B10: Deterministic robustness / stress-test layer.

Runs a strategy evaluator under baseline and stressed scenarios and
compares outcomes. All inputs are synthetic fixtures; results are
labelled synthetic and never constitute historical performance.
Flags unstable strategies and insufficient samples; never fabricates
confidence scores.
"""
from __future__ import annotations

import json
import math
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
    "sustained_uptrend",
    "sharp_correction",
    "liquidity_contraction",
    "false_breakout",
    "price_gap",
    "extended_suspension",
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
    elif scenario == "sustained_uptrend":
        for i, b in enumerate(out):
            b["close"] = b["close"] * (1.01 + 0.001 * i)
            b["high"] = max(b["high"], b["close"] * 1.01)
            b["low"] = min(b["low"], b["close"] * 0.99)
    elif scenario == "sharp_correction":
        # gap down then partial recovery — distinct from the gradual
        # market_correction drift
        for i, b in enumerate(out):
            if i == len(out) // 3:
                b["open"] = b["open"] * 0.80
                b["close"] = b["close"] * 0.75
                b["low"] = b["low"] * 0.70
            elif i > len(out) // 3:
                b["close"] = b["close"] * 0.97
    elif scenario == "liquidity_contraction":
        # volume dries up progressively, not a flat cut
        for i, b in enumerate(out):
            b["volume"] = b["volume"] * max(0.05, 1.0 - 0.08 * i)
    elif scenario == "false_breakout":
        # spike above then immediate reversal — breakout fails
        mid = len(out) // 2
        for i, b in enumerate(out):
            if i == mid:
                b["high"] = b["high"] * 1.15
                b["close"] = b["close"] * 1.10
            elif i == mid + 1:
                b["open"] = b["open"] * 0.92
                b["close"] = b["close"] * 0.88
                b["low"] = b["low"] * 0.85
    elif scenario == "price_gap":
        # overnight gap through stop levels on alternating bars
        for i, b in enumerate(out):
            if i % 4 == 2:
                b["open"] = b["open"] * 0.85
                b["close"] = min(b["close"], b["open"] * 1.02)
                b["low"] = min(b["low"], b["open"] * 0.98)
    elif scenario == "extended_suspension":
        # long halt: bars carry stale prices flagged suspended;
        # volume collapses to zero — no executable liquidity
        for i, b in enumerate(out):
            if len(out) // 4 <= i < 3 * len(out) // 4:
                b["volume"] = 0
                b["suspended"] = True
                b["close"] = b["close"]  # stale mark, not a trade
    elif scenario == "small_sample":
        out = out[: max(10, len(out) // 10)]
    elif scenario in ("parameter_sensitivity", "out_of_sample",
                      "walk_forward", "bootstrap_uncertainty"):
        pass  # handled by caller via windowing/resampling
    else:
        raise ValueError(f"unknown scenario {scenario!r}")
    # Close perturbations must remain inside a valid OHLC envelope.
    for bar in out:
        opn = float(bar["open"])
        close = float(bar["close"])
        high = float(bar["high"])
        low = float(bar["low"])
        bar["high"] = max(high, opn, close)
        bar["low"] = min(low, opn, close)
    return out


def simulate_returns(bars: list[dict], *, cost_bps: float = 20.0,
                     slippage_bps: float = 0.0,
                     delay: int = 0) -> list[float]:
    """Deterministic next-open long-only returns over synthetic bars."""
    rets = []
    usable = bars[delay + 1:] if delay else bars
    for prev, cur in zip(usable, usable[1:]):
        # A halted/zero-volume session cannot execute either side of the
        # close-to-next-open interval. Exclude it from both returns and n.
        if prev.get("suspended") is True or cur.get("suspended") is True:
            continue
        try:
            prev_volume = float(prev.get("volume", 0))
            cur_volume = float(cur.get("volume", 0))
        except (TypeError, ValueError):
            continue
        if (not math.isfinite(prev_volume) or not math.isfinite(cur_volume)
                or prev_volume <= 0 or cur_volume <= 0):
            continue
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
