"""Small persistent DuckDB store for validated API OHLCV imports.

The research warehouse remains source-separated. This database only backs the
interactive API's validated CSV upload/history endpoints; it is not canonical
market data and does not certify source rights or trading-session completeness.
"""
from __future__ import annotations

import os
import re
import fcntl
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import duckdb
from app.quarantine_guard import ledger_blocked, quarantine_gap_symbols, runtime_quarantine_keys

DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "nepse-api.duckdb"


def database_path() -> Path:
    return Path(os.getenv("NEPSE_API_DATABASE", str(DEFAULT_DB))).expanduser()


def connect():
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path))
    con.execute("""
        CREATE TABLE IF NOT EXISTS ingestion_batches (
            batch_id VARCHAR PRIMARY KEY,
            source_label VARCHAR NOT NULL,
            captured_at TIMESTAMPTZ NOT NULL,
            rows_accepted BIGINT NOT NULL,
            symbols VARCHAR NOT NULL,
            latest_session DATE
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS daily_ohlcv (
            symbol VARCHAR NOT NULL,
            trading_date DATE NOT NULL,
            open DOUBLE NOT NULL,
            high DOUBLE NOT NULL,
            low DOUBLE NOT NULL,
            close DOUBLE NOT NULL,
            volume BIGINT NOT NULL,
            first_batch_id VARCHAR NOT NULL,
            PRIMARY KEY (symbol, trading_date)
        )
    """)
    return con


def load_state() -> tuple[dict[str, list[dict]], list[dict]]:
    keys = runtime_quarantine_keys()
    con = connect()
    try:
        bars = con.execute("""
            SELECT symbol, trading_date, open, high, low, close, volume
            FROM daily_ohlcv ORDER BY symbol, trading_date
        """).fetchall()
        imports = con.execute("""
            SELECT source_label, rows_accepted, symbols, latest_session, captured_at
            FROM ingestion_batches ORDER BY captured_at
        """).fetchall()
    finally:
        con.close()
    data: dict[str, list[dict]] = {}
    blocked_symbols = {symbol.strip().upper() for symbol, d, *_ in bars
                       if ledger_blocked({"date": d}, keys, symbol)}
    blocked_symbols.update(quarantine_gap_symbols(((symbol, d) for symbol, d, *_ in bars), keys))
    for symbol, d, o, h, l, c, v in bars:
        if symbol.strip().upper() in blocked_symbols:
            continue
        data.setdefault(symbol, []).append({
            "date": d, "open": o, "high": h, "low": l, "close": c, "volume": v
        })
    history = [{
        "source": source, "rows_accepted": count,
        "symbols": symbols.split(",") if symbols else [],
        "latest_session": str(latest or ""),
        "captured_at": captured.isoformat()
    } for source, count, symbols, latest, captured in imports]
    return data, history


