"""Ticker-reuse identity boundaries for OHLCV attribution.

Some NEPSE tickers were reassigned to a new security while history APIs
retained the predecessor security's bars under the same symbol (NIMB is
the confirmed case, P137 master-data evidence). Bars dated before the
successor's verified trading start are predecessor-security
contamination: they must not be attributed to the successor security_id,
must not feed successor indicators/returns/backtests, and must be
preserved — not deleted — under predecessor attribution where the
predecessor identity is supported.

This module loads `data/reference/nepse_ticker_reuse_boundaries.json`
and classifies (symbol, session_date) pairs. Consumers fail closed:
contaminated rows are quarantined, never silently admitted.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_REGISTRY = ROOT / "data/reference/nepse_ticker_reuse_boundaries.json"

CONTAMINATION = "PREDECESSOR_SECURITY_CONTAMINATION"
TRANSITION_GAP = "IDENTITY_TRANSITION_GAP"
CLEAN = "SUCCESSOR_SECURITY"


def _iso(value, field: str) -> date:
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"ticker-reuse boundary {field} must be YYYY-MM-DD") from exc


def load_identity_boundaries(path: Path = DEFAULT_REGISTRY) -> list[dict]:
    """Load and validate the ticker-reuse boundary registry."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    records = payload.get("records")
    if not isinstance(records, list):
        raise ValueError("ticker-reuse registry requires a records list")
    out = []
    for rec in records:
        symbol = str(rec.get("symbol", "")).strip().upper()
        security_id = str(rec.get("security_id", "")).strip()
        successor_from = rec.get("successor_valid_from")
        if not symbol or not security_id or not successor_from:
            raise ValueError("ticker-reuse record requires symbol, security_id, successor_valid_from")
        predecessor_last = rec.get("predecessor_last_bar")
        out.append({
            "symbol": symbol,
            "security_id": security_id,
            "isin": rec.get("isin"),
            "successor_name": rec.get("successor_name"),
            "predecessor_name": rec.get("predecessor_name"),
            "successor_valid_from": successor_from,
            "predecessor_last_bar": predecessor_last,
            "contamination_window": rec.get("contamination_window") or {},
            "transition_window": rec.get("transition_window") or {},
            "evidence": rec.get("evidence") or {},
            "notes": rec.get("notes"),
        })
    return out


def classify_bar(symbol: str, session_date: str | date,
                 boundaries: list[dict]) -> dict | None:
    """Classify one (symbol, session) pair against reuse boundaries.

    Returns None when no boundary applies. Otherwise returns a dict with
    `status` in {PREDECESSOR_SECURITY_CONTAMINATION, IDENTITY_TRANSITION_GAP,
    SUCCESSOR_SECURITY} plus the matching record.
    """
    sym = str(symbol).strip().upper()
    day = session_date if isinstance(session_date, date) else _iso(session_date, "session_date")
    for rec in boundaries:
        if rec["symbol"] != sym:
            continue
        successor_from = _iso(rec["successor_valid_from"], "successor_valid_from")
        if day >= successor_from:
            return {"status": CLEAN, "record": rec,
                    "security_id": rec["security_id"]}
        predecessor_last = rec.get("predecessor_last_bar")
        if predecessor_last:
            last = _iso(predecessor_last, "predecessor_last_bar")
            if day <= last:
                return {"status": CONTAMINATION, "record": rec,
                        "security_id": rec["security_id"],
                        "predecessor_name": rec.get("predecessor_name")}
            return {"status": TRANSITION_GAP, "record": rec,
                    "security_id": rec["security_id"]}
        # No predecessor boundary recorded: everything before successor
        # start is contamination by default (fail closed).
        return {"status": CONTAMINATION, "record": rec,
                "security_id": rec["security_id"],
                "predecessor_name": rec.get("predecessor_name")}
    return None


def is_contaminated(symbol: str, session_date: str | date,
                    boundaries: list[dict]) -> bool:
    result = classify_bar(symbol, session_date, boundaries)
    return result is not None and result["status"] == CONTAMINATION
