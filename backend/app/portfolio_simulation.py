"""B08: Portfolio-level simulation with risk limits.

Covers: capital allocation, position sizing, concurrent positions,
sector/security concentration, available cash, settlement
restrictions, exposure limits, liquidity constraints, mark-to-market
equity, portfolio drawdown, consecutive losses, capital exhaustion,
risk-limit violations, and reserved capital for unresolved positions
(which can never silently release).
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Position:
    symbol: str
    sector: str
    shares: float
    entry_price: float
    entry_date: str
    status: str = "OPEN"          # OPEN | CLOSED | UNRESOLVED
    reserved_cash: float = 0.0    # cash locked for unresolved positions
    last_price: float = 0.0

    @property
    def market_value(self) -> float:
        px = self.last_price or self.entry_price
        return self.shares * px


@dataclass
class PortfolioConfig:
    initial_cash: float = 1_000_000.0
    max_position_pct: float = 0.10       # per-security concentration
    max_sector_pct: float = 0.30         # sector concentration
    max_gross_exposure_pct: float = 0.90
    max_concurrent_positions: int = 10
    settlement_lag_days: int = 2         # T+2: proceeds unavailable until settled
    min_avg_daily_value: float = 0.0     # liquidity floor (currency/day)
    max_drawdown_pct: float = 0.20       # kill-switch threshold
    max_consecutive_losses: int = 5


@dataclass
class PortfolioSim:
    config: PortfolioConfig
    cash: float
    positions: dict[str, Position] = field(default_factory=dict)
    equity_curve: list[float] = field(default_factory=list)
    violations: list[dict] = field(default_factory=list)
    settled_proceeds: list[tuple[str, float]] = field(default_factory=list)
    _pending_settlement: list[tuple[str, float, int]] = field(default_factory=list)
    consecutive_losses: int = 0
    peak_equity: float = 0.0

    def __post_init__(self):
        self.cash = self.config.initial_cash
        self.peak_equity = self.cash

    # ---- internal -----------------------------------------------------
    def _equity(self) -> float:
        # cash + OPEN market value + UNRESOLVED reserved market value
        # + pending settlement proceeds. CLOSED positions contribute
        # nothing (their proceeds are already in pending_settlement).
        mv = sum(p.market_value for p in self.positions.values()
                 if p.status in ("OPEN", "UNRESOLVED"))
        pending = sum(v for _, v, _ in self._pending_settlement)
        return self.cash + mv + pending

    def _available_cash(self) -> float:
        # cash + settled proceeds only; unsettled excluded (T+2)
        return self.cash + sum(v for _, v, _ in self._pending_settlement if False)

    def _check_limits(self) -> None:
        eq = self._equity()
        cfg = self.config
        open_pos = [p for p in self.positions.values() if p.status == "OPEN"]
        if len(open_pos) > cfg.max_concurrent_positions:
            self.violations.append({"type": "MAX_CONCURRENT_POSITIONS",
                                    "count": len(open_pos)})
        gross = sum(p.market_value for p in open_pos)
        if eq and gross / eq > cfg.max_gross_exposure_pct:
            self.violations.append({"type": "MAX_GROSS_EXPOSURE",
                                    "pct": gross / eq})
        sec: dict[str, float] = {}
        for p in open_pos:
            sec[p.sector] = sec.get(p.sector, 0.0) + p.market_value
            if eq and p.market_value / eq > cfg.max_position_pct:
                self.violations.append({"type": "MAX_POSITION_PCT",
                                        "symbol": p.symbol,
                                        "pct": p.market_value / eq})
        for s, v in sec.items():
            if eq and v / eq > cfg.max_sector_pct:
                self.violations.append({"type": "MAX_SECTOR_PCT",
                                        "sector": s, "pct": v / eq})
        dd = (self.peak_equity - eq) / self.peak_equity if self.peak_equity else 0
        if dd > cfg.max_drawdown_pct:
            self.violations.append({"type": "MAX_DRAWDOWN", "pct": dd})
        if self.consecutive_losses >= cfg.max_consecutive_losses:
            self.violations.append({"type": "MAX_CONSECUTIVE_LOSSES",
                                    "count": self.consecutive_losses})

    def _settle(self) -> None:
        """Age pending settlements; release proceeds after lag."""
        still = []
        for sym, amt, age in self._pending_settlement:
            if age + 1 >= self.config.settlement_lag_days:
                self.cash += amt
                self.settled_proceeds.append((sym, amt))
            else:
                still.append((sym, amt, age + 1))
        self._pending_settlement = still

    # ---- public API ----------------------------------------------------
    def _projected_limits_ok(self, symbol: str, sector: str,
                             cost: float) -> list[str]:
        """Pre-trade risk check — rejects BEFORE execution (case D).
        Returns list of blocking violation types."""
        cfg = self.config
        eq = self._equity() or cfg.initial_cash
        blocks = []
        open_pos = [p for p in self.positions.values() if p.status == "OPEN"]
        if len(open_pos) >= cfg.max_concurrent_positions:
            blocks.append("MAX_CONCURRENT_POSITIONS")
        # security concentration: existing + new vs equity
        existing = sum(p.market_value for p in open_pos
                       if p.symbol == symbol)
        if (existing + cost) / eq > cfg.max_position_pct:
            blocks.append("MAX_POSITION_PCT")
        # sector concentration
        sec_mv = sum(p.market_value for p in open_pos if p.sector == sector)
        if (sec_mv + cost) / eq > cfg.max_sector_pct:
            blocks.append("MAX_SECTOR_PCT")
        # gross exposure
        gross = sum(p.market_value for p in open_pos) + cost
        if gross / eq > cfg.max_gross_exposure_pct:
            blocks.append("MAX_GROSS_EXPOSURE")
        return blocks

    def open_position(self, symbol: str, sector: str, shares: float,
                      price: float, date: str,
                      avg_daily_value: float | None = None) -> bool:
        cost = shares * price
        if cost > self.cash:
            self.violations.append({"type": "INSUFFICIENT_CASH",
                                    "symbol": symbol, "cost": cost})
            return False
        if (avg_daily_value is not None
                and self.config.min_avg_daily_value
                and avg_daily_value < self.config.min_avg_daily_value):
            self.violations.append({"type": "LIQUIDITY_LIMIT",
                                    "symbol": symbol})
            return False
        if symbol in self.positions and self.positions[symbol].status == "OPEN":
            self.violations.append({"type": "DUPLICATE_POSITION",
                                    "symbol": symbol})
            return False
        # pre-trade risk enforcement: reject before execution
        blocks = self._projected_limits_ok(symbol, sector, cost)
        if blocks:
            for b in blocks:
                self.violations.append({"type": b + "_REJECTED",
                                        "symbol": symbol, "pre_trade": True})
            return False
        self.cash -= cost
        self.positions[symbol] = Position(symbol, sector, shares, price,
                                          date, last_price=price)
        self._check_limits()
        return True

    def mark_to_market(self, prices: dict[str, float]) -> None:
        for sym, p in self.positions.items():
            if p.status == "OPEN" and sym in prices:
                p.last_price = prices[sym]
        self.equity_curve.append(self._equity())
        self.peak_equity = max(self.peak_equity, self._equity())
        self._check_limits()

    def close_position(self, symbol: str, exit_price: float,
                       date: str) -> float | None:
        p = self.positions.get(symbol)
        if not p or p.status != "OPEN":
            return None
        proceeds = p.shares * exit_price
        pnl = proceeds - p.shares * p.entry_price
        p.status = "CLOSED"
        # T+2 settlement: proceeds locked, not in cash yet
        self._pending_settlement.append((symbol, proceeds, 0))
        if pnl < 0:
            self.consecutive_losses += 1
        else:
            self.consecutive_losses = 0
        return pnl

    def mark_unresolved(self, symbol: str) -> None:
        """Position cannot be valued/closed: reserved capital stays locked."""
        p = self.positions.get(symbol)
        if p and p.status == "OPEN":
            p.status = "UNRESOLVED"
            p.reserved_cash = p.market_value

    def release_unresolved(self, symbol: str, exit_price: float) -> float | None:
        p = self.positions.get(symbol)
        if not p or p.status != "UNRESOLVED":
            return None
        proceeds = p.shares * exit_price
        pnl = proceeds - p.shares * p.entry_price
        p.status = "CLOSED"
        self._pending_settlement.append((symbol, proceeds, 0))
        if pnl < 0:
            self.consecutive_losses += 1
        else:
            self.consecutive_losses = 0
        return pnl

    def step_day(self) -> None:
        self._settle()
        self._check_limits()

    @property
    def reserved_capital(self) -> float:
        return sum(p.reserved_cash for p in self.positions.values()
                   if p.status == "UNRESOLVED")

    @property
    def portfolio_drawdown(self) -> float:
        eq = self._equity()
        return (self.peak_equity - eq) / self.peak_equity if self.peak_equity else 0.0

    def report(self) -> dict:
        return {
            "cash": self.cash,
            "equity": self._equity(),
            "reserved_capital_unresolved": self.reserved_capital,
            "pending_settlement": sum(v for _, v, _ in self._pending_settlement),
            "open_positions": sum(1 for p in self.positions.values()
                                  if p.status == "OPEN"),
            "unresolved_positions": sum(1 for p in self.positions.values()
                                        if p.status == "UNRESOLVED"),
            "portfolio_drawdown": self.portfolio_drawdown,
            "consecutive_losses": self.consecutive_losses,
            "violations": self.violations,
            "equity_curve": self.equity_curve,
        }
