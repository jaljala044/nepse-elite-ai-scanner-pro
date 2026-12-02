"""Deterministic synthetic fixtures for backtesting QA (B06-B10).

All fixtures are explicitly synthetic: generated from a seeded RNG with
no relation to real NEPSE market data. Every record carries
``source="synthetic"`` so reports can never be mistaken for historical
results.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta

SYNTHETIC_TAG = "synthetic"


@dataclass
class SyntheticBar:
    symbol: str
    trade_date: str  # ISO date
    open: float
    high: float
    low: float
    close: float
    volume: float
    source: str = SYNTHETIC_TAG

    def valid_geometry(self) -> bool:
        return (
            self.low <= min(self.open, self.close) <= max(self.open, self.close) <= self.high
            and min(self.open, self.high, self.low, self.close) > 0
            and self.volume >= 0
        )


def trading_days(start: str, n: int, skip: set[str] | None = None) -> list[str]:
    """Deterministic weekday calendar; ``skip`` simulates missing sessions."""
    skip = skip or set()
    out, d = [], date.fromisoformat(start)
    while len(out) < n:
        if d.weekday() < 5 and d.isoformat() not now in skip:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def make_bars(
    symbols: list[str],
    days: list[str],
    *,
    seed: int = 42,
    drift: float = 0.0,
    bad_geometry: dict[tuple[str, str], str] | None = None,
    stale_after: str | None = None,
    stale_symbol: str | None = None,
) -> list[SyntheticBar]:
    """Generate OHLCV bars. ``bad_geometry`` maps (symbol,date)->kind
    ('open_gt_high','negative_volume','zero_prices')."""
    bad_geometry = bad_geometry or {}
    rng = random.Random(seed)
    bars = []
    price = {s: 100.0 + rng.random() * 50 for s in symbols}
    for d in days:
        for s in symbols:
            if stale_symbol == s and stale_after and d > stale_after:
                # stale: repeat last close, zero volume
                bars.append(SyntheticBar(s, d, price[s], price[s], price[s],
                                         price[s], 0.0))
                continue
            change = rng.gauss(drift, 0.02)
            o = price[s] * (1 + rng.gauss(0, 0.005))
            c = o * (1 + change)
            h = max(o, c) * (1 + abs(rng.gauss(0, 0.004)))
            l = min(o, c) * (1 - abs(rng.gauss(0, 0.004)))
            v = rng.uniform(1000, 50000)
            kind = bad_geometry.get((s, d))
            if kind == "open_gt_high":
                o = h * 1.05
            elif kind == "negative_volume":
                v = -1.0
            elif kind == "zero_prices":
                o = h = l = c = 0.0
            price[s] = c
            bars.append(SyntheticBar(s, d, round(o, 2), round(h, 2),
                                     round(l, 2), round(c, 2), round(v, 0)))
    return bars


def make_calendar(start: str, n_days: int, verified_open: set[str] | None = None,
                  verified_closed: set[str] | None = None) -> list[dict]:
    days = trading_days(start, n_days)
    return [
        {"trade_date": d,
         "session_state": ("VERIFIED_OPEN" if (verified_open is None or d in verified_open)
                           else "VERIFIED_CLOSED")}
        for d in days
    ]
