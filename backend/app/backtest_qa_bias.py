"""B06-B10: Backtesting QA — dataset bias & leakage audit.

Machine-readable audit of a bar dataset (or any OHLCV row iterable)
against the independent-test checklist: look-ahead bias, survivorship
bias, future corporate-action leakage, delisted/merged securities,
missing sessions, duplicates, stale prices, invalid OHLCV geometry,
suspended securities, unverified broker/sector info, quarantined
records, unrealistic execution assumptions, post-signal data
availability, and train/test window contamination.

All checks are deterministic and operate on plain mappings; synthetic
fixtures must set ``source="synthetic"``.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field

CHECKS = [
    "look_ahead_bias", "survivorship_bias", "corporate_action_leakage",
    "delisted_or_merged_securities", "missing_trading_sessions",
    "duplicate_observations", "stale_prices", "invalid_ohlcv_geometry",
    "suspended_securities", "unverified_broker_sector",
    "quarantined_records", "unrealistic_execution_assumptions",
    "data_availability_after_signal", "train_test_contamination",
]


@dataclass
class Bar:
    symbol: str
    trade_date: str
    open: float
    high: float
    low: float
    close: float
    volume: float
    session_state: str = "VERIFIED_OPEN"
    price_basis: str = "raw"
    quarantined: bool = False
    suspended: bool = False
    listed: bool = True  # False => delisted/merged symbol present
    delist_date: str | None = None  # first non-trading date after delist
    broker_verified: bool = True
    sector_verified: bool = True
    source: str = "synthetic"
    corporate_action_after: str | None = None  # first ex-date > trade_date leaks

    def valid_geometry(self) -> bool:
        vals = (self.open, self.high, self.low, self.close)
        return (
            all(v > 0 for v in vals)
            and self.low <= min(self.open, self.close)
            and max(self.open, self.close) <= self.high
            and self.volume >= 0
        )


@dataclass
class AuditReport:
    dataset_label: str
    rows: int
    checks: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {"dataset_label": self.dataset_label, "rows": self.rows,
                "checks": self.checks,
                "all_pass": all(c.get("status") == "PASS" for c in self.checks.values())}

    def to_json(self) -> str:
        import json
        return json.dumps(self.to_dict(), indent=2, sort_keys=True)


def _result(status: str, **kw) -> dict:
    return {"status": status, **kw}


def audit_bars(bars: list[Bar], *, label: str = "dataset",
               calendar_dates: set[str] | None = None,
               signals: list[dict] | None = None,
               train_window: tuple[str, str] | None = None,
               test_window: tuple[str, str] | None = None,
               execution_assumption: str = "next_open") -> AuditReport:
    """Run all B06-B10 dataset checks. ``signals`` entries:
    {symbol, signal_date, earliest_usable_date} for availability checks."""
    rep = AuditReport(label, len(bars))
    c = rep.checks

    # duplicates
    keys = Counter((b.symbol, b.trade_date, b.price_basis) for b in bars)
    dups = {f"{s}|{d}|{p}": n for (s, d, p), n in keys.items() if n > 1}
    c["duplicate_observations"] = _result(
        "FAIL" if dups else "PASS", duplicates=len(dups),
        sample=sorted(dups)[:10])

    # invalid geometry
    bad = [(b.symbol, b.trade_date) for b in bars if not b.valid_geometry()]
    c["invalid_ohlcv_geometry"] = _result(
        "FAIL" if bad else "PASS", invalid=len(bad), sample=bad[:10])

    # quarantined rows present in an evaluation input
    q = [(b.symbol, b.trade_date) for b in bars if b.quarantined]
    c["quarantined_records"] = _result(
        "FAIL" if q else "PASS", quarantined_rows=len(q), sample=q[:10])

    # stale prices: volume==0 with unchanged close vs previous bar
    by_sym = defaultdict(list)
    for b in bars:
        by_sym[b.symbol].append(b)
    stale = []
    for s, rows in by_sym.items():
        rows.sort(key=lambda b: b.trade_date)
        for prev, cur in zip(rows, rows[1:]):
            if (cur.volume == 0 and prev.close == cur.close
                    and cur.trade_date != prev.trade_date):
                stale.append((s, cur.trade_date))
    c["stale_prices"] = _result(
        "WARN" if stale else "PASS", stale=len(stale), sample=stale[:10])

    # missing sessions: bars exist only on verified-open dates
    if calendar_dates is not None:
        bar_dates = {b.trade_date for b in bars}
        missing = sorted(calendar_dates - bar_dates)
        # Only flag if the symbol universe should cover them; report count.
        c["missing_trading_sessions"] = _result(
            "WARN" if missing else "PASS",
            calendar_dates_without_bars=len(missing), sample=missing[:10])
    else:
        c["missing_trading_sessions"] = _result("SKIP", reason="no calendar supplied")

    # session-state leakage: bars on non-open sessions
    nonopen = [(b.symbol, b.trade_date, b.session_state)
               for b in bars if b.session_state != "VERIFIED_OPEN"]
    c["look_ahead_bias"] = _result(
        "FAIL" if nonopen else "PASS",
        bars_on_non_open_sessions=len(nonopen), sample=nonopen[:10],
        note="bars dated on VERIFIED_CLOSED/holiday sessions leak future info")

    # delisted/merged: presence in a historical window is CORRECT
    # (case A — a security delisted later must remain eligible for its
    # verified period). Fail only if bars exist AFTER the delist date
    # (look-ahead into a non-existent listing period).
    post_delist = [(b.symbol, b.trade_date)
                   for b in bars
                   if not b.listed and b.delist_date
                   and b.trade_date > b.delist_date]
    c["survivorship_bias"] = _result(
        "FAIL" if post_delist else "PASS",
        post_delist_rows=len(post_delist), sample=post_delist[:10],
        note="delisted names retained for verified period; bars after "
             "delist date are leakage")
    c["delisted_or_merged_securities"] = _result(
        "PASS" if not post_delist else "FAIL",
        symbols=sorted({b.symbol for b in bars if not b.listed})[:10],
        note="delisted/merged symbols present in historical window")

    # corporate-action leakage: bar dated on/after a known future CA
    leak = [(b.symbol, b.trade_date, b.corporate_action_after)
            for b in bars
            if b.corporate_action_after and b.trade_date >= b.corporate_action_after]
    c["corporate_action_leakage"] = _result(
        "FAIL" if leak else "PASS", leaked_rows=len(leak), sample=leak[:10],
        note="raw bars must not be compared across unadjusted CA boundaries")

    # suspended securities
    susp = [(b.symbol, b.trade_date) for b in bars if b.suspended]
    c["suspended_securities"] = _result(
        "WARN" if susp else "PASS", suspended_rows=len(susp), sample=susp[:10])

    # unverified broker/sector
    unv = [(b.symbol, b.trade_date)
           for b in bars if not (b.broker_verified and b.sector_verified)]
    c["unverified_broker_sector"] = _result(
        "WARN" if unv else "PASS", unverified_rows=len(unv), sample=unv[:10])

    # unrealistic execution: same-bar open+close fill at signal price
    c["unrealistic_execution_assumptions"] = _result(
        "PASS" if execution_assumption in
        {"next_open", "next_close", "vwap_next_session", "limit_order"}
        else "FAIL",
        assumption=execution_assumption,
        note="same-bar signal-price fills are rejected")

    # post-signal data availability
    if signals:
        bad_avail = []
        for s in signals:
            sd = s["signal_date"]
            usable = s.get("earliest_usable_date", sd)
            if usable <= sd:
                bad_avail.append((s["symbol"], sd, usable))
        c["data_availability_after_signal"] = _result(
            "FAIL" if bad_avail else "PASS",
            violations=len(bad_avail), sample=bad_avail[:10],
            note="execution data must exist strictly after signal date")
    else:
        c["data_availability_after_signal"] = _result("SKIP", reason="no signals")

    # train/test contamination
    if train_window and test_window:
        t0, t1 = train_window
        e0, e1 = test_window
        overlap = not (t1 < e0 or e1 < t0)
        c["train_test_contamination"] = _result(
            "FAIL" if overlap else "PASS",
            train=train_window, test=test_window,
            note="windows must be disjoint; purge gap belongs to B01-B05")
    else:
        c["train_test_contamination"] = _result("SKIP", reason="windows not supplied")

    return rep
