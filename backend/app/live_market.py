"""Provisional live-market layer — research-only, uncertified.

Consumes the public yonepse mirror of NEPSE data (GitHub raw, no
credentials, $0):

- ``data/market/*.json`` — intraday status, summary, indices, sector
  indices, top stocks, per-symbol quotes, supply/demand aggregates.
- ``data/floor_sheet/daily/<date>.json`` — full transaction floorsheet
  (contractId, stockId, buyer, seller, qty, rate, amount, time).
- ``data/floor_sheet/lookups/{stocks,brokers}.json`` — id maps.

Everything served here is ``data_class=live_provisional``: it is NOT
certified, NOT admitted, and NEVER feeds certified-history backtests,
certification ledgers, or production recommendations. Certified data
continues to come from the verified generation store only.
"""
from __future__ import annotations

import json
import subprocess
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = "https://raw.githubusercontent.com/Shubhamnpk/yonepse/main/data"
NPT = timezone(timedelta(hours=5, minutes=45))
MARKET_FILES = [
    "market/status.json", "market/summary.json", "market/indices.json",
    "market/sector_indices.json", "market/top_stocks.json",
    "market/live.json", "market/supply_demand.json", "market/history.json",
]
LOOKUP_FILES = ["floor_sheet/lookups/stocks.json",
                "floor_sheet/lookups/brokers.json"]

# NEPSE continuous trading: Sun–Thu 10:15–15:15 NPT.
_OPEN_DAYS = {6, 0, 1, 2, 3}  # Python weekday: Sun=6, Mon=0..Thu=3
_OPEN_MIN, _CLOSE_MIN = 10 * 60 + 15, 15 * 60 + 15

MARKET_TTL = 45.0        # seconds between upstream refetches (rate-limit safe)
FLOOR_TTL = 60.0         # today's floorsheet may still be updating
LOOKUP_TTL = 3600.0
MIN_REFRESH_INTERVAL = 30.0

_cache: dict[str, tuple[float, object]] = {}
_errors: dict[str, str] = {}
_last_refresh_attempt = 0.0
_disk_dir = Path(__file__).resolve().parents[1] / "data" / "live"


def _get(path: str, ttl: float) -> tuple[object | None, str | None, float]:
    """Fetch with in-memory TTL cache. Returns (payload, error, age_s)."""
    now = time.monotonic()
    hit = _cache.get(path)
    if hit and now - hit[0] < ttl:
        return hit[1], _errors.get(path), now - hit[0]
    try:
        # curl matches repo convention: system certs work where urllib's
        # certifi chain fails on some hosts (see tools/daily_collection.py).
        proc = subprocess.run(
            ["curl", "-gsS", "--max-time", "25",
             "-H", "User-Agent: nepse-terminal-live/1.0",
             "-H", "Accept: application/json",
             f"{BASE}/{path}"],
            capture_output=True, timeout=35)
        if proc.returncode != 0:
            raise RuntimeError(
                (proc.stderr or b"").decode()[:160] or f"curl rc={proc.returncode}")
        payload = json.loads(proc.stdout.decode("utf-8"))
        _cache[path] = (now, payload)
        _errors.pop(path, None)
        return payload, None, 0.0
    except Exception as exc:  # noqa: BLE001 - report, keep serving cache
        _errors[path] = f"{type(exc).__name__}: {exc}"[:200]
        if hit:
            return hit[1], _errors[path], now - hit[0]
        return None, _errors[path], -1.0


def _payload(name: str) -> dict:
    """Return a market file payload or an honest unavailable marker."""
    data, err, _ = _get(f"market/{name}", MARKET_TTL)
    if data is None:
        return {"status": "unavailable", "reason": err or "fetch_failed"}
    return {"status": "ok", "data": data, "source": f"{BASE}/market/{name}"}


