"""Live research market-health read model (owner-testing P0 fixes).

Computes descriptive market-health components from the verified staging
database (``NEPSE_API_DATABASE`` / ``NEPSE_STAGING_DB``):

- ``market_indices``  → turnover, advancers/decliners breadth
- ``sector_indices``  → sector participation breadth
- ``daily_ohlcv``     → equal-weight price index → trend & volatility

Hard rules:
- ``research_only=true``; no production score, regime authority, or
  trade recommendation is emitted. ``production_health_score`` stays
  null and ``action`` stays ``PRESERVE_CAPITAL`` unless a future
  certified producer supplies one.
- Every component reports ``status`` + ``coverage``; missing inputs
  yield ``UNAVAILABLE`` with a machine-readable reason — never zero,
  never fabricated.
- ``decision_session`` is the max verified ``trade_date`` actually
  present in the data; ``data_timestamp`` is when this payload was
  generated. Both are displayed, not assumed.
"""
from __future__ import annotations

import os
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

UNKNOWN = "UNKNOWN"


def _db_path() -> str | None:
    return ((os.environ.get("NEPSE_STAGING_DB") or "").strip()
            or (os.environ.get("NEPSE_API_DATABASE") or "").strip()
            or None)


def _connect():
    path = _db_path()
    if not path or not Path(path).expanduser().is_file():
        return None, "staging_db_missing"
    try:
        import duckdb
        return duckdb.connect(str(Path(path).expanduser()), read_only=True), None
    except Exception as exc:  # lock contention, version, corruption
        return None, f"staging_db_unreadable:{exc}"


def _unavail(reason: str) -> dict[str, Any]:
    return {"status": "UNAVAILABLE", "reason": reason, "value": None,
            "coverage": 0.0}


def _ok(value: Any, coverage: float, **extra) -> dict[str, Any]:
    return {"status": "OK", "value": value, "coverage": coverage, **extra}


def _table_exists(con, name: str) -> bool:
    try:
        con.execute(f'SELECT 1 FROM "{name}" LIMIT 0')
        return True
    except Exception:
        return False


def _scalar(con, sql: str, params=None):
    try:
        return con.execute(sql, params or []).fetchone()
    except Exception:
        return None


def _component_trend(con) -> dict[str, Any]:
    """Equal-weight index trend: mean of per-symbol last-60-session
    returns cumulative index vs its 20-session mean. Methodology is
    disclosed; it is a research proxy, not the official NEPSE index."""
    if not _table_exists(con, "daily_ohlcv"):
        return _unavail("daily_ohlcv_missing")
    # equal-weight normalized index: each symbol's close relative to its
    # first observed close, averaged per session.
    try:
        rows = con.execute("""
            WITH first_px AS (
              SELECT symbol, close AS base
              FROM daily_ohlcv
              QUALIFY row_number() OVER (PARTITION BY symbol
                                         ORDER BY trading_date) = 1),
            norm AS (
              SELECT d.trading_date, d.symbol,
                     d.close / nullif(f.base, 0) AS rel
              FROM daily_ohlcv d JOIN first_px f USING (symbol)),
            daily AS (
              SELECT trading_date, avg(rel) AS level
              FROM norm GROUP BY trading_date)
            SELECT trading_date, level FROM daily
            ORDER BY trading_date""").fetchall()
    except Exception as exc:
        return _unavail(f"trend_compute_failed:{exc}")
    if len(rows) < 25:
        return _unavail(f"insufficient_history:{len(rows)}_sessions")
    levels = [float(r[1]) for r in rows]
    latest_date, latest = rows[-1][0], levels[-1]
    ma20 = sum(levels[-20:]) / 20
    trend = (latest / ma20 - 1.0) if ma20 else None
    slope = None
    if len(levels) >= 40:
        recent = levels[-20:]
        prior = levels[-40:-20]
        early = sum(prior) / len(prior)
        late = sum(recent) / len(recent)
        slope = (late / early - 1.0) if early else None
    return _ok({
        "proxy_index_latest": round(latest, 6),
        "index_vs_20session_mean_pct": round(trend * 100, 2) if trend is not None else None,
        "index_slope_last20_vs_prior20_pct": round(slope * 100, 2) if slope is not None else None,
        "methodology": "equal_weight_close_vs_first_observation_per_symbol",
        "sessions_used": len(rows),
        "latest_session": str(latest_date),
    }, min(1.0, len(rows) / 120.0))


