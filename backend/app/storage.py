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


def _ensure_generation_tables(con) -> None:
    """Idempotently create generation lifecycle and typed schema tables."""
    con.execute("""
        CREATE TABLE IF NOT EXISTS generation_imports (
        batch_id VARCHAR PRIMARY KEY,
        release_id VARCHAR NOT NULL,
        generation_id VARCHAR NOT NULL,
        records_count BIGINT NOT NULL,
        imported_at TIMESTAMPTZ NOT NULL,
        payload_hash VARCHAR NOT NULL,
        schema_version VARCHAR NOT NULL
        )
    """)

    con.execute("""
        CREATE TABLE IF NOT EXISTS gen_security_master (
        security_id VARCHAR NOT NULL,
        symbol VARCHAR NOT NULL,
        company_name VARCHAR NOT NULL,
        sector VARCHAR,
        instrument_type VARCHAR NOT NULL,
        listing_date DATE NOT NULL,
        delisting_date DATE,
        status VARCHAR NOT NULL,
        isin VARCHAR,
        generation_id VARCHAR NOT NULL,
        schema_version VARCHAR NOT NULL,
        source_provenance JSON NOT NULL,
        created_at_utc TIMESTAMPTZ NOT NULL,
        updated_at_utc TIMESTAMPTZ,
        PRIMARY KEY (security_id, generation_id)
        )
    """)

    con.execute("""
        CREATE TABLE IF NOT EXISTS gen_historical_ohlcv (
        security_id VARCHAR NOT NULL,
        trading_date DATE NOT NULL,
        open DECIMAL(38,9) NOT NULL,
        high DECIMAL(38,9) NOT NULL,
        low DECIMAL(38,9) NOT NULL,
        close DECIMAL(38,9) NOT NULL,
        volume BIGINT NOT NULL,
        adjusted_close DECIMAL(38,9),
        turnover DECIMAL(38,9),
        trades_count BIGINT,
        generation_id VARCHAR NOT NULL,
        schema_version VARCHAR NOT NULL,
        source_provenance JSON NOT NULL,
        created_at_utc TIMESTAMPTZ NOT NULL,
        eligibility_status VARCHAR NOT NULL,
        restriction_flags JSON,
        PRIMARY KEY (security_id, trading_date, generation_id)
        )
    """)

    con.execute("""
        CREATE TABLE IF NOT EXISTS gen_intraday_candles (
        security_id VARCHAR NOT NULL,
        candle_timestamp_utc TIMESTAMPTZ NOT NULL,
        interval_minutes VARCHAR NOT NULL,
        open DECIMAL(18,2) NOT NULL,
        high DECIMAL(18,2) NOT NULL,
        low DECIMAL(18,2) NOT NULL,
        close DECIMAL(18,2) NOT NULL,
        volume BIGINT NOT NULL,
        vwap DECIMAL(18,2),
        generation_id VARCHAR NOT NULL,
        schema_version VARCHAR NOT NULL,
        source_provenance JSON NOT NULL,
        created_at_utc TIMESTAMPTZ NOT NULL,
        eligibility_status VARCHAR NOT NULL,
        PRIMARY KEY (security_id, candle_timestamp_utc, interval_minutes, generation_id)
        )
    """)

    con.execute("""
        CREATE TABLE IF NOT EXISTS gen_broker_aggregates (
        security_id VARCHAR NOT NULL,
        broker_id VARCHAR NOT NULL,
        window_type VARCHAR NOT NULL,
        window_start_date DATE NOT NULL,
        window_end_date DATE NOT NULL,
        buy_quantity BIGINT NOT NULL,
        sell_quantity BIGINT NOT NULL,
        buy_amount DECIMAL(18,2) NOT NULL,
        sell_amount DECIMAL(18,2) NOT NULL,
        net_quantity BIGINT NOT NULL,
        net_amount DECIMAL(18,2) NOT NULL,
        transaction_count BIGINT NOT NULL,
        participation_ratio DECIMAL(5,4) NOT NULL,
        average_buy_price DECIMAL(18,2),
        average_sell_price DECIMAL(18,2),
        generation_id VARCHAR NOT NULL,
        schema_version VARCHAR NOT NULL,
        source_provenance JSON NOT NULL,
        created_at_utc TIMESTAMPTZ NOT NULL,
        eligibility_status VARCHAR NOT NULL,
        PRIMARY KEY (security_id, broker_id, window_type, window_end_date, generation_id)
        )
    """)

    con.execute("""
        CREATE TABLE IF NOT EXISTS gen_sector_index (
        entity_type VARCHAR NOT NULL,
        entity_id VARCHAR NOT NULL,
        entity_name VARCHAR NOT NULL,
        trading_date DATE NOT NULL,
        value DECIMAL(18,2) NOT NULL,
        previous_close DECIMAL(18,2),
        change DECIMAL(18,2),
        change_percent DECIMAL(8,2),
        open DECIMAL(18,2),
        high DECIMAL(18,2),
        low DECIMAL(18,2),
        close DECIMAL(18,2),
        volume BIGINT,
        turnover DECIMAL(18,2),
        generation_id VARCHAR NOT NULL,
        schema_version VARCHAR NOT NULL,
        source_provenance JSON NOT NULL,
        created_at_utc TIMESTAMPTZ NOT NULL,
        as_of_timestamp_utc TIMESTAMPTZ,
        PRIMARY KEY (entity_type, entity_id, trading_date, generation_id)
        )
    """)

    con.execute("""
        CREATE TABLE IF NOT EXISTS gen_corporate_actions (
        security_id VARCHAR NOT NULL,
        action_type VARCHAR NOT NULL,
        ex_date DATE NOT NULL,
        record_date DATE,
        pay_date DATE,
        status VARCHAR NOT NULL,
        ratio_numerator BIGINT,
        ratio_denominator BIGINT,
        amount_per_share DECIMAL(18,2),
        clearance_status VARCHAR NOT NULL,
        clearance_evidence_id VARCHAR,
        generation_id VARCHAR NOT NULL,
        schema_version VARCHAR NOT NULL,
        source_provenance JSON NOT NULL,
        created_at_utc TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (security_id, action_type, ex_date, generation_id)
        )
    """)

    con.execute("""
        CREATE TABLE IF NOT EXISTS gen_turnover_extensions (
        security_id VARCHAR NOT NULL,
        trading_date DATE NOT NULL,
        turnover_amount DECIMAL(18,2) NOT NULL,
        turnover_volume BIGINT NOT NULL,
        trade_count BIGINT NOT NULL,
        average_price DECIMAL(18,2) NOT NULL,
        price_impact DECIMAL(8,2),
        bid_ask_spread DECIMAL(18,2),
        market_cap DECIMAL(18,2),
        generation_id VARCHAR NOT NULL,
        schema_version VARCHAR NOT NULL,
        source_provenance JSON NOT NULL,
        created_at_utc TIMESTAMPTZ NOT NULL,
        eligibility_status VARCHAR NOT NULL,
        PRIMARY KEY (security_id, trading_date, generation_id)
        )
    """)

    con.execute("""
        CREATE TABLE IF NOT EXISTS gen_certification (
        record_id VARCHAR PRIMARY KEY,
        entity_type VARCHAR NOT NULL,
        entity_id VARCHAR NOT NULL,
        certification_status VARCHAR NOT NULL,
        eligibility_status VARCHAR NOT NULL,
        restriction_flags JSON,
        certification_dimensions JSON,
        decision_cutoff_utc TIMESTAMPTZ NOT NULL,
        reviewer VARCHAR,
        generation_id VARCHAR NOT NULL,
        schema_version VARCHAR NOT NULL,
        source_provenance JSON NOT NULL,
        created_at_utc TIMESTAMPTZ NOT NULL,
        admitted_records BIGINT NOT NULL DEFAULT 0
        )
    """)
    # Backward-compatible migration for generation databases created
    # before the activation cutoff was persisted.
    con.execute("ALTER TABLE generation_state "
                "ADD COLUMN IF NOT EXISTS decision_cutoff_utc TIMESTAMPTZ")


