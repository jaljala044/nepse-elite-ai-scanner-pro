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

import hashlib
import json
import math
import subprocess
from decimal import Decimal, InvalidOperation
import threading
import time
from datetime import date, datetime, timedelta, timezone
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

# Effective-dated NEPSE session rules live in app/session_calendar.py
# (REGIMES) plus data/reference/nepse_session_calendar.csv evidence rows.
# Intraday phases (schedule-derived): PRE_OPEN <10:15, CONTINUOUS
# 10:15–15:00, CLOSING 15:00–15:15 NPT on a verified/candidate session.
_PRE_OPEN_END = 10 * 60 + 15
_CLOSE_AUCTION_START = 15 * 60
_SESSION_END = 15 * 60 + 15

MARKET_TTL = 45.0        # seconds between upstream refetches (rate-limit safe)
FLOOR_TTL = 60.0         # today's floorsheet may still be updating
LOOKUP_TTL = 3600.0
MIN_REFRESH_INTERVAL = 30.0

_cache: dict[str, tuple[float, object]] = {}
_errors: dict[str, str] = {}
_assembly_guard = threading.RLock()
_provenance: dict[str, dict] = {}
_last_refresh_attempt = 0.0

# Single-flight fetch coordination (QA-A9-02): concurrent callers on an
# expired/missing path share ONE upstream fetch instead of stampeding
# the provider. Per-path locks are created lazily; dict mutation is
# guarded so lock creation itself is thread-safe.
_fetch_locks: dict[str, threading.Lock] = {}
_fetch_locks_guard = threading.Lock()

# Short negative-cache backoff: when a fetch fails with no usable stale
# payload, concurrent callers would otherwise each retry upstream in
# turn. The marker only suppresses refetches for NEG_TTL seconds and
# never masks a successful payload; forced refreshes (ttl<=0) bypass it.
NEG_TTL = 2.0
_neg_cache: dict[str, tuple[float, str]] = {}


def _path_lock(path: str) -> threading.Lock:
    with _fetch_locks_guard:
        return _fetch_locks.setdefault(path, threading.Lock())
_disk_dir = Path(__file__).resolve().parents[1] / "data" / "live"
_CALENDAR_PATH = (Path(__file__).resolve().parents[2]
                  / "data" / "reference" / "nepse_session_calendar.csv")
_calendar_cache: dict | None = None


def _calendar() -> dict:
    """Effective-dated session evidence (verified/closed/holidays)."""
    global _calendar_cache
    if _calendar_cache is not None:
        return _calendar_cache
    try:
        from .session_calendar import load_calendar
        _calendar_cache = load_calendar(_CALENDAR_PATH)
    except Exception:  # noqa: BLE001 - degrade to schedule candidates only
        _calendar_cache = {}
    return _calendar_cache


def _session_day(day: date) -> dict:
    """Classify one date: holiday/closed evidence wins, else regime candidate."""
    from .session_calendar import schedule_candidate
    ev = _calendar().get(day)
    if ev:
        status = ev["status"]
        trading = status in {"verified_open", "verified_exceptional_open",
                             "project_accepted_open"}
        return {"date": day.isoformat(), "trading_day": trading,
                "basis": "calendar_evidence", "evidence_status": status,
                "reason": ev.get("notes", "")}
    candidate, note = schedule_candidate(day)
    return {"date": day.isoformat(), "trading_day": candidate,
            "basis": "schedule_candidate", "evidence_status": None,
            "reason": note}


def _fresh_hit(path: str, ttl: float, now: float):
    hit = _cache.get(path)
    if hit and now - hit[0] < ttl:
        return hit[1], _errors.get(path), now - hit[0]
    return None


def _neg_hit(path: str, ttl: float, now: float):
    """Negative-cache hit: last fetch failed < NEG_TTL ago. Serves the
    same fallback a fresh failed fetch would — stale payload + error
    when one exists, honest (None, err) otherwise. Returns None when
    no backoff applies."""
    if ttl <= 0:
        return None
    neg = _neg_cache.get(path)
    if not neg or now - neg[0] >= NEG_TTL:
        return None
    stale = _cache.get(path)
    if stale is not None:
        return stale[1], neg[1], now - stale[0]
    return None, neg[1], -1.0