def _component_breadth(con) -> dict[str, Any]:
    if not _table_exists(con, "market_indices"):
        return _unavail("market_indices_missing")
    row = _scalar(con, """
        SELECT date, advancers, decliners, unchanged, turnover_npr,
               traded_securities
        FROM market_indices ORDER BY date DESC LIMIT 1""")
    if not row:
        return _unavail("market_indices_empty")
    date_, adv, dec, unch, turnover, secs = row
    if any(value is None for value in (adv, dec, unch)):
        return _unavail("breadth_counts_missing")
    total = adv + dec + unch
    ad_ratio = (adv / dec) if dec else None
    return _ok({
        "session": str(date_),
        "advancers": adv, "decliners": dec, "unchanged": unch,
        "advance_decline_ratio": (round(ad_ratio, 3)
                                  if ad_ratio is not None else None),
        "advance_pct": round(100.0 * adv / total, 1) if total else None,
        "traded_securities": secs,
    }, 1.0 if total else 0.0)


def _component_turnover(con) -> dict[str, Any]:
    if not _table_exists(con, "market_indices"):
        return _unavail("market_indices_missing")
    try:
        rows = con.execute("""
            SELECT date, turnover_npr FROM market_indices
            WHERE turnover_npr IS NOT NULL
            ORDER BY date DESC LIMIT 21""").fetchall()
    except Exception as exc:
        return _unavail(f"turnover_query_failed:{exc}")
    if not rows:
        return _unavail("no_turnover_rows")
    latest_date, latest = rows[0]
    latest_f = float(latest) if latest is not None else None
    prior = [float(r[1]) for r in rows[1:] if r[1] is not None]
    avg20 = sum(prior) / len(prior) if prior else None
    vs_avg = (latest_f / avg20) if (
        avg20 is not None and avg20 != 0 and latest_f is not None) else None
    return _ok({
        "session": str(latest_date),
        "turnover_npr_latest": latest_f,
        "turnover_vs_prior_sessions_avg": round(vs_avg, 3)
        if vs_avg is not None else None,
        "prior_sessions_used": len(prior),
    }, min(1.0, (len(prior) + 1) / 21.0))


def _component_sector_participation(con) -> dict[str, Any]:
    if not _table_exists(con, "sector_indices"):
        return _unavail("sector_indices_missing")
    try:
        row = _scalar(con, """
            WITH latest AS (
              SELECT max(date) d FROM sector_indices),
            day AS (
              SELECT sector, close FROM sector_indices, latest
              WHERE date = latest.d),
            prev AS (
              SELECT s.sector, s.close FROM sector_indices s
              JOIN (SELECT sector, max(date) d FROM sector_indices
                    WHERE date < (SELECT d FROM latest)
                    GROUP BY sector) p
                ON s.sector = p.sector AND s.date = p.d)
            SELECT count(day.sector), count(prev.sector),
                   sum(CASE WHEN day.close > prev.close THEN 1 ELSE 0 END),
                   sum(CASE WHEN day.close < prev.close THEN 1 ELSE 0 END)
            FROM day LEFT JOIN prev USING (sector)""")
        latest_day = _scalar(con, "SELECT max(date) FROM sector_indices")
    except Exception as exc:
        return _unavail(f"sector_query_failed:{exc}")
    if not row or not row[0]:
        return _unavail("sector_indices_empty")
    n, comparable, up, down = row
    n = int(n or 0)
    comparable = int(comparable or 0)
    if not n or not comparable:
        return _unavail("no_comparable_sector_closes")
    return _ok({
        "session": str(latest_day[0]) if latest_day else UNKNOWN,
        "sectors_tracked": n,
        "sectors_compared": comparable,
        "sectors_up": int(up or 0), "sectors_down": int(down or 0),
        "participation_pct_up": round(100.0 * int(up or 0) / comparable, 1),
    }, comparable / n)


