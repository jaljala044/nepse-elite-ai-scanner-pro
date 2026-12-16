"""Agent7 short-term candle reader — Agent3 backtest research handoff.

Thin typed wrapper over ``agent7_candle_runtime.report``. Same immutable
generation pins, same fail-closed gates, same research-only semantics.

Contract for consumers (Agent3 swing/positional research):
- ``session_candles`` returns the runtime report for ONE session.
- ``candle_window`` reads a list of sessions; every partition keeps its
  own status — UNAVAILABLE partitions are reported, never zero-filled,
  never merged across dates or sources.
- open/close are first/last EXECUTED transaction prices, not official
  exchange prints. No execution-price, fill or slippage assumptions may
  be derived for backtest fills; consumers must apply their own
  execution model on top of observed buckets.
- ``ambiguous_ties`` buckets are already withheld from ``rows``; the
  counts ``observed_buckets``/``withheld_ambiguous_buckets`` are
  preserved so consumers can render gaps honestly.
- 1m is unsupported and returns ``unsupported_interval``.
- Everything returned is ``research_only``/``certified=False``/
  ``admitted_records=0``. No production signal or BUY path may consume
  these candles.
"""
from __future__ import annotations

from . import agent7_candle_runtime as _rt

SUPPORTED_INTERVALS = ("5m", "15m", "30m", "60m", "SESSION")
UNSUPPORTED_INTERVALS = ("1m",)


def session_candles(symbol, security_id, session_date=_rt.DEFAULT_DATE,
                    interval="5m", source="yonepse_tail"):
    """Single-session candle report. Identical gates to the runtime."""
    return _rt.report(symbol, str(security_id), session_date, interval, source)


def candle_window(symbol, security_id, session_dates, interval="SESSION",
                  source="yonepse_tail"):
    """Read candles across sessions without fabricating continuity.

    Each session is resolved independently against the pinned manifest;
    sessions absent from the generation return ``UNAVAILABLE`` with
    ``session_source_not_in_manifest`` — the window never invents
    buckets for missing dates.
    """
    sessions = []
    for d in session_dates:
        r = _rt.report(symbol, str(security_id), d, interval, source)
        sessions.append({
            "session_date": d,
            "status": r["status"],
            "reasons": r["reasons"],
            "rows": r["rows"],
            "observed_buckets": r.get("observed_buckets"),
            "withheld_ambiguous_buckets": r.get("withheld_ambiguous_buckets"),
            "candle_sha256": r.get("candle_sha256"),
            "source_payload_sha256": r.get("source_payload_sha256"),
        })
    return {
        "symbol": symbol,
        "security_id": str(security_id),
        "interval": interval,
        "source": source,
        "supported_intervals": list(SUPPORTED_INTERVALS),
        "unsupported_intervals": list(UNSUPPORTED_INTERVALS),
        "sessions": sessions,
        "research_only": True,
        "certified": False,
        "production_promotion_allowed": False,
        "admitted_records": 0,
        "note": ("Observed executed-price candles only; no official OC, "
                 "no inferred buckets, no execution assumptions."),
    }