def _get(path: str, ttl: float) -> tuple[object | None, str | None, float]:
    """Fetch with in-memory TTL cache. Returns (payload, error, age_s).

    Single-flight: only one thread performs the upstream fetch per
    path; waiters re-check the cache (or negative marker) after the
    lock is released, so a cold start costs one fetch round, not N.
    """
    now = time.monotonic()
    hit = _fresh_hit(path, ttl, now)
    if hit is not None:
        return hit
    neg = _neg_hit(path, ttl, now)
    if neg is not None:
        return neg
    with _path_lock(path):
        now = time.monotonic()
        hit = _fresh_hit(path, ttl, now)
        if hit is not None:
            return hit
        neg = _neg_hit(path, ttl, now)
        if neg is not None:
            return neg
        stale = _cache.get(path)
        try:
            # curl matches repo convention: system certs work where urllib's
            # certifi chain fails on some hosts (see tools/daily_collection.py).
            proc = subprocess.run(
                ["curl", "-fgsS", "--max-time", "25",
                 "-H", "User-Agent: nepse-terminal-live/1.0",
                 "-H", "Accept: application/json",
                 f"{BASE}/{path}"],
                capture_output=True, timeout=35)
            if proc.returncode != 0:
                raise RuntimeError(
                    (proc.stderr or b"").decode()[:160] or f"curl rc={proc.returncode}")
            raw = proc.stdout
            payload = json.loads(raw.decode("utf-8"))
            with _assembly_guard:
                _cache[path] = (now, payload)
                _neg_cache.pop(path, None)
                _provenance[path] = {
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "retrieved_at_utc": datetime.now(timezone.utc)
                    .isoformat(timespec="seconds"),
                    "bytes": len(raw)}
                _errors.pop(path, None)
            return payload, None, 0.0
        except Exception as exc:  # noqa: BLE001 - report, keep serving cache
            err = f"{type(exc).__name__}: {exc}"[:200]
            with _assembly_guard:
                _errors[path] = err
                if ttl > 0:
                    # Start the backoff when the failure is observed, not
                    # when the fetch began; slow upstream failures must still
                    # suppress an immediate serialized retry.
                    _neg_cache[path] = (time.monotonic(), err)
            if stale is not None:
                return stale[1], err, now - stale[0]
            return None, err, -1.0


def _payload(name: str) -> dict:
    """Return a market file payload or an honest unavailable marker.

    When the freshest fetch failed but a stale payload is being served,
    the payload is explicitly labelled ``degraded``/``served_stale`` —
    cached fallback data is never presented as fresh."""
    data, err, _age = _get(f"market/{name}", MARKET_TTL)
    if data is None:
        return {"status": "unavailable", "reason": err or "fetch_failed"}
    out = {"status": "ok", "data": data,
           "source": f"{BASE}/market/{name}"}
    if err is not None:
        out["degraded"] = True
        out["served_stale"] = True
        out["error"] = err
    return out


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
    """Effective-dated session state: calendar evidence > regime candidate,
    then intraday phase (pre-open / continuous / closing / closed)."""
    now = _npt_now()
    mins = now.hour * 60 + now.minute
    day = _session_day(now.date())
    if not day["trading_day"]:
        phase = "HOLIDAY_OR_NON_SESSION"
        session = "CLOSED"
    elif mins < _PRE_OPEN_END:
        phase, session = "PRE_OPEN", "PRE_OPEN"
    elif mins < _CLOSE_AUCTION_START:
        phase, session = "CONTINUOUS_TRADING", "OPEN"
    elif mins < _SESSION_END:
        phase, session = "CLOSING_SESSION", "CLOSING"
    else:
        phase, session = "AFTER_CLOSE", "CLOSED"
    return {
        "npt_datetime": now.isoformat(timespec="seconds"),
        "npt_date": now.date().isoformat(),
        "weekday": now.strftime("%A"),
        "trading_day": day["trading_day"],
        "session_basis": day["basis"],
        "calendar_evidence_status": day["evidence_status"],
        "calendar_reason": day["reason"],
        "phase": phase,
        "scheduled_session": session,
        "session_hours_npt": "pre-open <10:15 · continuous 10:15–15:00 · "
                            "closing 15:00–15:15 NPT",
        "phase_note": "Phase boundaries are schedule-derived; exchange "
                      "circulars may adjust them for special sessions.",
    }


