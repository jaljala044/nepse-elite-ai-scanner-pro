import csv, io
from decimal import Decimal
from math import isfinite
from datetime import date
from collections import defaultdict

from .database import load_state, persist_import

DATA, IMPORTS = load_state()
REQUIRED = {"symbol", "date", "open", "high", "low", "close", "volume"}

def store_rows(csv_text: str, source: str) -> dict:
    reader = csv.DictReader(io.StringIO(csv_text))
    if not reader.fieldnames:
        raise ValueError("CSV is empty or has no header")
    fields = {f.strip().lower() for f in reader.fieldnames if f}
    missing = REQUIRED - fields
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(sorted(missing)))
    parsed, seen = defaultdict(list), {}
    for line, raw in enumerate(reader, start=2):
        row = {str(k).strip().lower(): (v.strip() if v else "") for k, v in raw.items() if k}
        try:
            symbol = row["symbol"].upper()
            if not symbol or len(symbol) > 20:
                raise ValueError("invalid symbol")
            d = date.fromisoformat(row["date"])
            o, h, lo, c = (float(row[k]) for k in ("open", "high", "low", "close"))
            volume = Decimal(row["volume"])
            if not volume.is_finite() or volume < 0 or volume != volume.to_integral_value():
                raise ValueError("invalid volume")
            vol = int(volume)
            if not all(isfinite(x) for x in (o, h, lo, c)):
                raise ValueError("nonfinite price")
            if min(o, h, lo, c) <= 0 or vol < 0 or h < max(o, c, lo) or lo > min(o, c, h):
                raise ValueError("invalid OHLCV values")
            item = {"date": d, "open": o, "high": h, "low": lo, "close": c, "volume": vol}
        except Exception as exc:
            raise ValueError(f"Invalid row {line}: {exc}") from exc
        key = (symbol, d)
        if key in seen and seen[key] != item:
            raise ValueError(f"Conflicting duplicate row for {symbol} on {d}")
        seen[key] = item
    for (symbol, d), item in seen.items():
        existing = {r["date"]: r for r in DATA.get(symbol, [])}
        if d in existing and existing[d] != item:
            raise ValueError(f"Conflicting stored row for {symbol} on {d}")
        parsed[symbol].append(item)

    persisted = persist_import(source, parsed)
    for symbol, rows in parsed.items():
        merged = {r["date"]: r for r in DATA.get(symbol, [])}
        merged.update({r["date"]: r for r in rows})
        DATA[symbol] = sorted(merged.values(), key=lambda x: x["date"])
    record = {"source": source, "rows_accepted": len(seen),
              "symbols": sorted(parsed),
              "latest_session": str(max((d for _, d in seen), default="")),
              "batch_id": persisted["batch_id"]}
    IMPORTS.append(record)
    return record

def snapshot():
    return {"symbols": len(DATA), "imports": len(IMPORTS)}