def refresh(force: bool = False) -> dict:
    """Rate-limited refresh of market files. Safe to call often."""
    global _last_refresh_attempt
    now = time.monotonic()
    if not force and now - _last_refresh_attempt < MIN_REFRESH_INTERVAL:
        return {"refreshed": False, "retry_after_s": round(
            MIN_REFRESH_INTERVAL - (now - _last_refresh_attempt), 1)}
    _last_refresh_attempt = now
    results = {}
    for rel in MARKET_FILES + LOOKUP_FILES:
        _get(rel, 0.0 if force else MARKET_TTL)
        results[rel] = "ok" if _errors.get(rel) is None else _errors[rel]
    return {"refreshed": True, "results": results}


def _npt_now() -> datetime:
    return datetime.now(NPT)


def market_schedule() -> dict:
    """Computed NEPSE session state from the NPT clock (Sun–Thu)."""
    now = _npt_now()
    mins = now.hour * 60 + now.minute
    weekday = now.weekday()  # Mon=0..Sun=6; Sun=6 is a trading day
    is_trading_day = weekday in _OPEN_DAYS
    scheduled_open = is_trading_day and _OPEN_MIN <= mins < _CLOSE_MIN
    return {
        "npt_datetime": now.isoformat(timespec="seconds"),
        "npt_date": now.date().isoformat(),
        "weekday": now.strftime("%A"),
        "trading_day": is_trading_day,
        "scheduled_session": "OPEN" if scheduled_open else "CLOSED",
        "session_hours_npt": "10:15–15:15 Sun–Thu",
    }


def _latest_quote_ts(live_rows: list) -> str | None:
    stamps = [r.get("last_updated") for r in live_rows
              if isinstance(r, dict) and r.get("last_updated")]
    return max(stamps) if stamps else None


def live_status() -> dict:
    """Freshness + market state. Never fabricates a session."""
    status = _payload("status.json")
    live = _payload("live.json")
    sched = market_schedule()
    source_open = None
    if status.get("status") == "ok":
        d = status["data"]
        source_open = d.get("is_open") if isinstance(d, dict) else None
    rows = live.get("data") if live.get("status") == "ok" else None
    rows = rows if isinstance(rows, list) else []
    latest_ts = _latest_quote_ts(rows)
    delay_s = None
    if latest_ts:
        try:
            ts = datetime.fromisoformat(latest_ts)
            if ts.tzinfo is None:
                ts = ts.replace(tzinfo=NPT)
            delay_s = max(0, int((_npt_now() - ts.astimezone(NPT)).total_seconds()))
        except ValueError:
            delay_s = None
    errors = {k: v for k, v in _errors.items() if v}
    # Post-close quotes legitimately stop updating; staleness only applies
    # while a session is scheduled open, on fetch errors, or empty feeds.
    market_open = sched["scheduled_session"] == "OPEN"
    stale = bool(errors) or not rows or (market_open and delay_s is not None
                                         and delay_s > 900)
    return {
        "schema": "nepse-live-status/1",
        "data_class": "live_provisional",
        "certified": False,
        "research_only": True,
        "production_recommendations_enabled": False,
        "market": sched,
        "source_market_status": status,
        "source_is_open": source_open,
        "computed_session": sched["scheduled_session"],
        "latest_quote_timestamp": latest_ts,
        "data_delay_seconds": delay_s,
        "symbols_quoting": len(rows),
        "stale": stale,
        "stale_reason": ("upstream fetch errors: " + ", ".join(errors)
                         if errors else
                         "no live quotes returned" if not rows else
                         f"latest quote {delay_s}s old during open session"
                         if stale and delay_s else None),
        "upstream": BASE,
        "generated_at_npt": _npt_now().isoformat(timespec="seconds"),
    }


