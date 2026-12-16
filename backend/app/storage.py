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
              "captured_at": persisted["captured_at"],
              "batch_id": persisted["batch_id"]}
    IMPORTS.append(record)
    return record

def snapshot():
    return {"symbols": len(DATA), "imports": len(IMPORTS)}


def _ensure_generation_tables(con) -> None:
    """Idempotently create generation lifecycle and typed schema tables."""
    # Separate atomic activation receipt avoids fabricating a cutoff for
    # legacy activated generations whose in-memory PIT boundary was lost.
    con.execute("""
        CREATE TABLE IF NOT EXISTS gen_activation_cutoff (
            generation_id VARCHAR PRIMARY KEY,
            release_id VARCHAR NOT NULL,
            decision_cutoff_utc TIMESTAMPTZ,
            activated_at_utc TIMESTAMPTZ NOT NULL
        )
    """)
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
        CREATE TABLE IF NOT EXISTS gen_import_verification (
        generation_id VARCHAR PRIMARY KEY,
        release_id VARCHAR NOT NULL,
        bundle_id VARCHAR NOT NULL,
        source_dataset_sha256 VARCHAR NOT NULL,
        typed_rows_sha256 VARCHAR NOT NULL,
        records_count BIGINT NOT NULL,
        verified_at TIMESTAMPTZ NOT NULL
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
        open DECIMAL(18,2) NOT NULL,
        high DECIMAL(18,2) NOT NULL,
        low DECIMAL(18,2) NOT NULL,
        close DECIMAL(18,2) NOT NULL,
        volume BIGINT NOT NULL,
        adjusted_close DECIMAL(18,2),
        turnover DECIMAL(18,2),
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


def _verified_typed_rows(con, generation_id: str, bundle_id: str,
                         source_digest: str, expected=None) -> tuple[int, str]:
    """Bounded-memory, ordered digest over actual DuckDB typed rows.

    Provenance, eligibility and restriction flags are rechecked on every
    invocation. The digest authenticates the *typed database representation*;
    it is independent of the separately authenticated source dataset SHA-256.
    """
    import hashlib
    import json
    from datetime import timezone

    digest = hashlib.sha256()
    count = 0
    missing = object()
    cursor = con.execute("""
        SELECT security_id, trading_date, open, high, low, close, volume,
               adjusted_close, turnover, trades_count, schema_version,
               created_at_utc, source_provenance, eligibility_status,
               restriction_flags
        FROM gen_historical_ohlcv WHERE generation_id = ?
        ORDER BY security_id, trading_date
    """, [generation_id])
    while True:
        chunk = cursor.fetchmany(1024)
        if not chunk:
            break
        for (sid, day, o, h, low, close, volume, adj_close, turnover,
             trades_count, schema_version, created_at, raw, eligibility,
             flags) in chunk:
            provenance = json.loads(raw)
            parsed_flags = json.loads(flags) if flags is not None else None
            if (not isinstance(provenance, dict)
                    or provenance.get("bundle_id") != bundle_id
                    or provenance.get("dataset_sha256") != source_digest
                    or eligibility != "ELIGIBLE" or parsed_flags != []):
                raise ValueError("typed provenance mismatch")
            if expected is not None:
                stored = (o, h, low, close, volume,
                          provenance.get("producer_security_id"),
                          provenance.get("evidence_id"),
                          provenance.get("available_at"))
                wanted = expected.pop((sid, day), missing)
                if wanted is missing or wanted != stored:
                    raise ValueError("typed readback mismatch")
            canonical = json.dumps([
                sid, str(day), str(o), str(h), str(low), str(close),
                int(volume),
                str(adj_close) if adj_close is not None else None,
                str(turnover) if turnover is not None else None,
                int(trades_count) if trades_count is not None else None,
                schema_version,
                (created_at.astimezone(timezone.utc).isoformat()
                 if hasattr(created_at, "astimezone")
                 and created_at.tzinfo is not None
                 else created_at.isoformat()
                 if hasattr(created_at, "isoformat")
                 else str(created_at)),
                provenance, eligibility, parsed_flags,
            ], sort_keys=True, separators=(",", ":"))
            digest.update(canonical.encode("utf-8") + b"\\n")
            count += 1
    if expected is not None and expected:
        raise ValueError("typed readback missing expected rows")
    return count, digest.hexdigest()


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
    from datetime import datetime, timezone, date
    from decimal import Decimal, InvalidOperation

    if not isinstance(result, dict):
        return {"status": "rejected", "reasons": ["invalid_loader_result"]}
    bars = result.get("bars") if result.get("status") == "LOADED" else []
    verdict = result.get("verdict") or {}
    if not isinstance(verdict, dict):
        return {"status": "rejected", "reasons": ["invalid_verdict"]}
    release_id = verdict.get("release_id")
    generation_id = verdict.get("generation_id")
    bundle_id = result.get("bundle_id") or verdict.get("bundle_id")
    dataset_sha256 = result.get("dataset_sha256")

    if result.get("status") != "LOADED" or not bars:
        return {"status": "rejected", "reasons": ["no_loaded_bars"]}
    if not all(isinstance(v, str) and v.strip() and v != "unknown"
               for v in (release_id, generation_id, bundle_id)):
        return {"status": "rejected", "reasons": ["missing_import_identity"]}
    if not isinstance(dataset_sha256, str) or len(dataset_sha256) != 64 or any(c not in "0123456789abcdef" for c in dataset_sha256):
        return {"status": "rejected", "reasons": ["invalid_source_digest"]}
    if not isinstance(bars, list):
        return {"status": "rejected", "reasons": ["invalid_bars"]}
    expected = {}
    try:
        for b in bars:
            sid = str(b.get("security_id") or "").strip()
            sym = str(b.get("symbol") or "").strip().upper()
            if not sym or not sid:
                raise ValueError("missing symbol or security identity")
            key = (f"NEPSE:{sym}:{sid}",
                   date.fromisoformat(str(b["date"])))
            prices = tuple(Decimal(str(b[k])) for k in ("open", "high", "low", "close"))
            volume = Decimal(str(b["volume"]))
            if (key in expected or any(not v.is_finite() or v != v.quantize(Decimal("0.01")) for v in prices)
                    or not volume.is_finite() or volume != int(volume) or volume < 0):
                raise ValueError("duplicate or unrepresentable bar")
            expected[key] = (*prices, int(volume), sid, b.get("evidence_id"), b.get("available_at"))
    except (ValueError, TypeError, KeyError, InvalidOperation, OverflowError):
        return {"status": "rejected", "reasons": ["invalid_or_duplicate_typed_bar"]}

    def verify_readback(con):
        expected_count = len(expected)
        count, digest = _verified_typed_rows(
            con, generation_id, bundle_id, dataset_sha256, expected)
        if count != expected_count:
            raise ValueError("typed row count mismatch")
        state = con.execute(
            "SELECT release_id, record_count FROM generation_state WHERE generation_id = ?",
            [generation_id]).fetchone()
        if state != (release_id, count):
            raise ValueError("generation state readback mismatch")
        return count, digest

    now = datetime.now(timezone.utc)
    payload_hash = hashlib.sha256(
        json.dumps(bars, sort_keys=True).encode()).hexdigest()

    # Serialize imports per generation: two concurrent persists of the
    # same generation_id must not both pass the prior-import check.
    op_lock = _generation_operation_lock(generation_id)
    op_lock.acquire()
    try:
        con = connect()
    except Exception:
        op_lock.release()
        raise
    try:
        _ensure_generation_tables(con)

        if result.get("status") != "LOADED":
            return {"status": "rejected",
                    "reasons": result.get("reasons") or ["not_loaded"]}

        # Idempotence: same generation + same payload -> no-op; different
        # payload for an imported generation -> reject (fail closed).
        prior = con.execute("""
            SELECT batch_id, payload_hash, release_id, records_count FROM generation_imports
            WHERE generation_id = ? LIMIT 1
        """, [generation_id]).fetchone()
        if prior is not None:
            if prior[1] == payload_hash and prior[2] == release_id and prior[3] == len(expected):
                proof = con.execute("""
                    SELECT release_id, bundle_id, source_dataset_sha256,
                           typed_rows_sha256, records_count
                    FROM gen_import_verification WHERE generation_id = ?
                """, [generation_id]).fetchone()
                if proof is None:
                    return {"status": "rejected",
                            "reasons": ["legacy_generation_requires_reconciliation"]}
                try:
                    count, typed_sha = verify_readback(con)
                except (ValueError, TypeError, KeyError):
                    return {"status": "rejected", "reasons": ["typed_readback_mismatch"]}
                if proof != (release_id, bundle_id, dataset_sha256,
                             typed_sha, count):
                    return {"status": "rejected",
                            "reasons": ["typed_verification_receipt_mismatch"]}
                return {"status": "already_imported", "idempotent": True,
                        "batch_id": prior[0], "release_id": release_id,
                        "generation_id": generation_id,
                        "records_count": count, "bundle_id": bundle_id,
                        "typed_readback_verified": True,
                        "readback_release_id": release_id,
                        "readback_generation_id": generation_id,
                        "readback_bundle_id": bundle_id,
                        "readback_count": count,
                        "readback_typed_sha256": typed_sha,
                        # The digest is the verified *source dataset* SHA-256
                        # read from typed-row provenance, not a claim that
                        # storage recomputed a canonical typed-row hash.
                        "readback_payload_sha256": dataset_sha256,
                        "readback_source_dataset_sha256": dataset_sha256}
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
                security_id = f"NEPSE:{sym}:{sid}"
                provenance = dict(provenance_base)
                provenance["producer_security_id"] = sid
                provenance["evidence_id"] = b.get("evidence_id")
                provenance["available_at"] = b.get("available_at")
                cur = con.execute("""
                    INSERT INTO gen_historical_ohlcv (
                        security_id, trading_date, open, high, low, close,
                        volume, generation_id, schema_version,
                        source_provenance, created_at_utc,
                        eligibility_status, restriction_flags)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)

                """, [security_id, b["date"], b["open"], b["high"],
                      b["low"], b["close"], int(b["volume"]),
                      generation_id, "1.0.0",
                      json.dumps(provenance, sort_keys=True), now,
                      "ELIGIBLE", json.dumps([])])
                inserted += 1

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

            inserted, typed_sha = verify_readback(con)
            con.execute("""
                INSERT INTO gen_import_verification
                    (generation_id, release_id, bundle_id,
                     source_dataset_sha256, typed_rows_sha256,
                     records_count, verified_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, [generation_id, release_id, bundle_id, dataset_sha256,
                  typed_sha, inserted, now])
            con.execute("COMMIT")
        except Exception:
            con.execute("ROLLBACK")
            raise

        return {"status": "imported", "batch_id": batch_id,
                "release_id": release_id, "generation_id": generation_id,
                "bundle_id": bundle_id, "records_count": inserted,
                "typed_readback_verified": True,
                        "readback_release_id": release_id,
                        "readback_generation_id": generation_id,
                        "readback_bundle_id": bundle_id,
                        "readback_count": inserted,
                        "readback_typed_sha256": typed_sha,
                        "readback_payload_sha256": dataset_sha256,
                        "readback_source_dataset_sha256": dataset_sha256,
                "rows_inserted": inserted,
                "symbols": len(result.get("symbols") or []),
                "quarantined_rows": result.get("quarantined_rows", 0),
                "result_label": "HISTORICAL_RESEARCH",
                "admitted_records": 0,
                "production_promotion_allowed": False}
    finally:
        con.close()
        op_lock.release()


def generation_summary() -> dict:
    """Return summary of generation imports and typed table counts."""
    from .database import connect
    con = connect()
    _ensure_generation_tables(con)
    try:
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
# Per-symbol lazy cache for symbol-scoped reads; avoids materializing the
# whole generation (hundreds of MB at staging scale) for single-symbol reads.
GENERATION_SYMBOL_DATA = {}  # (generation_id, symbol) -> [rows]
# generation_id -> (release_id, receipt_digest, receipt_count, fingerprint)
# A verified content fingerprint is only a change detector: any mismatch
# forces a full _verified_typed_rows digest re-verification on disk.
GENERATION_VERIFIED = {}

# Thread-safe locks for concurrent generation operations
import threading
_GENERATION_LOCK = threading.Lock()
_GENERATION_ACTIVATION_LOCK = threading.Lock()  # compatibility; no long scans hold it
_GENERATION_OPERATION_LOCKS = {}


def _generation_operation_lock(generation_id: str):
    """Serialize reads, activations and rollbacks for one generation only.

    The global mutex protects creation of a lock object, not DuckDB digest
    scans. Independent generations therefore cannot stall each other merely
    because a different generation is verifying millions of typed rows.
    """
    with _GENERATION_LOCK:
        return _GENERATION_OPERATION_LOCKS.setdefault(generation_id,
                                                      threading.RLock())


def _cutoff_day(decision_cutoff):
    """Parse an ISO-8601 decision cutoff to a UTC calendar day.

    Returns (day_str, error). Naive or malformed cutoffs are rejected —
    PIT enforcement requires an effective, timezone-aware timestamp.
    """
    if decision_cutoff is None:
        return None, None
    try:
        from datetime import datetime
        dt = datetime.fromisoformat(
            str(decision_cutoff).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None, "invalid_decision_cutoff"
    if dt.tzinfo is None:
        return None, "decision_cutoff_naive"
    from datetime import timezone
    return dt.astimezone(timezone.utc).date().isoformat(), None


def _pit_available_at(provenance_raw, cutoff_at):
    """True when the row's source-qualified availability is on/before the
    mandatory activation cutoff. Missing, malformed or post-cutoff
    availability is withheld (fail closed)."""
    import json
    from datetime import datetime, timezone
    if cutoff_at is None:
        return True
    try:
        provenance = json.loads(provenance_raw) \
            if isinstance(provenance_raw, str) else provenance_raw
        stamp = provenance.get("available_at") if isinstance(
            provenance, dict) else None
        if stamp is None:
            return False
        avail = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
        if avail.tzinfo is None:
            return False
        return avail.astimezone(timezone.utc) <= cutoff_at
    except (ValueError, TypeError, AttributeError):
        return False


def _load_generation_from_db(generation_id: str,
                             cutoff_at=None, con=None) -> dict:
    """Load generation data from DuckDB into cache.

    When ``cutoff_at`` (a timezone-aware UTC instant) is given, rows dated
    after its UTC day OR whose provenance ``available_at`` is missing,
    malformed or later than the cutoff are withheld (PIT enforcement at
    the cache boundary). Pass ``con`` to read inside the caller's
    transaction so the rows match the verified snapshot (T14).
    """
    from .database import connect
    from datetime import timezone
    own = con is None
    if own:
        con = connect()
    try:
        cutoff_day = (cutoff_at.astimezone(timezone.utc).date().isoformat()
                      if cutoff_at is not None else None)
        rows = con.execute("""
            SELECT security_id, trading_date, open, high, low, close, volume,
                   source_provenance
            FROM gen_historical_ohlcv
            WHERE generation_id = ?
            ORDER BY security_id, trading_date
        """, [generation_id]).fetchall()

        withheld = 0
        parsed = {}
        for security_id, d, o, h, l, c, v, prov_raw in rows:
            if cutoff_day is not None and str(d)[:10] > cutoff_day:
                withheld += 1
                continue
            if cutoff_at is not None and not _pit_available_at(
                    prov_raw, cutoff_at):
                withheld += 1
                continue
            parts = str(security_id).split(":")
            if len(parts) >= 2 and parts[0].upper() == "NEPSE":
                symbol = parts[1].upper()
            elif ":" in security_id:
                symbol = parts[-1].upper()
            else:
                symbol = str(security_id).upper()
            parsed.setdefault(symbol, []).append({
                "date": d, "open": float(o), "high": float(h), "low": float(l), "close": float(c), "volume": int(v)
            })
        return {"data": parsed, "pit_withheld_rows": withheld}
    finally:
        if own:
            con.close()


# SQL mirror of the security_id -> symbol derivation in
# _load_generation_from_db: "NEPSE:<SYM>:..." uses segment 2, any other
# colon-containing id uses its last segment, and colon-free ids are used
# verbatim. All comparisons are upper-cased.
_SYMBOL_KEY_EXPR = """
CASE
    WHEN contains(security_id, ':')
         AND upper(split_part(security_id, ':', 1)) = 'NEPSE'
        THEN upper(split_part(security_id, ':', 2))
    WHEN contains(security_id, ':')
        THEN upper(COALESCE(regexp_extract(security_id, '[^:]+$'), ''))
    ELSE upper(security_id)
END
"""


def _load_symbol_from_db(generation_id: str, symbol: str,
                         cutoff_at=None, con=None) -> list[dict]:
    """Load one symbol's generation rows without materializing the rest.

    Same PIT cutoff and availability filtering and row shape as
    _load_generation_from_db. Pass ``con`` to read inside the caller's
    transaction so the rows match the verified snapshot (T14).
    """
    from .database import connect
    from datetime import timezone
    own = con is None
    if own:
        con = connect()
    try:
        cutoff_day = (cutoff_at.astimezone(timezone.utc).date().isoformat()
                      if cutoff_at is not None else None)
        rows = con.execute(f"""
            SELECT security_id, trading_date, open, high, low, close, volume,
                   source_provenance
            FROM gen_historical_ohlcv
            WHERE generation_id = ?
              AND {_SYMBOL_KEY_EXPR} = ?
            ORDER BY security_id, trading_date
        """, [generation_id, symbol]).fetchall()
        parsed = []
        for _sid, d, o, h, l, c, v, prov_raw in rows:
            if cutoff_day is not None and str(d)[:10] > cutoff_day:
                continue
            if cutoff_at is not None and not _pit_available_at(
                    prov_raw, cutoff_at):
                continue
            parsed.append({
                "date": d, "open": float(o), "high": float(h),
                "low": float(l), "close": float(c), "volume": int(v)
            })
        return parsed
    finally:
        if own:
            con.close()


def _generation_content_fingerprint(con, generation_id: str) -> str:
    """Order-independent fingerprint over every typed row column.

    Each row contributes ``hash(sha256(row_bytes))``; provenance JSON is
    hashed once per distinct value and rebound to its row by join, so a
    provenance swap between rows still changes the fingerprint. ``count``,
    ``bit_xor`` and ``sum`` together make forged collisions computationally
    infeasible. This is a change detector only: any mutation of
    ``gen_historical_ohlcv`` changes the value and forces a full
    ``_verified_typed_rows`` digest re-verification against the import
    receipt. It is never accepted as proof by itself.
    """
    row = con.execute("""
        WITH pv AS (
            SELECT source_provenance AS p,
                   sha256(CAST(source_provenance AS VARCHAR)) AS ph
            FROM (SELECT DISTINCT source_provenance
                  FROM gen_historical_ohlcv WHERE generation_id = ?) d
        ), rows AS (
            SELECT hash(sha256(concat_ws(chr(31),
                COALESCE(CAST(t.security_id AS VARCHAR), '<NULL>'),
                COALESCE(CAST(t.trading_date AS VARCHAR), '<NULL>'),
                COALESCE(CAST(t.open AS VARCHAR), '<NULL>'),
                COALESCE(CAST(t.high AS VARCHAR), '<NULL>'),
                COALESCE(CAST(t.low AS VARCHAR), '<NULL>'),
                COALESCE(CAST(t.close AS VARCHAR), '<NULL>'),
                COALESCE(CAST(t.volume AS VARCHAR), '<NULL>'),
                COALESCE(CAST(t.adjusted_close AS VARCHAR), '<NULL>'),
                COALESCE(CAST(t.turnover AS VARCHAR), '<NULL>'),
                COALESCE(CAST(t.trades_count AS VARCHAR), '<NULL>'),
                COALESCE(CAST(t.schema_version AS VARCHAR), '<NULL>'),
                COALESCE(CAST(epoch(t.created_at_utc) AS VARCHAR), '<NULL>'),
                pv.ph,
                COALESCE(CAST(t.eligibility_status AS VARCHAR), '<NULL>'),
                COALESCE(CAST(t.restriction_flags AS VARCHAR), '<NULL>')))) AS h
            FROM gen_historical_ohlcv t
            JOIN pv ON t.source_provenance = pv.p
            WHERE t.generation_id = ?
        )
        SELECT count(*), bit_xor(h), sum(h) FROM rows
    """, [generation_id, generation_id]).fetchone()
    return f"{row[0]}:{row[1]}:{row[2]}"


def _verification_receipts(con, release_id: str, generation_id: str):
    """Cheap indexed receipt checks shared by read and activation guards.

    Returns (proof, None) or (None, reason). ``proof`` is the
    ``gen_import_verification`` row:
    (release_id, bundle_id, source_dataset_sha256,
     typed_rows_sha256, records_count).
    """
    proof = con.execute("""
        SELECT release_id, bundle_id, source_dataset_sha256,
               typed_rows_sha256, records_count
        FROM gen_import_verification WHERE generation_id = ?
    """, [generation_id]).fetchone()
    if proof is None or proof[0] != release_id:
        return None, "unverified_import_requires_reconciliation"
    state = con.execute("""
        SELECT release_id, record_count FROM generation_state
        WHERE generation_id = ?
    """, [generation_id]).fetchone()
    if state != (release_id, proof[4]):
        return None, "generation_identity_or_count_mismatch"
    return proof, None


def _research_activation_guard(con, release_id: str, generation_id: str):
    """Deny research activation or reads without a still-valid typed proof.

    Legacy imports deliberately require a new, separately qualified
    generation. Neither a failed retry nor rollback deletes audit rows.
    Returns (reason, proof); proof is None whenever reason is set.
    """
    proof, reason = _verification_receipts(con, release_id, generation_id)
    if reason:
        return reason, None
    try:
        count, digest = _verified_typed_rows(
            con, generation_id, proof[1], proof[2])
    except (ValueError, TypeError, KeyError):
        return "typed_readback_mismatch", None
    if count != proof[4] or digest != proof[3]:
        return "typed_verification_receipt_mismatch", None
    return None, proof


def _research_read_guard_tx(con, release_id: str, generation_id: str):
    """Receipts + fingerprint + (on mismatch) full digest check.

    Caller manages the transaction: every query observes ONE snapshot, so
    the fingerprint that gates the read is computed over exactly the rows
    a subsequent SELECT in the same transaction would return (T14).
    """
    proof, reason = _verification_receipts(
        con, release_id, generation_id)
    if reason:
        return reason
    fingerprint = _generation_content_fingerprint(
        con, generation_id)
    cached = GENERATION_VERIFIED.get(generation_id)
    if cached == (release_id, proof[3], proof[4], fingerprint):
        return None
    guard_reason, proof = _research_activation_guard(
        con, release_id, generation_id)
    if guard_reason:
        GENERATION_VERIFIED.pop(generation_id, None)
        return guard_reason
    GENERATION_VERIFIED[generation_id] = (
        release_id, proof[3], proof[4], fingerprint)
    return None


def _research_read_guard(con, release_id: str, generation_id: str):
    """Read-path verification wrapper with its own transaction.

    Prefer ``_research_read_guard_tx`` when row data is fetched on the
    same connection so verification and reads share one snapshot.
    """
    try:
        con.execute("BEGIN TRANSACTION")
        reason = _research_read_guard_tx(con, release_id, generation_id)
        con.execute("COMMIT")
        return reason
    except Exception:
        try:
            con.execute("ROLLBACK")
        except Exception:
            pass
        GENERATION_VERIFIED.pop(generation_id, None)
        return "typed_readback_mismatch"


def _evict_generation_caches(generation_id: str) -> None:
    """Drop every in-process cache entry derived from typed rows."""
    GENERATION_DATA.pop(generation_id, None)
    GENERATION_VERIFIED.pop(generation_id, None)
    for key in [k for k in GENERATION_SYMBOL_DATA
                if k[0] == generation_id]:
        GENERATION_SYMBOL_DATA.pop(key, None)


def activate_generation(release_id: str, generation_id: str,
                        decision_cutoff: str | None = None) -> dict:
    """Activate a generation by marking it active in generation_state.

    Research-only; never promotes to certified data or enables production
    recommendations. Generation data is isolated from certified DATA.
    Uses typed gen_historical_ohlcv table and generation_state tracking.
    Thread-safe with generation activation lock. When ``decision_cutoff``
    is supplied it must be a timezone-aware ISO-8601 timestamp; rows
    dated after the cutoff are withheld from the research cache (PIT).
    """
    from .database import connect
    from datetime import datetime, timezone

    if decision_cutoff is None:
        return {"status": "blocked", "reason": "decision_cutoff_required",
                "release_id": release_id, "generation_id": generation_id}
    cutoff_day, cutoff_err = _cutoff_day(decision_cutoff)
    cutoff_utc = (datetime.fromisoformat(
        str(decision_cutoff).replace("Z", "+00:00")).astimezone(timezone.utc)
        if not cutoff_err else None)
    if cutoff_err:
        return {"status": "blocked", "reason": cutoff_err,
                "release_id": release_id, "generation_id": generation_id}

    # Serialize mutations and reads for this generation, not all generations.
    with _generation_operation_lock(generation_id):
        con = connect()
        _ensure_generation_tables(con)
        try:
            # Check if generation exists in typed table
            count = con.execute("""
                SELECT COUNT(*) FROM gen_historical_ohlcv WHERE generation_id = ?
            """, [generation_id]).fetchone()[0]

            if count == 0:
                return {"status": "no_data", "release_id": release_id, "generation_id": generation_id}

            # No legacy/unverified generation can activate (or reactivate)
            # solely because typed data exists. Recheck its proof on disk.
            guard_reason, proof = _research_activation_guard(
                con, release_id, generation_id)
            if guard_reason:
                with _GENERATION_LOCK:
                    _evict_generation_caches(generation_id)
                return {"status": "blocked", "reason": guard_reason,
                        "release_id": release_id, "generation_id": generation_id}

            # Get symbol and record counts
            stats = con.execute("""
                SELECT COUNT(DISTINCT security_id), COUNT(*)
                FROM gen_historical_ohlcv WHERE generation_id = ?
            """, [generation_id]).fetchone()

            # Atomic: update generation_state
            con.execute("BEGIN TRANSACTION")
            try:
                # Check if already activated
                existing = con.execute("""
                    SELECT status FROM generation_state WHERE generation_id = ?
                """, [generation_id]).fetchone()

                cutoff_proof = con.execute("""
                    SELECT release_id, decision_cutoff_utc
                    FROM gen_activation_cutoff WHERE generation_id = ?
                """, [generation_id]).fetchone()
                if existing and existing[0] in ("activated", "rolled_back") and cutoff_proof is None:
                    con.execute("COMMIT")
                    with _GENERATION_LOCK:
                        _evict_generation_caches(generation_id)
                    return {"status": "blocked",
                            "reason": "legacy_activation_cutoff_unverified",
                            "release_id": release_id, "generation_id": generation_id}
                if cutoff_proof is not None and cutoff_proof != (release_id, cutoff_utc):
                    con.execute("COMMIT")
                    with _GENERATION_LOCK:
                        _evict_generation_caches(generation_id)
                    return {"status": "blocked",
                            "reason": "decision_cutoff_conflict",
                            "release_id": release_id, "generation_id": generation_id}

                if existing and existing[0] == "activated":
                    con.execute("COMMIT")
                    return {
                        "status": "already_activated",
                        "release_id": release_id,
                        "generation_id": generation_id,
                        "idempotent": True,
                    }

                # Insert or update generation_state
                con.execute("""
                    INSERT INTO generation_state (generation_id, release_id, status, activated_at, symbol_count, record_count, created_at)
                    VALUES (?, ?, 'activated', ?, ?, ?, ?)
                    ON CONFLICT (generation_id) DO UPDATE SET
                        status = 'activated',
                        activated_at = EXCLUDED.activated_at,
                        symbol_count = EXCLUDED.symbol_count,
                        record_count = EXCLUDED.record_count
                """, [generation_id, release_id, datetime.now(timezone.utc), stats[0], stats[1], datetime.now(timezone.utc)])

                # Persist cutoff in the same transaction as lifecycle activation.
                # A missing receipt on a legacy activation is never synthesized.
                con.execute("""
                    INSERT INTO gen_activation_cutoff
                        (generation_id, release_id, decision_cutoff_utc, activated_at_utc)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT (generation_id) DO NOTHING
                """, [generation_id, release_id, cutoff_utc, datetime.now(timezone.utc)])
                con.execute("COMMIT")
            except Exception:
                con.execute("ROLLBACK")
                raise

            # Load into cache for fast access (thread-safe). The row
            # fetch and the fingerprint seed share one transaction so
            # the cached snapshot is exactly what was verified (T14).
            con.execute("BEGIN TRANSACTION")
            try:
                loaded = _load_generation_from_db(
                    generation_id, cutoff_at=cutoff_utc, con=con)
                fingerprint = _generation_content_fingerprint(
                    con, generation_id)
                con.execute("COMMIT")
            except Exception:
                try:
                    con.execute("ROLLBACK")
                except Exception:
                    pass
                raise
            with _GENERATION_LOCK:
                _evict_generation_caches(generation_id)
                GENERATION_DATA[generation_id] = loaded["data"]
                # Seed the read-path fingerprint so the first research
                # read does not repeat the full digest already proven.
                GENERATION_VERIFIED[generation_id] = (
                    release_id, proof[3], proof[4], fingerprint)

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

    # Serialize this generation's rollback with its reads and activation.
    with _generation_operation_lock(generation_id):
        con = connect()
        _ensure_generation_tables(con)
        try:
            # Check if generation exists; rollback is bound to the
            # release that owns the activation (T17).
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

            if existing[1] != release_id:
                return {"status": "blocked",
                        "reason": "rollback_release_mismatch",
                        "release_id": release_id,
                        "generation_id": generation_id}

            if existing[0] == "imported":
                # An import that never activated has no PIT cutoff receipt.
                # Do not turn it into an unverifiable legacy rollback state.
                return {"status": "blocked",
                        "reason": "generation_not_activated",
                        "release_id": release_id,
                        "generation_id": generation_id}

            if existing[0] == "rolled_back":
                return {
                    "status": "already_rolled_back",
                    "release_id": release_id,
                    "generation_id": generation_id,
                    "idempotent": True,
                }

            # Atomic: update generation_state
            con.execute("BEGIN TRANSACTION")
            try:
                con.execute("""
                    UPDATE generation_state
                    SET status = 'rolled_back', rolled_back_at = ?
                    WHERE generation_id = ?
                """, [datetime.now(timezone.utc), generation_id])
                con.execute("COMMIT")
            except Exception:
                con.execute("ROLLBACK")
                raise

            # Remove from cache
            _evict_generation_caches(generation_id)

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
    from datetime import timezone

    # Keep the expensive typed verification outside the global cache lock.
    with _generation_operation_lock(generation_id):
        # Check generation_state for activation status
        con = connect()
        _ensure_generation_tables(con)
        try:
            state = con.execute("""
                SELECT status, release_id FROM generation_state WHERE generation_id = ?
            """, [generation_id]).fetchone()

            if not state:
                return {"status": "not_found", "generation_id": generation_id}

            if state[0] != "activated":
                return {
                    "status": "not_activated",
                    "generation_id": generation_id,
                    "state": state[0],
                }
            # No proof means a legacy activation whose cutoff was never
            # persisted. Block rather than recover an unfiltered cache.
            cutoff_proof = con.execute("""
                SELECT release_id, decision_cutoff_utc
                FROM gen_activation_cutoff WHERE generation_id = ?
            """, [generation_id]).fetchone()
            if (cutoff_proof is None or cutoff_proof[0] != state[1]
                    or cutoff_proof[1] is None):
                _evict_generation_caches(generation_id)
                return {"status": "blocked",
                        "reason": "legacy_activation_cutoff_unverified",
                        "generation_id": generation_id}

            # Mandatory activation cutoff as an exact UTC instant.
            cutoff_at = cutoff_proof[1].astimezone(timezone.utc)

            # Verification and row fetch share ONE transaction so the
            # fingerprint-verified snapshot is exactly what is served
            # (T14 TOCTOU).
            con.execute("BEGIN TRANSACTION")
            try:
                guard_reason = _research_read_guard_tx(
                    con, state[1], generation_id)
                if guard_reason:
                    con.execute("ROLLBACK")
                    _evict_generation_caches(generation_id)
                    return {"status": "blocked", "reason": guard_reason,
                            "generation_id": generation_id}

                if symbol:
                    symbol = symbol.upper()
                    if generation_id in GENERATION_DATA:
                        rows = GENERATION_DATA[generation_id].get(
                            symbol, [])
                    else:
                        cache_key = (generation_id, symbol)
                        if cache_key not in GENERATION_SYMBOL_DATA:
                            # Applies even after process restart, proof
                            # refusal and eviction; the guard above proved
                            # the typed rows against the import receipt.
                            GENERATION_SYMBOL_DATA[cache_key] = \
                                _load_symbol_from_db(
                                    generation_id, symbol,
                                    cutoff_at=cutoff_at, con=con)
                        rows = GENERATION_SYMBOL_DATA[cache_key]
                    con.execute("COMMIT")
                    return {
                        "status": "ok",
                        "generation_id": generation_id,
                        "symbol": symbol,
                        "rows": rows,
                        "research_only": True,
                    }

                # Load from cache or DB inside the verified snapshot.
                if generation_id not in GENERATION_DATA:
                    GENERATION_DATA[generation_id] = \
                        _load_generation_from_db(
                            generation_id, cutoff_at=cutoff_at,
                            con=con)["data"]
                con.execute("COMMIT")
            except Exception:
                try:
                    con.execute("ROLLBACK")
                except Exception:
                    pass
                _evict_generation_caches(generation_id)
                return {"status": "blocked",
                        "reason": "typed_readback_mismatch",
                        "generation_id": generation_id}
        finally:
            con.close()

        gen_data = GENERATION_DATA[generation_id]
        return {
            "status": "ok",
            "generation_id": generation_id,
            "symbols": list(gen_data.keys()),
            "record_count": sum(len(rows) for rows in gen_data.values()),
            "research_only": True,
        }