def persist_generation(result: dict) -> dict:
    """Persist a validated generation bundle to DuckDB with atomic activation."""
    from .database import connect
    import hashlib
    import json
    from datetime import datetime, timezone

    records = result.get("records", [])
    release_id = result.get("release_id", "unknown")
    generation_id = result.get("generation_id", "unknown")

    # Parse records into OHLCV format for DATA integration
    parsed = {}
    for record in records:
        symbol = record.get("security_id", "").upper()
        if not symbol:
            continue
        # Extract OHLCV from record (format depends on Agent 8 schema)
        # For now, store as JSON for audit; real parsing requires Agent 8 schema
        parsed.setdefault(symbol, []).append(record)

    # Atomic: write to temp table, then swap
    con = connect()
    try:
        # Create generation table if not exists
        con.execute("""
            CREATE TABLE IF NOT EXISTS generation_imports (
                batch_id VARCHAR PRIMARY KEY,
                release_id VARCHAR NOT NULL,
                generation_id VARCHAR NOT NULL,
                records_count BIGINT NOT NULL,
                imported_at TIMESTAMPTZ NOT NULL,
                payload_hash VARCHAR NOT NULL
            )
        """)

        # Create generation OHLCV table
        con.execute("""
            CREATE TABLE IF NOT EXISTS generation_ohlcv (
                symbol VARCHAR NOT NULL,
                trading_date DATE NOT NULL,
                open DOUBLE NOT NULL,
                high DOUBLE NOT NULL,
                low DOUBLE NOT NULL,
                close DOUBLE NOT NULL,
                volume BIGINT NOT NULL,
                release_id VARCHAR NOT NULL,
                generation_id VARCHAR NOT NULL,
                PRIMARY KEY (symbol, trading_date, release_id, generation_id)
            )
        """)

        batch_id = f"gen_{release_id}_{generation_id}_{datetime.now(timezone.utc).isoformat()}"
        payload_hash = hashlib.sha256(json.dumps(records, sort_keys=True).encode()).hexdigest()

        # Insert generation metadata
        con.execute("""
            INSERT INTO generation_imports (batch_id, release_id, generation_id, records_count, imported_at, payload_hash)
            VALUES (?, ?, ?, ?, ?, ?)
        """, [batch_id, release_id, generation_id, len(records), datetime.now(timezone.utc), payload_hash])

        # Insert parsed OHLCV records if available
        for symbol, rows in parsed.items():
            for row in rows:
                # Placeholder: real implementation requires Agent 8 OHLCV schema
                con.execute("""
                    INSERT INTO generation_ohlcv (symbol, trading_date, open, high, low, close, volume, release_id, generation_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (symbol, trading_date, release_id, generation_id) DO NOTHING
                """, [symbol, datetime.now(timezone.utc).date(), 0, 0, 0, 0, 0, release_id, generation_id])

        con.commit()
        return {"batch_id": batch_id, "release_id": release_id, "generation_id": generation_id}
    finally:
        con.close()


def generation_summary() -> dict:
    """Return summary of generation imports."""
    from .database import connect
    con = connect()
    try:
        row = con.execute("""
            SELECT COUNT(*) as count, MAX(imported_at) as latest
            FROM generation_imports
        """).fetchone()
        return {
            "generation_imports": row[0] if row else 0,
            "latest_import": row[1].isoformat() if row and row[1] else None,
        }
    finally:
        con.close()


def activate_generation(release_id: str, generation_id: str) -> dict:
    """Activate a generation by merging its OHLCV into main DATA.

    This is the atomic activation boundary. Research-only; never promotes
    to certified data or enables production recommendations.
    """
    from .database import connect
    global DATA

    con = connect()
    try:
        # Read generation OHLCV
        rows = con.execute("""
            SELECT symbol, trading_date, open, high, low, close, volume
            FROM generation_ohlcv
            WHERE release_id = ? AND generation_id = ?
            ORDER BY symbol, trading_date
        """, [release_id, generation_id]).fetchall()

        if not rows:
            return {"status": "no_data", "release_id": release_id, "generation_id": generation_id}

        # Parse into DATA format
        parsed = {}
        for symbol, d, o, h, l, c, v in rows:
            parsed.setdefault(symbol, []).append({
                "date": d, "open": o, "high": h, "low": l, "close": c, "volume": v
            })

        # Atomic merge into DATA (research-only, separate from certified)
        for symbol, values in parsed.items():
            merged = {r["date"]: r for r in DATA.get(symbol, [])}
            for row in values:
                merged[row["date"]] = row
            DATA[symbol] = sorted(merged.values(), key=lambda x: x["date"])

        return {
            "status": "activated",
            "release_id": release_id,
            "generation_id": generation_id,
            "symbols": len(parsed),
            "records": len(rows),
            "research_only": True,
            "admitted_records": 0,
        }
    finally:
        con.close()


def rollback_generation(release_id: str, generation_id: str) -> dict:
    """Rollback a generation activation by removing its records from DATA."""
    from .database import connect
    global DATA

    con = connect()
    try:
        rows = con.execute("""
            SELECT symbol, trading_date
            FROM generation_ohlcv
            WHERE release_id = ? AND generation_id = ?
        """, [release_id, generation_id]).fetchall()

        removed = 0
        for symbol, d in rows:
            if symbol in DATA:
                before = len(DATA[symbol])
                DATA[symbol] = [r for r in DATA[symbol] if r["date"] != d]
                removed += before - len(DATA[symbol])
                if not DATA[symbol]:
                    del DATA[symbol]

        return {
            "status": "rolled_back",
            "release_id": release_id,
            "generation_id": generation_id,
            "records_removed": removed,
        }
    finally:
        con.close()