def _typed_generation_readback(con, *, release_id: str,
                               generation_id: str, bundle_id: str,
                               dataset_sha256: str, batch_id: str,
                               payload_hash: str, bars: list) -> dict:
    """Read every persisted OHLCV row and bundle binding back from DuckDB.

    The source dataset digest is independently authenticated upstream by the
    signed canonical-history consumer. Here it must match each persisted
    provenance record; it is NOT mislabeled as a hash of typed DuckDB bytes.
    The additional rows SHA-256 covers the actual typed readback values.
    Failures raise before COMMIT on new imports (transaction rolls back), and
    reject idempotent re-imports when previously stored rows were tampered.
    """
    from decimal import Decimal, InvalidOperation
    import hashlib
    import json

    audit = con.execute("""
        SELECT batch_id, release_id, generation_id, records_count, payload_hash
        FROM generation_imports WHERE generation_id = ?
    """, [generation_id]).fetchall()
    if (len(audit) != 1 or
            tuple(audit[0]) != (batch_id, release_id, generation_id,
                                len(bars), payload_hash)):
        raise ValueError("generation_import_audit_readback_mismatch")

    rows = con.execute("""
        SELECT security_id, trading_date, open, high, low, close, volume,
               source_provenance, eligibility_status
        FROM gen_historical_ohlcv WHERE generation_id = ?
        ORDER BY security_id, trading_date
    """, [generation_id]).fetchall()
    if len(rows) != len(bars):
        raise ValueError("generation_typed_readback_count_mismatch")

    expected = {}
    for bar in bars:
        sid = str(bar.get("security_id") or "").strip()
        symbol = str(bar.get("symbol") or "").strip().upper()
        security_id = f"NEPSE:{symbol}:{sid}" if sid else f"NEPSE:{symbol}"
        key = (security_id, str(bar["date"])[:10])
        if key in expected:
            raise ValueError("generation_duplicate_verified_bar")
        try:
            values = tuple(Decimal(str(bar[field])) for field in
                           ("open", "high", "low", "close"))
            if any(not v.is_finite() for v in values):
                raise ValueError("generation_non_finite_bar")
        except (InvalidOperation, TypeError) as exc:
            raise ValueError("generation_invalid_numeric_bar") from exc
        expected[key] = (values, int(bar["volume"]),
                         sid or None, bar.get("evidence_id"),
                         bar.get("available_at"))

    serialized = []
    for security_id, trading_date, o, h, l, close, volume, raw, status in rows:
        key = (str(security_id), str(trading_date)[:10])
        if key not in expected:
            raise ValueError("generation_unexpected_typed_row")
        values, expected_volume, sid, evidence_id, available_at = expected.pop(key)
        persisted_values = tuple(Decimal(str(v)) for v in (o, h, l, close))
        if (persisted_values != values or int(volume) != expected_volume
                or status != "ELIGIBLE"):
            raise ValueError("generation_typed_readback_value_mismatch")
        try:
            provenance = json.loads(raw) if isinstance(raw, str) else raw
        except (ValueError, TypeError) as exc:
            raise ValueError("generation_invalid_typed_provenance") from exc
        if (not isinstance(provenance, dict)
                or provenance.get("source_id") != "canonical_release_bundle"
                or provenance.get("bundle_id") != bundle_id
                or provenance.get("dataset_sha256") != dataset_sha256
                or provenance.get("producer_security_id") != sid
                or provenance.get("evidence_id") != evidence_id
                or provenance.get("available_at") != available_at):
            raise ValueError("generation_typed_readback_provenance_mismatch")
        serialized.append({
            "security_id": key[0], "trading_date": key[1],
            "open": str(persisted_values[0]),
            "high": str(persisted_values[1]),
            "low": str(persisted_values[2]),
            "close": str(persisted_values[3]),
            "volume": int(volume),
        })
    if expected:
        raise ValueError("generation_missing_typed_rows")
    rows_sha256 = hashlib.sha256(json.dumps(
        serialized, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {
        "typed_readback_verified": True,
        "readback_release_id": release_id,
        "readback_generation_id": generation_id,
        "readback_bundle_id": bundle_id,
        "readback_count": len(rows),
        "readback_payload_sha256": dataset_sha256,
        "readback_rows_sha256": rows_sha256,
    }


def persist_generation(result: dict) -> dict:
    """Persist a LOADED certified-bars result into typed generation tables.

    ``result`` is the output of
    ``canonical_history_consumer.load_certified_ohlcv_bars`` with
    ``status == "LOADED"``. Verified bars are written to
    ``gen_historical_ohlcv`` keyed by ``(security_id, trading_date,
    generation_id)`` inside a single transaction. Re-importing the same
    generation with an identical payload is idempotent; a different
    payload for an already-imported generation is rejected.
    """
    from .database import connect
    import hashlib
    import json
    from datetime import datetime, timezone

    bars = result.get("bars") if result.get("status") == "LOADED" else []
    verdict = result.get("verdict") or {}
    release_id = verdict.get("release_id") or result.get("release_id") or "unknown"
    generation_id = verdict.get("generation_id") or result.get("generation_id") or "unknown"
    bundle_id = result.get("bundle_id") or verdict.get("bundle_id")
    dataset_sha256 = result.get("dataset_sha256")
    now = datetime.now(timezone.utc)
    payload_hash = hashlib.sha256(
        json.dumps(bars, sort_keys=True).encode()).hexdigest()

    con = connect()
    try:
        _ensure_generation_tables(con)
        # Preserve the empty-schema audit contract on rejected imports.
        if result.get("status") != "LOADED":
            return {"status": "rejected",
                    "reasons": result.get("reasons") or ["not_loaded"]}
        if (not isinstance(bundle_id, str) or not bundle_id.strip()
                or not isinstance(dataset_sha256, str)
                or len(dataset_sha256) != 64
                or any(ch not in "0123456789abcdef" for ch in dataset_sha256)):
            return {"status": "rejected",
                    "reasons": ["generation_source_identity_missing_or_invalid"]}

        # Idempotence: same generation + same payload -> no-op; different
        # payload for an imported generation -> reject (fail closed).
        prior = con.execute("""
            SELECT batch_id, payload_hash FROM generation_imports
            WHERE generation_id = ? LIMIT 1
        """, [generation_id]).fetchone()
        if prior is not None:
            if prior[1] == payload_hash:
                try:
                    receipt = _typed_generation_readback(
                        con, release_id=release_id, generation_id=generation_id,
                        bundle_id=bundle_id, dataset_sha256=dataset_sha256,
                        batch_id=prior[0], payload_hash=payload_hash, bars=bars)
                except (ValueError, TypeError):
                    return {"status": "rejected",
                            "reasons": ["generation_typed_readback_mismatch"]}
                return {"status": "already_imported", "idempotent": True,
                        "batch_id": prior[0], "release_id": release_id,
                        "generation_id": generation_id, "bundle_id": bundle_id,
                        "records_count": len(bars),
                        "quarantined_rows": int(result.get("quarantined_rows") or 0),
                        **receipt}
            return {"status": "rejected",
                    "reasons": ["generation_payload_conflict"]}

        batch_id = (f"gen_{release_id}_{generation_id}_"
                    f"{now.isoformat()}")

        con.execute("BEGIN TRANSACTION")
        try:
            con.execute("""
                INSERT INTO generation_imports (batch_id, release_id,
                    generation_id, records_count, imported_at,
                    payload_hash, schema_version)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, [batch_id, release_id, generation_id, len(bars), now,
                  payload_hash, "1.0.0"])

            provenance_base = {
                "source_id": "canonical_release_bundle",
                "bundle_id": bundle_id,
                "dataset_sha256": dataset_sha256,
                "retrieved_at_utc": now.isoformat(),
            }
            inserted = 0
            for b in bars:
                sid = str(b.get("security_id") or "").strip()
                sym = str(b.get("symbol") or "").strip().upper()
                security_id = (f"NEPSE:{sym}:{sid}" if sid
                               else f"NEPSE:{sym}")
                provenance = dict(provenance_base)
                provenance["producer_security_id"] = sid or None
                provenance["evidence_id"] = b.get("evidence_id")
                provenance["available_at"] = b.get("available_at")
                cur = con.execute("""
                    INSERT INTO gen_historical_ohlcv (
                        security_id, trading_date, open, high, low, close,
                        volume, generation_id, schema_version,
                        source_provenance, created_at_utc,
                        eligibility_status, restriction_flags)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (security_id, trading_date, generation_id)
                    DO NOTHING
                """, [security_id, b["date"], b["open"], b["high"],
                      b["low"], b["close"], int(b["volume"]),
                      generation_id, "1.0.0",
                      json.dumps(provenance, sort_keys=True), now,
                      "ELIGIBLE", json.dumps([])])
                inserted += cur.rowcount if cur.rowcount else 0

            # Import audit record (admitted_records stays 0: research only)
            con.execute("""
                INSERT INTO gen_certification (record_id, entity_type,
                    entity_id, certification_status, eligibility_status,
                    restriction_flags, certification_dimensions,
                    decision_cutoff_utc, reviewer, generation_id,
                    schema_version, source_provenance, created_at_utc,
                    admitted_records)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (record_id) DO NOTHING
            """, [
                f"audit_{batch_id}", "GENERATION", generation_id,
                "ADMITTED_FOR_RESEARCH", "RESEARCH_ONLY",
                json.dumps([]), json.dumps({}), now, None,
                generation_id, "1.0.0",
                json.dumps({"source_id": "canonical_history_consumer",
                            "bundle_id": bundle_id,
                            "dataset_sha256": dataset_sha256,
                            "retrieved_at_utc": now.isoformat()}),
                now, 0])

            # Register lifecycle state so status/activation can see it
            con.execute("""
                INSERT INTO generation_state (generation_id, release_id,
                    status, symbol_count, record_count, created_at)
                VALUES (?, ?, 'imported', ?, ?, ?)
                ON CONFLICT (generation_id) DO NOTHING
            """, [generation_id, release_id,
                  len(result.get("symbols") or []), len(bars), now])

            # An insertion/count receipt is insufficient: select every typed
            # row back, compare values and authenticated bundle provenance,
            # and abort the transaction on any mismatch or decimal rounding.
            receipt = _typed_generation_readback(
                con, release_id=release_id, generation_id=generation_id,
                bundle_id=bundle_id, dataset_sha256=dataset_sha256,
                batch_id=batch_id, payload_hash=payload_hash, bars=bars)
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise

        return {"status": "imported", "batch_id": batch_id,
                "release_id": release_id, "generation_id": generation_id,
                "bundle_id": bundle_id, "records_count": len(bars),
                "rows_inserted": inserted,
                "symbols": len(result.get("symbols") or []),
                "quarantined_rows": result.get("quarantined_rows", 0),
                "result_label": "HISTORICAL_RESEARCH",
                "admitted_records": 0,
                "production_promotion_allowed": False, **receipt}
    finally:
        con.close()


def generation_summary() -> dict:
    """Return summary of generation imports and typed table counts."""
    from .database import connect
    con = connect()
    try:
        _ensure_generation_tables(con)
        # Check if generation_imports table exists
        table_exists = con.execute("""
            SELECT COUNT(*) FROM information_schema.tables
            WHERE table_name = 'generation_imports'
        """).fetchone()[0] > 0

        if table_exists:
            row = con.execute("""
                SELECT COUNT(*) as count, MAX(imported_at) as latest
                FROM generation_imports
            """).fetchone()
            generation_imports = row[0] if row else 0
            latest_import = row[1].isoformat() if row and row[1] else None
        else:
            generation_imports = 0
            latest_import = None

        # Count records in typed tables
        table_counts = {}
        for table in ["gen_security_master", "gen_historical_ohlcv", "gen_intraday_candles",
                      "gen_broker_aggregates", "gen_sector_index", "gen_corporate_actions",
                      "gen_turnover_extensions", "gen_certification"]:
            try:
                count = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                table_counts[table] = count
            except:
                table_counts[table] = 0

        # Generation lifecycle state
        gen_states = con.execute("""
            SELECT generation_id, status, activated_at, rolled_back_at
            FROM generation_state
            ORDER BY created_at DESC
            LIMIT 10
        """).fetchall()

        return {
            "generation_imports": generation_imports,
            "latest_import": latest_import,
            "typed_tables": table_counts,
            "generation_states": [
                {
                    "generation_id": g[0],
                    "status": g[1],
                    "activated_at": g[2].isoformat() if g[2] else None,
                    "rolled_back_at": g[3].isoformat() if g[3] else None,
                }
                for g in gen_states
            ],
        }
    finally:
        con.close()


# Generation-scoped research data (persistent in DuckDB, loaded on demand)
# GENERATION_DATA is now a cache; source of truth is gen_historical_ohlcv table
GENERATION_DATA = {}  # generation_id -> {symbol -> [rows]} (cache)

# Thread-safe locks for concurrent generation operations
import threading
_GENERATION_LOCK = threading.Lock()
_GENERATION_ACTIVATION_LOCK = threading.Lock()


def _cutoff_instant(decision_cutoff):
    """Parse a timezone-aware decision cutoff and normalize it to UTC."""
    if decision_cutoff is None:
        return None, None
    try:
        from datetime import datetime, timezone
        dt = datetime.fromisoformat(
            str(decision_cutoff).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None, "invalid_decision_cutoff"
    if dt.tzinfo is None or dt.utcoffset() is None:
        return None, "decision_cutoff_naive"
    return dt.astimezone(timezone.utc), None


def _load_generation_from_db(generation_id: str,
                             cutoff_utc=None) -> dict:
    """Load generation data with persisted source-availability PIT filtering.

    Rows with missing/malformed availability or availability after the
    exact UTC cutoff are withheld. The session-date ceiling uses Nepal time.
    """
    from .database import connect
    import json
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo
    con = connect()
    try:
        rows = con.execute("""
            SELECT security_id, trading_date, open, high, low, close, volume,
                   source_provenance
            FROM gen_historical_ohlcv
            WHERE generation_id = ?
            ORDER BY security_id, trading_date
        """, [generation_id]).fetchall()

        withheld = 0
        parsed = {}
        npt_day = (cutoff_utc.astimezone(ZoneInfo("Asia/Kathmandu")).date()
                   if cutoff_utc is not None else None)
        for security_id, d, o, h, l, c, v, raw_provenance in rows:
            if cutoff_utc is not None:
                try:
                    provenance = (raw_provenance if isinstance(raw_provenance, dict)
                                  else json.loads(str(raw_provenance)))
                    available = datetime.fromisoformat(
                        str(provenance.get("available_at") or "")
                        .replace("Z", "+00:00"))
                    if available.tzinfo is None or available.utcoffset() is None:
                        raise ValueError("availability_timezone_required")
                    available = available.astimezone(timezone.utc)
                    if available > cutoff_utc or d > npt_day:
                        withheld += 1
                        continue
                except (TypeError, ValueError, json.JSONDecodeError, AttributeError):
                    withheld += 1
                    continue
            parts = str(security_id).split(":")
            if len(parts) >= 2 and parts[0].upper() == "NEPSE":
                symbol = parts[1].upper()
            elif ":" in str(security_id):
                symbol = parts[-1].upper()
            else:
                symbol = str(security_id).upper()
            parsed.setdefault(symbol, []).append({
                "date": d, "open": float(o), "high": float(h),
                "low": float(l), "close": float(c), "volume": int(v)
            })
        return {"data": parsed, "pit_withheld_rows": withheld}
    finally:
        con.close()


def activate_generation(release_id: str, generation_id: str,
                        decision_cutoff: str | None = None) -> dict:
    """Activate one release-bound generation with a persisted PIT instant."""
    from .database import connect
    from datetime import datetime, timezone

    cutoff_utc, cutoff_err = _cutoff_instant(decision_cutoff)
    if cutoff_err:
        return {"status": "blocked", "reason": cutoff_err,
                "release_id": release_id, "generation_id": generation_id}

    with _GENERATION_ACTIVATION_LOCK:
        con = connect()
        try:
            _ensure_generation_tables(con)
            count = con.execute("""
                SELECT COUNT(*) FROM gen_historical_ohlcv
                WHERE generation_id = ?
            """, [generation_id]).fetchone()[0]
            if count == 0:
                return {"status": "no_data", "release_id": release_id,
                        "generation_id": generation_id}
            stats = con.execute("""
                SELECT COUNT(DISTINCT security_id), COUNT(*)
                FROM gen_historical_ohlcv WHERE generation_id = ?
            """, [generation_id]).fetchone()

            # Prepare the exact cutoff-bound read before committing the active
            # state. A failed read leaves the prior active generation intact.
            try:
                loaded = _load_generation_from_db(
                    generation_id, cutoff_utc=cutoff_utc)
            except Exception as exc:
                return {"status": "blocked",
                        "reason": f"generation_readback_failed:{type(exc).__name__}",
                        "release_id": release_id,
                        "generation_id": generation_id}
            loaded_count = sum(len(rows) for rows in loaded["data"].values())
            if loaded_count == 0:
                return {"status": "blocked",
                        "reason": "no_rows_available_at_decision_cutoff",
                        "release_id": release_id,
                        "generation_id": generation_id}

            con.execute("BEGIN TRANSACTION")
            try:
                existing = con.execute("""
                    SELECT status, release_id, decision_cutoff_utc
                    FROM generation_state WHERE generation_id = ?
                """, [generation_id]).fetchone()
                if not existing:
                    con.execute("ROLLBACK")
                    return {"status": "blocked",
                            "reason": "generation_not_imported",
                            "release_id": release_id,
                            "generation_id": generation_id}
                if str(existing[1]) != str(release_id):
                    con.execute("ROLLBACK")
                    return {"status": "blocked",
                            "reason": "release_id_generation_mismatch",
                            "release_id": release_id,
                            "generation_id": generation_id}

                if existing and existing[0] == "activated":
                    stored_cutoff = existing[2]
                    same_cutoff = (
                        stored_cutoff is None and cutoff_utc is None
                        or stored_cutoff is not None and cutoff_utc is not None
                        and stored_cutoff.astimezone(timezone.utc) == cutoff_utc)
                    if not same_cutoff:
                        con.execute("ROLLBACK")
                        return {"status": "blocked",
                                "reason": "activation_cutoff_mismatch",
                                "release_id": release_id,
                                "generation_id": generation_id}
                    con.execute("COMMIT")
                    with _GENERATION_LOCK:
                        GENERATION_DATA[generation_id] = loaded["data"]
                    return {
                        "status": "already_activated",
                        "release_id": release_id,
                        "generation_id": generation_id,
                        "pit_withheld_rows": loaded.get("pit_withheld_rows", 0),
                        "idempotent": True,
                    }

                con.execute("""
                    UPDATE generation_state SET status = 'superseded'
                    WHERE status = 'activated' AND generation_id <> ?
                """, [generation_id])
                con.execute("""
                    INSERT INTO generation_state (
                        generation_id, release_id, status, activated_at,
                        symbol_count, record_count, created_at,
                        decision_cutoff_utc)
                    VALUES (?, ?, 'activated', ?, ?, ?, ?, ?)
                    ON CONFLICT (generation_id) DO UPDATE SET
                        release_id = EXCLUDED.release_id,
                        status = 'activated',
                        activated_at = EXCLUDED.activated_at,
                        symbol_count = EXCLUDED.symbol_count,
                        record_count = EXCLUDED.record_count,
                        decision_cutoff_utc = EXCLUDED.decision_cutoff_utc
                """, [generation_id, release_id, datetime.now(timezone.utc),
                      stats[0], stats[1], datetime.now(timezone.utc),
                      cutoff_utc])
                con.execute("COMMIT")
            except Exception:
                con.execute("ROLLBACK")
                raise

            with _GENERATION_LOCK:
                GENERATION_DATA[generation_id] = loaded["data"]
            return {
                "status": "activated",
                "release_id": release_id,
                "generation_id": generation_id,
                "symbols": stats[0],
                "records": stats[1],
                "pit_withheld_rows": loaded.get("pit_withheld_rows", 0),
                "research_only": True,
                "admitted_records": 0,
                "isolation": "generation_scoped",
                "persistent": True,
            }
        finally:
            con.close()


def rollback_generation(release_id: str, generation_id: str) -> dict:
    """Rollback a generation activation by marking it rolled back in generation_state.

    Only updates generation_state; never touches certified DATA or gen_historical_ohlcv.
    Preserves all preexisting records and generation data for audit.
    Thread-safe with generation lock.
    """
    from .database import connect
    from datetime import datetime, timezone

    # Acquire generation lock to prevent concurrent rollbacks
    with _GENERATION_LOCK:
        con = connect()
        try:
            _ensure_generation_tables(con)
            # Check if generation exists
            existing = con.execute("""
                SELECT status, release_id FROM generation_state
                WHERE generation_id = ?
            """, [generation_id]).fetchone()

            if not existing:
                return {
                    "status": "not_found",
                    "release_id": release_id,
                    "generation_id": generation_id,
                }
            if str(existing[1]) != str(release_id):
                return {"status": "blocked",
                        "reason": "release_id_generation_mismatch",
                        "release_id": release_id,
                        "generation_id": generation_id}

            if existing[0] == "rolled_back":
                return {
                    "status": "already_rolled_back",
                    "release_id": release_id,
                    "generation_id": generation_id,
                    "idempotent": True,
                }

            if existing[0] != "activated":
                return {"status": "not_active",
                        "reason": "generation_is_not_currently_activated",
                        "release_id": release_id,
                        "generation_id": generation_id}

            # Atomic: update generation_state
            con.execute("BEGIN TRANSACTION")
            try:
                con.execute("""
                    UPDATE generation_state
                    SET status = 'rolled_back', rolled_back_at = ?
                    WHERE generation_id = ? AND release_id = ?
                      AND status = 'activated'
                """, [datetime.now(timezone.utc), generation_id, release_id])
                con.execute("COMMIT")
            except Exception:
                con.execute("ROLLBACK")
                raise

            # Remove from cache
            if generation_id in GENERATION_DATA:
                del GENERATION_DATA[generation_id]

            return {
                "status": "rolled_back",
                "release_id": release_id,
                "generation_id": generation_id,
                "certified_data_preserved": True,
                "generation_data_preserved": True,
                "persistent": True,
            }
        finally:
            con.close()


def get_generation_data(generation_id: str, symbol: str | None = None) -> dict:
    """Get generation-scoped research data.

    Returns generation-isolated data for research consumers.
    Never merges with certified DATA. Loads from DuckDB if not in cache.
    Thread-safe with generation lock.
    """
    from .database import connect

    # Acquire generation lock for thread-safe cache access
    with _GENERATION_LOCK:
        # Check generation_state for activation status
        con = connect()
        try:
            _ensure_generation_tables(con)
            state = con.execute("""
                SELECT status, decision_cutoff_utc FROM generation_state
                WHERE generation_id = ?
            """, [generation_id]).fetchone()

            if not state:
                return {"status": "not_found", "generation_id": generation_id}

            if state[0] != "activated":
                return {
                    "status": "not_activated",
                    "generation_id": generation_id,
                    "state": state[0],
                }
        finally:
            con.close()

        # Load from cache or DB
        if generation_id not in GENERATION_DATA:
            GENERATION_DATA[generation_id] = _load_generation_from_db(
                generation_id, cutoff_utc=state[1])["data"]

        gen_data = GENERATION_DATA[generation_id]
        if symbol:
            symbol = symbol.upper()
            return {
                "status": "ok",
                "generation_id": generation_id,
                "symbol": symbol,
                "rows": gen_data.get(symbol, []),
                "research_only": True,
            }

        return {
            "status": "ok",
            "generation_id": generation_id,
            "symbols": list(gen_data.keys()),
            "record_count": sum(len(rows) for rows in gen_data.values()),
            "research_only": True,
        }
