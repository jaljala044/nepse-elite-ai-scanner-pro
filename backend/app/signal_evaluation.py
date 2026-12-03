"""B09: Signal evaluation and reporting infrastructure.

Actions: BUY, SELL/EXIT, HOLD, WAIT. Outcomes defined per action and
horizon. Incomplete follow-up is CENSORED — never a win or a loss.
Price touches are not verified executions: a stop/target counts only
if the bar actually traded through the level (low <= stop for longs).
Original signal timestamps, methodology version and evidence refs are
preserved on every record.
"""
from __future__ import annotations

from dataclasses import dataclass, field

ACTIONS = ("BUY", "SELL", "HOLD", "WAIT")


@dataclass
class Signal:
    symbol: str
    action: str
    signal_ts: str            # original timestamp, preserved verbatim
    methodology_version: str
    evidence_ref: str = ""
    entry_zone_low: float | None = None
    entry_zone_high: float | None = None
    stop_price: float | None = None
    target_price: float | None = None
    horizon: str = "SWING"

    def validate(self) -> list[str]:
        errs = []
        if self.action not in ACTIONS:
            errs.append(f"bad action {self.action!r}")
        if not self.signal_ts:
            errs.append("missing signal_ts")
        if not self.methodology_version:
            errs.append("missing methodology_version")
        return errs


@dataclass
class SignalOutcome:
    signal: Signal
    status: str = "UNRESOLVED"   # COMPLETED | CENSORED | UNRESOLVED
    entry_price: float | None = None
    exit_price: float | None = None
    exit_reason: str = ""         # TARGET | STOP | HORIZON_END | SIGNAL_EXIT | TIMEOUT
    entry_zone_hit: bool | None = None
    days_to_target: int | None = None
    days_to_stop: int | None = None
    was_early: bool | None = None
    was_late: bool | None = None
    false_breakout: bool | None = None
    missed_opportunity: bool | None = None
    invalidated: bool | None = None


def evaluate_buy(signal: Signal, bars: list[dict]) -> SignalOutcome:
    """Evaluate a BUY signal against subsequent bars (dicts with
    trade_date/open/high/low/close/volume). Execution assumed at next
    session open strictly after signal date — never same-bar."""
    out = SignalOutcome(signal=signal)
    sig_date = signal.signal_ts[:10]
    future = [b for b in bars
              if b["symbol"] == signal.symbol and b["trade_date"] > sig_date]
    future.sort(key=lambda b: b["trade_date"])
    if not future:
        out.status = "CENSORED"
        out.exit_reason = "NO_FOLLOWUP_DATA"
        return out

    entry_bar = future[0]
    entry = entry_bar["open"]
    out.entry_price = entry
    if (signal.entry_zone_low is not None and signal.entry_zone_high is not None):
        out.entry_zone_hit = signal.entry_zone_low <= entry <= signal.entry_zone_high

    # Case F: missing structural levels -> restricted, never invented.
    if signal.stop_price is None or signal.target_price is None:
        out.status = "UNRESOLVED"
        out.exit_reason = "MISSING_STRUCTURAL_LEVELS"
        out.exit_price = future[-1]["close"]
        return out
    stop, target = signal.stop_price, signal.target_price

    for i, b in enumerate(future):
        # stop/target verified only on traded-through levels
        if b["low"] <= stop:
            out.status, out.exit_price, out.exit_reason = "COMPLETED", stop, "STOP"
            out.days_to_stop = i + 1
            break
        if b["high"] >= target:
            out.status, out.exit_price, out.exit_reason = "COMPLETED", target, "TARGET"
            out.days_to_target = i + 1
            break
    else:
        out.status = "UNRESOLVED"
        out.exit_reason = "HORIZON_NOT_ELAPSED"
        out.exit_price = future[-1]["close"]  # mark, not a verified exit
    return out


def evaluate_exit_or_hold(signal: Signal, bars: list[dict]) -> SignalOutcome:
    """SELL/HOLD/WAIT: measure forward return over the horizon window;
    censored if the window has not fully elapsed."""
    out = SignalOutcome(signal=signal)
    sig_date = signal.signal_ts[:10]
    future = [b for b in bars
              if b["symbol"] == signal.symbol and b["trade_date"] > sig_date]
    future.sort(key=lambda b: b["trade_date"])
    if len(future) < 2:
        out.status = "CENSORED"
        out.exit_reason = "INSUFFICIENT_FOLLOWUP"
        return out
    out.entry_price = future[0]["open"]
    out.exit_price = future[-1]["close"]
    out.status = "COMPLETED" if len(future) >= 3 else "CENSORED"
    out.exit_reason = "HORIZON_WINDOW" if out.status == "COMPLETED" else "PARTIAL_WINDOW"
    return out


def evaluate_signal(signal: Signal, bars: list[dict]) -> SignalOutcome:
    errs = signal.validate()
    if errs:
        out = SignalOutcome(signal=signal)
        out.status = "CENSORED"
        out.exit_reason = "INVALID_SIGNAL:" + ";".join(errs)
        return out
    if signal.action == "BUY":
        return evaluate_buy(signal, bars)
    return evaluate_exit_or_hold(signal, bars)


def signal_report(signals: list[Signal], bars: list[dict]) -> dict:
    """Aggregate per action + horizon; censored never counted as win/loss."""
    outcomes = [evaluate_signal(s, bars) for s in signals]
    by_action: dict[str, dict] = {}
    for act in ACTIONS:
        subset = [o for o in outcomes if o.signal.action == act]
        comp = [o for o in subset if o.status == "COMPLETED"]
        by_action[act] = {
            "signals": len(subset),
            "completed": len(comp),
            "censored": sum(1 for o in subset if o.status == "CENSORED"),
            "unresolved": sum(1 for o in subset if o.status == "UNRESOLVED"),
            "target_hit_rate": _rate(comp, "TARGET"),
            "stop_hit_rate": _rate(comp, "STOP"),
            "entry_zone_accuracy": _zone_rate(comp),
        }
    return {
        "label": "signal_evaluation",
        "synthetic": True,
        "methodology_versions": sorted({s.methodology_version for s in signals}),
        "evidence_refs": sorted({s.evidence_ref for s in signals if s.evidence_ref}),
        "by_action": by_action,
        "outcomes": [
            {"symbol": o.signal.symbol, "action": o.signal.action,
             "signal_ts": o.signal.signal_ts, "status": o.status,
             "exit_reason": o.exit_reason, "entry_price": o.entry_price,
             "exit_price": o.exit_price, "entry_zone_hit": o.entry_zone_hit,
             "days_to_target": o.days_to_target,
             "days_to_stop": o.days_to_stop}
            for o in outcomes],
    }


def _rate(comp: list[SignalOutcome], reason: str) -> float | None:
    if not comp:
        return None
    return sum(1 for o in comp if o.exit_reason == reason) / len(comp)


def _zone_rate(comp: list[SignalOutcome]) -> float | None:
    hits = [o for o in comp if o.entry_zone_hit is not None]
    if not hits:
        return None
    return sum(1 for o in hits if o.entry_zone_hit) / len(hits)