def live_market() -> dict:
    """Dashboard payload: summary, indices, sectors, breadth, top lists."""
    summary = _payload("summary.json")
    indices = _payload("indices.json")
    sectors = _payload("sector_indices.json")
    tops = _payload("top_stocks.json")
    live = _payload("live.json")
    supply = _payload("supply_demand.json")

    breadth = {"advancing": None, "declining": None, "unchanged": None,
               "status": "unavailable"}
    rows = live.get("data") if live.get("status") == "ok" else None
    if isinstance(rows, list) and rows:
        adv = dec = unc = 0
        for r in rows:
            ch = r.get("change")
            if not isinstance(ch, (int, float)):
                continue
            if ch > 0:
                adv += 1
            elif ch < 0:
                dec += 1
            else:
                unc += 1
        breadth = {"advancing": adv, "declining": dec, "unchanged": unc,
                   "status": "computed_from_live_quotes"}

    def trim(payload, limit=None):
        if payload.get("status") != "ok":
            return payload
        data = payload["data"]
        if limit and isinstance(data, list):
            payload = {**payload, "data": data[:limit]}
        return payload

    return {
        "schema": "nepse-live-market/1",
        "data_class": "live_provisional",
        "certified": False,
        "research_only": True,
        "production_recommendations_enabled": False,
        "breadth": breadth,
        "summary": trim(summary),
        "indices": trim(indices),
        "sector_indices": trim(sectors),
        "top_stocks": trim(tops),
        "supply_demand": trim(supply),
        "generated_at_npt": _npt_now().isoformat(timespec="seconds"),
    }


def _lookups() -> tuple[dict, dict]:
    stocks = _get("floor_sheet/lookups/stocks.json", LOOKUP_TTL)[0]
    brokers = _get("floor_sheet/lookups/brokers.json", LOOKUP_TTL)[0]
    return (stocks if isinstance(stocks, dict) else {},
            brokers if isinstance(brokers, dict) else {})


def _symbol_maps() -> tuple[dict, dict]:
    """symbol->stockId and stockId->symbol/name, brokerId->name."""
    stocks, brokers = _lookups()
    sym2id, id2sym = {}, {}
    for sid, rec in stocks.items():
        if isinstance(rec, dict) and rec.get("symbol"):
            sym = str(rec["symbol"]).upper()
            sym2id.setdefault(sym, int(sid))
            id2sym[int(sid)] = {"symbol": sym, "name": rec.get("name")}
    return sym2id, id2sym


def _broker_names() -> dict:
    _, brokers = _lookups()
    return {int(k): v for k, v in brokers.items() if str(k).isdigit()}


def floorsheet_dates() -> list[str]:
    """Session dates with a published daily floorsheet (cached + probe)."""
    dates = set()
    if _disk_dir.exists():
        dates.update(p.stem[len("floor_"):] for p in _disk_dir.glob("floor_*.json"))
    # probe recent window: yesterday..+2 days around NPT today
    today = _npt_now().date()
    for delta in range(-7, 3):
        d = (today + timedelta(days=delta)).isoformat()
        payload, err, _ = _get(f"floor_sheet/daily/{d}.json",
                               FLOOR_TTL if d >= today.isoformat() else 86400.0)
        if payload is not None and isinstance(payload, dict) \
                and payload.get("transactions"):
            dates.add(d)
    return sorted(dates)


def _floor_payload(date_str: str):
    return _get(f"floor_sheet/daily/{date_str}.json",
                FLOOR_TTL if date_str >= _npt_now().date().isoformat()
                else 86400.0)


def _disk_floor_path(date_str: str) -> Path:
    return _disk_dir / f"floor_{date_str}.json"


def ensure_floorsheet(date_str: str) -> dict | None:
    """Fetch + persist a daily floorsheet for durable local reuse."""
    payload, err, _ = _floor_payload(date_str)
    if payload is None:
        return None
    try:
        _disk_dir.mkdir(parents=True, exist_ok=True)
        path = _disk_floor_path(date_str)
        if not path.exists():
            path.write_text(json.dumps(payload))
    except OSError:
        pass
    return payload


def _floor_for_date(date_str: str):
    """Prefer disk copy, else fetch."""
    path = _disk_floor_path(date_str)
    if path.exists():
        try:
            return json.loads(path.read_text()), None
        except (OSError, ValueError):
            pass
    payload, err, _ = _floor_payload(date_str)
    return payload, err