def _quote_timestamp(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        parsed = parsed.replace(tzinfo=NPT)
    return parsed.astimezone(NPT)


def _latest_quote_ts(live_rows: list) -> str | None:
    stamps = [_quote_timestamp(r.get("last_updated"))
              for r in live_rows if isinstance(r, dict)]
    valid = [stamp for stamp in stamps if stamp is not None]
    return max(valid).isoformat(timespec="seconds") if valid else None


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
    freshness_errors = {k: v for k, v in errors.items()
                         if k in {"market/status.json", "market/live.json"}}
    # Floorsheet and lookup failures are reported separately; they do not
    # make otherwise fresh quote/status inputs stale.
    market_active = sched["phase"] in ("CONTINUOUS_TRADING", "CLOSING_SESSION")
    stale = bool(freshness_errors) or not rows or (
        market_active and (delay_s is None or delay_s > 900))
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
        "source_errors": errors,
        "stale_reason": ("upstream fetch errors: " + ", ".join(freshness_errors)
                         if freshness_errors else
                         "no live quotes returned" if not rows else
                         "live quote timestamp unavailable or invalid"
                         if stale and delay_s is None else
                         f"latest quote {delay_s}s old during active session"
                         if stale and delay_s is not None else None),
        "provenance": {k: _provenance.get(k) for k in
                       ("market/status.json", "market/live.json")},
        "upstream": BASE,
        "generated_at_npt": _npt_now().isoformat(timespec="seconds"),
    }


_freshness_memo: dict = {"rows": None, "timestamps": None}