def _component_volatility(con) -> dict[str, Any]:
    """20-session annualized volatility of the equal-weight proxy index."""
    if not _table_exists(con, "daily_ohlcv"):
        return _unavail("daily_ohlcv_missing")
    try:
        rows = con.execute("""
            WITH first_px AS (
              SELECT symbol, close AS base FROM daily_ohlcv
              QUALIFY row_number() OVER (PARTITION BY symbol
                                         ORDER BY trading_date) = 1),
            norm AS (
              SELECT d.trading_date, d.close / nullif(f.base,0) AS rel
              FROM daily_ohlcv d JOIN first_px f USING (symbol)),
            daily AS (SELECT trading_date, avg(rel) level
                      FROM norm GROUP BY trading_date
                      ORDER BY trading_date)
            SELECT level FROM daily ORDER BY trading_date DESC
            LIMIT 21""").fetchall()
    except Exception as exc:
        return _unavail(f"volatility_compute_failed:{exc}")
    if len(rows) < 10:
        return _unavail(f"insufficient_history:{len(rows)}_sessions")
    levels = [float(r[0]) for r in reversed(rows)]
    rets = [levels[i] / levels[i - 1] - 1.0
            for i in range(1, len(levels)) if levels[i - 1]]
    if len(rets) < 5:
        return _unavail("insufficient_returns")
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    import math
    ann = math.sqrt(var) * math.sqrt(250)
    return _ok({
        "volatility_20d_annualized": round(ann, 4),
        "returns_used": len(rets),
        "methodology": "equal_weight_proxy_index_simple_returns",
    }, min(1.0, len(rets) / 20.0))


def _latest_session(con) -> str | None:
    observed = []
    for table, col in (("daily_ohlcv", "trading_date"),
                       ("market_indices", "date"),
                       ("ohlcv_2026", "trade_date")):
        if _table_exists(con, table):
            r = _scalar(con, f"SELECT max({col}) FROM {table}")
            if r and r[0] is not None:
                observed.append(str(r[0]))
    return max(observed) if observed else None