def session_bars(date_str: str) -> dict[str, dict]:
    """Derive provisional OHLCV bars per symbol from a floorsheet date."""
    payload, err = _floor_for_date(date_str)
    if not isinstance(payload, dict) or not payload.get("transactions"):
        return {}
    _, id2sym = _symbol_maps()
    bars: dict[str, dict] = {}
    # contractId embeds sequence; sort by time then contractId for OHLC.
    txs = sorted(payload["transactions"],
                 key=lambda t: (str(t[7]), int(t[0])))
    for t in txs:
        try:
            _cid, stock_id, _buyer, _seller, qty, rate, amount, _tm = t
            info = id2sym.get(int(stock_id))
            if not info:
                continue
            sym = info["symbol"]
            rate = float(rate)
            b = bars.setdefault(sym, {
                "symbol": sym, "name": info.get("name"),
                "open": rate, "high": rate, "low": rate, "close": rate,
                "volume": 0, "amount": 0.0, "trades": 0})
            b["high"] = max(b["high"], rate)
            b["low"] = min(b["low"], rate)
            b["close"] = rate
            b["volume"] += int(qty)
            b["amount"] += float(amount or 0)
            b["trades"] += 1
        except (TypeError, ValueError, IndexError):
            continue
    return bars


def live_quote(symbol: str) -> dict:
    """Intraday quote + latest-session floorsheet aggregates for a symbol."""
    symbol = symbol.upper()
    sym2id, id2sym = _symbol_maps()
    stock_id = sym2id.get(symbol)
    live = _payload("live.json")
    quote = None
    if live.get("status") == "ok" and isinstance(live["data"], list):
        for r in live["data"]:
            if isinstance(r, dict) and str(r.get("symbol", "")).upper() == symbol:
                quote = r
                break
    dates = floorsheet_dates()
    latest_date = dates[-1] if dates else None
    fs_agg = None
    if latest_date:
        bars = session_bars(latest_date)
        b = bars.get(symbol)
        if b:
            fs_agg = {"session": latest_date,
                      "data_class": "live_provisional",
                      **{k: b[k] for k in
                         ("open", "high", "low", "close", "volume",
                          "amount", "trades", "name")}}
    return {
        "schema": "nepse-live-quote/1",
        "symbol": symbol,
        "stock_id": stock_id,
        "intraday": quote if quote is not None else {
            "status": "unavailable",
            "reason": "symbol_not_in_live_feed" if live.get("status") == "ok"
                      else (live.get("reason") or "live_feed_unavailable")},
        "floorsheet_session": fs_agg,
        "latest_floorsheet_date": latest_date,
        "data_class": "live_provisional",
        "certified": False,
        "research_only": True,
        "production_recommendations_enabled": False,
        "generated_at_npt": _npt_now().isoformat(timespec="seconds"),
    }