def _feed_freshness(rows: list) -> dict:
    """Per-symbol freshness with parsed timestamps cached, never cached ages."""
    if _freshness_memo["rows"] is rows:
        timestamps = _freshness_memo["timestamps"] or []
    else:
        timestamps = []
        for row in rows:
            stamp = _quote_timestamp(
                row.get("last_updated") if isinstance(row, dict) else None)
            if stamp is not None:
                timestamps.append(stamp)
        _freshness_memo["rows"] = rows
        _freshness_memo["timestamps"] = tuple(timestamps)
    now = _npt_now()
    ages = [max(0, int((now - stamp).total_seconds()))
            for stamp in timestamps]
    if not ages:
        return {"symbols_with_timestamp": 0, "status": "unavailable"}
    ages.sort()
    return {
        "symbols_with_timestamp": len(ages),
        "newest_age_seconds": ages[0],
        "oldest_age_seconds": ages[-1],
        "median_age_seconds": ages[len(ages) // 2],
        "stale_symbols_gt_15min": sum(1 for age in ages if age > 900),
        "status": "computed",
    }


def _index_arithmetic(row: dict) -> str:
    """Validate close/previousClose/change/perChange arithmetic."""
    try:
        prev = float(row.get("previousClose"))
        cur = row.get("currentValue", row.get("close"))
        change = float(row.get("change"))
        per = row.get("perChange")
        if prev <= 0 or cur is None:
            return "unverifiable"
        exp_change = float(cur) - prev
        ok_change = abs(change - exp_change) <= max(0.05, abs(exp_change) * 0.01)
        ok_per = True
        if per is not None:
            exp_per = exp_change / prev * 100
            ok_per = abs(float(per) - exp_per) <= max(0.05, abs(exp_per) * 0.01)
        return "consistent" if (ok_change and ok_per) else "inconsistent"
    except (TypeError, ValueError):
        return "unverifiable"


def _monthly_indices() -> dict | None:
    month = _npt_now().strftime("%Y-%m")
    data, _err, _age = _get(f"indices/monthly/{month}.json", 300.0)
    return data if isinstance(data, dict) else None


def _sector_values(sector_payload: dict, monthly: dict | None) -> list:
    """Merge sector-index metadata with latest monthly series values."""
    series = (monthly or {}).get("series") or {}
    dates = (monthly or {}).get("dates") or []
    out = []
    meta = sector_payload.get("data") if sector_payload.get("status") == "ok" else []
    for row in meta if isinstance(meta, list) else []:
        code = row.get("indexCode")
        entry = {"indexCode": code, "indexName": row.get("indexName"),
                 "sector": (row.get("sectorMaster") or {}).get("sectorDescription")}
        s = series.get(code)
        if s and dates:
            last = s[-1]
            # columns: dateIndex, close, open, high, low, turnover, volume, trades
            if isinstance(last, list) and len(last) >= 8:
                index = last[0]
                if (isinstance(index, bool) or not isinstance(index, int)
                        or index < 0 or index >= len(dates)):
                    entry.update({"value": None, "as_of": None,
                                  "intraday_forming": False,
                                  "value_status": "invalid_date_index"})
                else:
                    close = last[1] or None  # 0 means still forming today
                    entry.update({
                        "value": close, "open": last[2], "high": last[3],
                        "low": last[4], "turnover": last[5], "volume": last[6],
                        "trades": last[7], "as_of": dates[index],
                        "intraday_forming": close is None,
                        "previous_value": (s[-2][1]
                                           if len(s) > 1 and isinstance(s[-2], list)
                                           and len(s[-2]) > 1 else None)})
        out.append(entry)
    return out


_ASSEMBLY_PATHS = (
    "market/summary.json", "market/indices.json",
    "market/sector_indices.json", "market/top_stocks.json",
    "market/live.json", "market/supply_demand.json",
)

# Versioned assembled-payload memo. The guard makes the cache timestamp
# snapshot and the payload/body slot one atomic identity; a concurrent
# refetch can never pair old values with a new key or serialized body.
_live_assembly: dict = {"key": None, "payload": None, "body": None}


def _assembly_key() -> tuple:
    monthly = f"indices/monthly/{_npt_now().strftime('%Y-%m')}.json"
    source_key = tuple((p, _cache.get(p, (0.0, None))[0], _errors.get(p))
                       for p in _ASSEMBLY_PATHS + (monthly,))
    # Freshness ages are time-dependent even when source bytes are unchanged.
    return source_key + (("freshness_bucket", int(_npt_now().timestamp() // 30)),)


def _inputs_match_cache(payloads, monthly) -> bool:
    names = ("market/summary.json", "market/indices.json",
             "market/sector_indices.json", "market/top_stocks.json",
             "market/live.json", "market/supply_demand.json")
    with _assembly_guard:
        for name, payload in zip(names, payloads):
            cached = _cache.get(name)
            data = payload.get("data") if isinstance(payload, dict) else None
            if cached is not None and data is not cached[1]:
                return False
            if cached is None and data is not None:
                return False
        month_path = f"indices/monthly/{_npt_now().strftime('%Y-%m')}.json"
        cached_month = _cache.get(month_path)
        if cached_month is not None and monthly is not cached_month[1]:
            return False
        if cached_month is None and monthly is not None:
            return False
    return True


def live_market() -> dict:
    """Dashboard payload: summary, indices, sectors, breadth, top lists."""
    payloads = None
    monthly = None
    key = None
    for _attempt in range(3):
        payloads = (
            _payload("summary.json"), _payload("indices.json"),
            _payload("sector_indices.json"), _payload("top_stocks.json"),
            _payload("live.json"), _payload("supply_demand.json"))
        monthly = _monthly_indices()
        if not _inputs_match_cache(payloads, monthly):
            continue
        with _assembly_guard:
            key = _assembly_key()
            if (_live_assembly["key"] == key
                    and _live_assembly["payload"] is not None):
                return _live_assembly["payload"]
        break
    if payloads is None:
        payloads = tuple(_payload(name) for name in (
            "summary.json", "indices.json", "sector_indices.json",
            "top_stocks.json", "live.json", "supply_demand.json"))
    summary, indices, sectors, tops, live, supply = payloads

    # Validate index arithmetic on every returned row.
    if indices.get("status") == "ok" and isinstance(indices.get("data"), list):
        indices = {**indices, "data": [
            {**r, "arithmetic_check": _index_arithmetic(r)}
            for r in indices["data"]]}

    breadth = {"advancing": None, "declining": None, "unchanged": None,
               "status": "unavailable"}
    rows = live.get("data") if live.get("status") == "ok" else None
    if isinstance(rows, list) and rows:
        adv = dec = unc = 0
        for r in rows:
            if not isinstance(r, dict):
                continue
            ch = r.get("change")
            if (not isinstance(ch, (int, float)) or isinstance(ch, bool)
                    or not math.isfinite(float(ch))):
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

    result = {
        "schema": "nepse-live-market/1",
        "data_class": "live_provisional",
        "certified": False,
        "research_only": True,
        "production_recommendations_enabled": False,
        "breadth": breadth,
        "sector_values": _sector_values(sectors, monthly),
        "indices_monthly": ({"status": "ok", "data": monthly,
                             "source": f"{BASE}/indices/monthly/"
                                       f"{_npt_now().strftime('%Y-%m')}.json"}
                            if monthly else
                            {"status": "unavailable",
                             "reason": "monthly_indices_fetch_failed"}),
        "provenance": {k: _provenance.get(k) for k in
                       ("market/summary.json", "market/indices.json",
                        "market/sector_indices.json", "market/top_stocks.json",
                        "market/live.json", "market/supply_demand.json")},
        "freshness": _feed_freshness(rows if isinstance(rows, list) else []),
        "summary": trim(summary),
        "indices": trim(indices),
        "sector_indices": trim(sectors),
        "top_stocks": trim(tops),
        "supply_demand": trim(supply),
        # Assembly timestamp of the memoized payload — data freshness
        # itself is reported by the `freshness` block per symbol.
        "generated_at_npt": _npt_now().isoformat(timespec="seconds"),
    }
    with _assembly_guard:
        # Do not publish a memo if any constituent changed during assembly.
        if key is not None and _assembly_key() == key:
            _live_assembly.update({"key": key, "payload": result, "body": None})
    return result


def live_market_response():
    """Pre-serialized JSON response for /v1/live/market.

    The assembled payload is memoized on constituent cache state, so
    the JSON body is serialized once per upstream refresh instead of
    once per request. Falls back to the plain dict if serialization
    fails (e.g. non-finite upstream floats)."""
    payload = live_market()
    with _assembly_guard:
        # Serialize/cache only on the exact entry that supplied this payload.
        if _live_assembly["payload"] is not payload:
            body = None
        else:
            body = _live_assembly["body"]
            if body is None:
                try:
                    body = json.dumps(payload, ensure_ascii=False,
                                      allow_nan=False,
                                      separators=(",", ":")).encode("utf-8")
                except (ValueError, TypeError, OverflowError):
                    return payload
                if _live_assembly["payload"] is payload:
                    _live_assembly["body"] = body
    if body is None:
        return payload
    from fastapi.responses import Response
    return Response(content=body, media_type="application/json")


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
        # Only completed sessions are persisted; intraday files keep
        # updating upstream and must be refetched each time.
        if date_str < _npt_now().date().isoformat() and not path.exists():
            path.write_text(json.dumps(payload))
    except OSError:
        pass
    return payload


def _floor_for_date(date_str: str):
    """Prefer disk copy for completed sessions; today's file is still
    updating intraday so it is always refetched (never permanently cached)."""
    path = _disk_floor_path(date_str)
    if path.exists() and date_str < _npt_now().date().isoformat():
        try:
            return json.loads(path.read_text()), None
        except (OSError, ValueError):
            pass
    payload, err, _ = _floor_payload(date_str)
    return payload, err


_TIME_RE = None  # compiled lazily


def _valid_transactions(payload: dict) -> tuple[list[dict], dict]:
    """Validate floorsheet rows before any aggregation.

    Checks contract id, broker ids, positive integer qty, positive rate,
    amount ≈ qty*rate, HH:MM:SS time, duplicate contract ids, and
    chronological ordering sanity. Returns (rows, stats)."""
    import re
    global _TIME_RE
    if _TIME_RE is None:
        _TIME_RE = re.compile(r"^\d{2}:\d{2}:\d{2}$")
    rows, rejected = [], {"total": 0, "reasons": {}}
    seen_ids: set[int] = set()
    prev_key = None
    out_of_order = 0
    for t in payload.get("transactions") or []:
        try:
            cid, sid, buyer, seller, qty, rate, amount, tm = t
            ids = [Decimal(str(value)) for value in
                   (cid, sid, buyer, seller)]
            qty_d = Decimal(str(qty))
            rate_d = Decimal(str(rate))
            amount_d = Decimal(str(amount or 0))
            if any(not value.is_finite()
                   or value != value.to_integral_value() for value in ids):
                raise ValueError("non_integral_id")
            if (not qty_d.is_finite()
                    or qty_d != qty_d.to_integral_value()):
                raise ValueError("non_integral_quantity")
            cid_i, sid_i, buyer_i, seller_i = map(int, ids)
            qty_i = int(qty_d)
            tm_s = str(tm)
        except (TypeError, ValueError, IndexError, InvalidOperation):
            rejected["total"] += 1
            rejected["reasons"]["malformed_row"] = \
                rejected["reasons"].get("malformed_row", 0) + 1
            continue
        reason = None
        if cid_i <= 0 or cid_i in seen_ids:
            reason = "invalid_or_duplicate_contract_id"
        elif sid_i <= 0 or buyer_i <= 0 or seller_i <= 0:
            reason = "invalid_ids"
        elif qty_i <= 0:
            reason = "nonpositive_qty"
        elif not rate_d.is_finite() or rate_d <= 0:
            reason = "invalid_rate"
        elif (not amount_d.is_finite() or amount_d < 0
              or abs(amount_d - Decimal(qty_i) * rate_d) >
              max(Decimal("1"), Decimal("0.01") * Decimal(qty_i) * rate_d)):
            reason = "amount_mismatch"
        elif not _TIME_RE.fullmatch(tm_s):
            reason = "invalid_time"
        else:
            try:
                datetime.strptime(tm_s, "%H:%M:%S")
            except ValueError:
                reason = "invalid_time"
        if reason:
            rejected["total"] += 1
            rejected["reasons"][reason] = rejected["reasons"].get(reason, 0) + 1
            continue
        seen_ids.add(cid_i)
        key = (tm_s, cid_i)
        if prev_key is not None and key < prev_key:
            out_of_order += 1
        prev_key = key if prev_key is None or key > prev_key else prev_key
        rows.append({"contract_id": cid_i, "stock_id": sid_i,
                     "buyer_id": buyer_i, "seller_id": seller_i,
                     "qty": qty_i, "rate": float(rate_d), "amount": float(amount_d),
                     "time": tm_s})
    if out_of_order:
        rejected["out_of_order_rows"] = out_of_order
    rejected["accepted"] = len(rows)
    return rows, rejected


def session_bars(date_str: str) -> dict[str, dict]:
    """Derive provisional OHLCV bars per symbol from a floorsheet date."""
    payload, err = _floor_for_date(date_str)
    if not isinstance(payload, dict) or not payload.get("transactions"):
        return {}
    _, id2sym = _symbol_maps()
    valid, _stats = _valid_transactions(payload)
    bars: dict[str, dict] = {}
    # contractId embeds sequence; sort by time then contractId for OHLC.
    for t in sorted(valid, key=lambda r: (r["time"], r["contract_id"])):
        info = id2sym.get(t["stock_id"])
        if not info:
            continue
        sym = info["symbol"]
        rate = t["rate"]
        b = bars.setdefault(sym, {
            "symbol": sym, "name": info.get("name"),
            "open": rate, "high": rate, "low": rate, "close": rate,
            "volume": 0, "amount": 0.0, "trades": 0})
        b["high"] = max(b["high"], rate)
        b["low"] = min(b["low"], rate)
        b["close"] = rate
        b["volume"] += t["qty"]
        b["amount"] += t["amount"]
        b["trades"] += 1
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
    freshness = None
    if isinstance(quote, dict) and quote.get("last_updated"):
        try:
            qts = datetime.fromisoformat(str(quote["last_updated"]))
            if qts.tzinfo is None:
                qts = qts.replace(tzinfo=NPT)
            age = max(0, int((_npt_now() - qts.astimezone(NPT)).total_seconds()))
            freshness = {"last_updated": quote["last_updated"],
                         "age_seconds": age,
                         "stale": age > 900}
        except ValueError:
            freshness = {"last_updated": quote.get("last_updated"),
                         "age_seconds": None, "stale": True}
    elif live.get("status") == "ok":
        freshness = {"last_updated": None, "age_seconds": None,
                     "stale": True,
                     "reason": "symbol_not_in_live_feed"}
    return {
        "schema": "nepse-live-quote/1",
        "symbol": symbol,
        "stock_id": stock_id,
        "intraday": quote if quote is not None else {
            "status": "unavailable",
            "reason": "symbol_not_in_live_feed" if live.get("status") == "ok"
                      else (live.get("reason") or "live_feed_unavailable")},
        "freshness": freshness,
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
    valid, vstats = _valid_transactions(payload)
    rows = []
    totals = {"qty": 0, "amount": 0.0}
    buyer_qty: dict[int, int] = {}
    seller_qty: dict[int, int] = {}
    for t in valid:
        if t["stock_id"] != int(stock_id):
            continue
        rows.append({
            "contract_id": t["contract_id"], "time": t["time"],
            "qty": t["qty"], "rate": t["rate"], "amount": t["amount"],
            "buyer": {"id": t["buyer_id"],
                      "name": brokers.get(t["buyer_id"], f"broker_{t['buyer_id']}")},
            "seller": {"id": t["seller_id"],
                       "name": brokers.get(t["seller_id"], f"broker_{t['seller_id']}")},
        })
        totals["qty"] += t["qty"]
        totals["amount"] += t["amount"]
        buyer_qty[t["buyer_id"]] = buyer_qty.get(t["buyer_id"], 0) + t["qty"]
        seller_qty[t["seller_id"]] = seller_qty.get(t["seller_id"], 0) + t["qty"]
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
        "validation": vstats,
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


def _iso_session_date(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip()[:10]).isoformat()
    except ValueError:
        return None


def live_history(symbol: str, certified_rows: list[dict]) -> dict:
    """Certified bars + provisional daily bars, kept strictly separate."""
    symbol = symbol.upper()
    dates = floorsheet_dates()
    certified_dates = {
        normalized for row in certified_rows
        if isinstance(row, dict)
        for normalized in [_iso_session_date(row.get("date"))]
        if normalized is not None
    }
    prov = []
    for raw_day in dates:
        day = _iso_session_date(raw_day)
        if day is None or day in certified_dates:
            continue
        b = session_bars(day).get(symbol)
        if b:
            prov.append({
                "date": day, "open": b["open"], "high": b["high"],
                "low": b["low"], "close": b["close"],
                "volume": b["volume"], "amount": b["amount"],
                "trades": b["trades"], "data_class": "live_provisional"})
    prov.sort(key=lambda r: r["date"])
    # Today's intraday quote becomes a provisional bar when the symbol is
    # in the live feed (open may be unknown pre-first-print — kept null,
    # never back-filled from previous close).
    intraday_bar = None
    live = _payload("live.json")
    if live.get("status") == "ok" and isinstance(live.get("data"), list):
        for r in live["data"]:
            if isinstance(r, dict) and str(r.get("symbol", "")).upper() == symbol \
                    and r.get("ltp") is not None:
                quote_time = _quote_timestamp(r.get("last_updated"))
                now_npt = _npt_now()
                if (quote_time is None
                        or quote_time.date() != now_npt.date()
                        or quote_time > now_npt + timedelta(minutes=5)):
                    continue
                intraday_bar = {
                    "date": quote_time.date().isoformat(),
                    "open": None, "high": r.get("high"), "low": r.get("low"),
                    "close": r.get("ltp"), "volume": r.get("volume"),
                    "amount": r.get("turnover"), "trades": r.get("trades"),
                    "previous_close": r.get("previous_close"),
                    "last_updated": quote_time.isoformat(timespec="seconds"),
                    "data_class": "live_intraday"}
                break
    return {
        "schema": "nepse-live-history/1",
        "symbol": symbol,
        "certified_rows": [{**r, "data_class": "historical_research"}
                           for r in certified_rows],
        "provisional_rows": prov,
        "latest_certified_session": max(certified_dates) if certified_dates else None,
        "latest_provisional_session": prov[-1]["date"] if prov else None,
        "intraday_bar": intraday_bar,
        "data_class": "mixed_historical_research_plus_live_provisional",
        "certified": False,
        "research_only": True,
        "production_recommendations_enabled": False,
        "note": "Provisional bars are derived from public floorsheet "
                "transactions and are not certified; they never enter "
                "certified-history backtests or certification ledgers.",
        "generated_at_npt": _npt_now().isoformat(timespec="seconds"),
    }