@contextmanager
def _database_write_lock():
    """Serialize all writers across processes using a stable sidecar inode."""
    lock_path = database_path().with_suffix(database_path().suffix + ".write.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def persist_import(source: str, parsed: dict[str, list[dict]]) -> dict:
    if source.startswith("reviewed-release:"):
        raise ValueError("Reserved release source label")
    return _persist_import(source, parsed)


def persist_reviewed_release(source: str, parsed: dict[str, list[dict]]) -> dict:
    if not re.fullmatch(r"reviewed-release:[0-9a-f]{64}", source) or not any(parsed.values()):
        raise ValueError("Invalid reviewed release identity or empty payload")
    return _persist_import(source, parsed, release=True)


def _persist_import(source: str, parsed: dict[str, list[dict]], *, release=False) -> dict:
    keys = runtime_quarantine_keys(required=release)
    if any(
        str(row.get("row_status", row.get("status", row.get("disposition", "")))).strip().lower().startswith("quarantin")
        or bool(row.get("quarantined") or row.get("quarantine_reasons"))
        or not row.get("date")
        or ledger_blocked(row, keys, symbol)
        for symbol, values in parsed.items() for row in values
    ):
        raise ValueError("Quarantined or incomplete OHLCV input")
    rows = [(symbol, row["date"], row["open"], row["high"], row["low"],
             row["close"], row["volume"])
            for symbol, values in parsed.items() for row in values]
    if release and not rows:
        raise ValueError("Empty reviewed release")
    batch_id = "release:" + source.split(":", 1)[1] if release else str(uuid4())
    captured = datetime.now(timezone.utc)
    symbols = sorted(parsed)
    latest = max((row["date"] for _, values in parsed.items() for row in values), default=None)
    with _database_write_lock():
        con = connect()
        try:
            con.execute("BEGIN TRANSACTION")
            for symbol, d, o, h, l, c, volume in rows:
                existing = con.execute(
                    "SELECT open, high, low, close, volume FROM daily_ohlcv WHERE symbol=? AND trading_date=?",
                    [symbol, d]).fetchone()
                if existing is not None and tuple(existing) != (o, h, l, c, volume):
                    raise ValueError(f"Conflicting persisted row for {symbol} on {d}")
            if release:
                existing_dates = con.execute("SELECT symbol, trading_date FROM daily_ohlcv").fetchall()
                merged_dates = existing_dates + [(symbol, d) for symbol, d, *_ in rows]
                if quarantine_gap_symbols(merged_dates, keys).intersection(symbols):
                    raise ValueError("Release crosses quarantined history span")
                prior = con.execute(
                    "SELECT source_label, rows_accepted, symbols, latest_session FROM ingestion_batches WHERE batch_id=?",
                    [batch_id]).fetchone()
                if prior is not None:
                    if prior != (source, len(rows), ",".join(symbols), latest):
                        raise ValueError("Release replay metadata mismatch")
                    for symbol, d, o, h, l, c, volume in rows:
                        actual = con.execute(
                            "SELECT open, high, low, close, volume FROM daily_ohlcv WHERE symbol=? AND trading_date=?",
                            [symbol, d]).fetchone()
                        if actual != (o, h, l, c, volume):
                            raise ValueError("Release replay readback mismatch")
                    con.execute("COMMIT")
                    return {"batch_id": batch_id, "rows_accepted": len(rows),
                            "symbols": symbols, "latest_session": str(latest or "")}
                legacy = con.execute(
                    "SELECT batch_id, rows_accepted, symbols, latest_session FROM ingestion_batches WHERE source_label=? AND batch_id<>?",
                    [source, batch_id]).fetchone()
                if legacy is not None:
                    old_id, old_count, old_symbols, old_latest = legacy
                    old_rows = con.execute(
                        "SELECT symbol, trading_date, open, high, low, close, volume FROM daily_ohlcv WHERE first_batch_id=? ORDER BY symbol, trading_date",
                        [old_id]).fetchall()
                    expected_rows = sorted(rows, key=lambda row: (row[0], row[1]))
                    if (old_count != len(rows) or old_symbols != ",".join(symbols)
                            or old_latest != latest or old_rows != expected_rows):
                        raise ValueError("Legacy release batch differs from manifest; manual evidence reconciliation required")
                    con.execute("UPDATE daily_ohlcv SET first_batch_id=? WHERE first_batch_id=?", [batch_id, old_id])
                    con.execute("UPDATE ingestion_batches SET batch_id=? WHERE batch_id=?", [batch_id, old_id])
                    con.execute("COMMIT")
                    return {"batch_id": batch_id, "rows_accepted": len(rows),
                            "symbols": symbols, "latest_session": str(latest or ""),
                            "legacy_batch_migrated": True}
            con.execute("INSERT INTO ingestion_batches VALUES (?, ?, ?, ?, ?, ?)",
                        [batch_id, source, captured, len(rows), ",".join(symbols), latest])
            for symbol, d, o, h, l, c, volume in rows:
                con.execute(
                    "INSERT INTO daily_ohlcv VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (symbol, trading_date) DO NOTHING",
                    [symbol, d, o, h, l, c, volume, batch_id])
            if release:
                for symbol, d, o, h, l, c, volume in rows:
                    actual = con.execute(
                        "SELECT open, high, low, close, volume FROM daily_ohlcv WHERE symbol=? AND trading_date=?",
                        [symbol, d]).fetchone()
                    if actual != (o, h, l, c, volume):
                        raise ValueError("Transactional release readback mismatch")
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise
        finally:
            con.close()
    return {"batch_id": batch_id, "rows_accepted": len(rows),
            "symbols": symbols, "latest_session": str(latest or "")}