def live_floorsheet(symbol: str, date_str: str | None = None) -> dict:
    """Transaction-level floorsheet rows for one symbol/session."""
    symbol = symbol.upper()
    sym2id, id2sym = _symbol_maps()
    stock_id = sym2id.get(symbol)
    if stock_id is None:
        return {"schema": "nepse-live-floorsheet/1", "symbol": symbol,
                "status": "unavailable", "reason": "symbol_not_in_lookup",
                "data_class": "live_provisional", "certified": False,
                "research_only": True,
                "production_recommendations_enabled": False}
    dates = floorsheet_dates()
    if not dates:
        return {"schema": "nepse-live-floorsheet/1", "symbol": symbol,
                "status": "unavailable", "reason": "no_floorsheet_sessions",
                "available_sessions": [],
                "data_class": "live_provisional", "certified": False,
                "research_only": True,
                "production_recommendations_enabled": False}
    if date_str is None:
        date_str = dates[-1]
    if date_str not in dates:
        return {"schema": "nepse-live-floorsheet/1", "symbol": symbol,
                "status": "unavailable", "reason": "session_not_available",
                "available_sessions": dates,
                "data_class": "live_provisional", "certified": False,
                "research_only": True,
                "production_recommendations_enabled": False}
    payload, err = _floor_for_date(date_str)
    if not isinstance(payload, dict) or not payload.get("transactions"):
        return {"schema": "nepse-live-floorsheet/1", "symbol": symbol,
                "status": "unavailable", "reason": err or "empty_floorsheet",
                "session": date_str,
                "data_class": "live_provisional", "certified": False,
                "research_only": True,
                "production_recommendations_enabled": False}
    brokers = _broker_names()
    rows = []
    totals = {"qty": 0, "amount": 0.0}
    buyer_qty: dict[int, int] = {}
    seller_qty: dict[int, int] = {}
    for t in payload["transactions"]:
        try:
            cid, sid, buyer, seller, qty, rate, amount, tm = t
            if int(sid) != int(stock_id):
                continue
            qty_i = int(qty)
            rows.append({
                "contract_id": cid, "time": tm, "qty": qty_i,
                "rate": float(rate), "amount": float(amount or 0),
                "buyer": {"id": int(buyer),
                          "name": brokers.get(int(buyer), f"broker_{buyer}")},
                "seller": {"id": int(seller),
                           "name": brokers.get(int(seller), f"broker_{seller}")},
            })
            totals["qty"] += qty_i
            totals["amount"] += float(amount or 0)
            buyer_qty[int(buyer)] = buyer_qty.get(int(buyer), 0) + qty_i
            seller_qty[int(seller)] = seller_qty.get(int(seller), 0) + qty_i
        except (TypeError, ValueError, IndexError):
            continue
    rows.sort(key=lambda r: (r["time"], r["contract_id"]), reverse=True)
    return {
        "schema": "nepse-live-floorsheet/1",
        "symbol": symbol,
        "session": date_str,
        "status": "ok" if rows else "no_contracts",
        "session_totals": payload.get("date") and {
            "market_amount": payload.get("totalAmount"),
            "market_qty": payload.get("totalQty"),
            "market_trades": payload.get("totalTrades")},
        "symbol_totals": {"qty": totals["qty"], "amount": round(totals["amount"], 2),
                          "trades": len(rows)},
        "top_buyers": sorted(
            ({"broker_id": b, "name": brokers.get(b, f"broker_{b}"), "qty": q}
             for b, q in buyer_qty.items()),
            key=lambda x: -x["qty"])[:10],
        "top_sellers": sorted(
            ({"broker_id": b, "name": brokers.get(b, f"broker_{b}"), "qty": q}
             for b, q in seller_qty.items()),
            key=lambda x: -x["qty"])[:10],
        "note": "Broker ids identify execution channels from the floorsheet; "
                "net broker flow is not verified ownership.",
        "transactions": rows[:2000],
        "transactions_truncated": len(rows) > 2000,
        "data_class": "live_provisional",
        "certified": False,
        "research_only": True,
        "production_recommendations_enabled": False,
        "generated_at_npt": _npt_now().isoformat(timespec="seconds"),
    }


def live_history(symbol: str, certified_rows: list[dict]) -> dict:
    """Certified bars + provisional daily bars, kept strictly separate."""
    symbol = symbol.upper()
    dates = floorsheet_dates()
    certified_dates = {r["date"] for r in certified_rows}
    prov = []
    for d in dates:
        if d in certified_dates:
            continue
        b = session_bars(d).get(symbol)
        if b:
            prov.append({
                "date": d, "open": b["open"], "high": b["high"],
                "low": b["low"], "close": b["close"],
                "volume": b["volume"], "amount": b["amount"],
                "trades": b["trades"], "data_class": "live_provisional"})
    prov.sort(key=lambda r: r["date"])
    return {
        "schema": "nepse-live-history/1",
        "symbol": symbol,
        "certified_rows": [{**r, "data_class": "certified_historical"}
                           for r in certified_rows],
        "provisional_rows": prov,
        "latest_certified_session": max(certified_dates) if certified_dates else None,
        "latest_provisional_session": prov[-1]["date"] if prov else None,
        "data_class": "mixed_certified_plus_live_provisional",
        "certified": False,
        "research_only": True,
        "production_recommendations_enabled": False,
        "note": "Provisional bars are derived from public floorsheet "
                "transactions and are not certified; they never enter "
                "certified-history backtests or certification ledgers.",
        "generated_at_npt": _npt_now().isoformat(timespec="seconds"),
    }