def build_market_health() -> dict[str, Any]:
    """Full payload for GET /v1/market-health."""
    generated = datetime.now(timezone.utc).isoformat()
    con, err = _connect()
    if con is None:
        return {
            "status": "insufficient_evidence",
            "schema": "nepse-market-health-live/1",
            "research_only": True,
            "production_recommendations_enabled": False,
            "production_health_score": None,
            "decision_session": None,
            "data_timestamp": generated,
            "market_health_score": None,
            "regime": "unknown",
            "trading_posture": "preserve_capital",
            "confidence": "LOW",
            "coverage_pct": 0.0,
            "coverage_status": "insufficient",
            "component_scores": {k: None for k in
                                 ("trend", "breadth", "turnover",
                                  "sector_participation", "volatility")},
            "components": {k: _unavail(err) for k in
                           ("trend", "breadth", "turnover",
                            "sector_participation", "volatility")},
            "missing_components": ["trend", "breadth", "turnover",
                                   "sector_participation", "volatility"],
            "readiness": {
                "staging_db": err,
                "production_source_store_connected": False,
                "calculator_integrated": True,
                "canonical_session_calendar":
                    "unavailable_to_market_health",
                "verified_nepse_index_ohlcv": "not_connected",
                "verified_market_summary_turnover": "not_connected",
                "verified_mature_equity_ohlcv": "not_connected",
                "verified_sector_membership":
                    "not_authoritatively_verified",
                "verified_sector_price_evidence": "not_connected",
            },
            "probability": None,
            "action": "PRESERVE_CAPITAL",
            "note": "Staging database unavailable; no live "
                    "market-health score is published.",
        }
    try:
        components = {
            "trend": _component_trend(con),
            "breadth": _component_breadth(con),
            "turnover": _component_turnover(con),
            "sector_participation": _component_sector_participation(con),
            "volatility": _component_volatility(con),
        }
        session = _latest_session(con)
    finally:
        con.close()

    observed_upload_session = session
    # The legacy daily_ohlcv table is the interactive CSV-upload store.
    # This service does not bind these rows to source receipts, a certified
    # session calendar, or a release generation, so no component is allowed
    # to claim verified staging evidence or contribute to a composite.
    components = {
        name: ({**component, "status": "PROVISIONAL",
                "source_class": "unverified_staging_or_interactive_upload"}
               if component.get("status") == "OK" else component)
        for name, component in components.items()
    }
    session = None
    ok = [c for c in components.values() if c.get("status") == "OK"]
    coverage = (sum(c.get("coverage", 0.0) for c in components.values())
                / len(components)) if components else 0.0
    missing = [k for k, c in components.items()
               if c.get("status") != "OK"]
    # descriptive composite: mean of numeric component summaries, NOT a
    # certified health score — labelled research_composite only.
    composite = None
    if len(ok) >= 3:
        vals = []
        t = components["trend"].get("value") or {}
        if t.get("index_vs_20session_mean_pct") is not None:
            vals.append(max(-1.0, min(1.0,
                        t["index_vs_20session_mean_pct"] / 10.0)))
        b = components["breadth"].get("value") or {}
        if b.get("advance_pct") is not None:
            vals.append((b["advance_pct"] - 50.0) / 50.0)
        t2 = components["turnover"].get("value") or {}
        if t2.get("turnover_vs_prior_sessions_avg") is not None:
            vals.append(max(-1.0, min(1.0,
                        (t2["turnover_vs_prior_sessions_avg"] - 1.0))))
        if vals:
            composite = round(50.0 + 50.0 * (sum(vals) / len(vals)), 1)
    return {
        "status": "research_computed" if ok else "insufficient_evidence",
        "schema": "nepse-market-health-live/1",
        "research_only": True,
        "production_recommendations_enabled": False,
        "production_health_score": None,
        "decision_session": UNKNOWN,
        "observed_upload_session_unverified": observed_upload_session,
        "data_timestamp": generated,
        "market_health_score": composite,
        "score_kind": "research_composite_descriptive_only",
        "regime": "research_descriptive",
        "trading_posture": "preserve_capital",
        "confidence": ("MEDIUM" if len(ok) == len(components)
                       else "LOW" if len(ok) >= 3 else "VERY_LOW"),
        "coverage_pct": round(coverage * 100.0, 1),
        "coverage_status": ("partial" if missing else "full")
        if ok else "insufficient",
        "component_scores": {k: (c.get("value") or {})
                             for k, c in components.items()},
        "components": components,
        "missing_components": missing,
        "readiness": {
            "staging_db": "connected",
            "production_source_store_connected": False,
            "calculator_integrated": True,
            "canonical_session_calendar": "not_connected",
            "data_sources": {
                "daily_ohlcv": "interactive_upload_unverified",
                "market_indices": "unverified_staging_table",
                "sector_indices": "unverified_staging_table",
            },
            "verified_nepse_index_ohlcv": "not_connected",
            "verified_market_summary_turnover": "not_connected",
            "official_index": "not_connected",
            "verified_sector_membership": "not_authoritatively_verified",
            "verified_sector_price_evidence": "not_connected",
        },
        "probability": None,
        "action": "PRESERVE_CAPITAL",
        "note": ("Descriptive values are provisional and sourced from "
                 "unverified staging/interactive-upload tables. No verified "
                 "session calendar or source receipts are connected; no "
                 "certified market-health score or production recommendation "
                 "is published."),
    }
