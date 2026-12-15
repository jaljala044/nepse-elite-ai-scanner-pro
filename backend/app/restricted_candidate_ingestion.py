"""Restricted staging ingestion for Agent 9 historical candidate records.

This module copies the verified Agent 9 candidate database into a separate,
restricted DuckDB store. Nothing here is canonical, certified, admitted or
production-eligible: every imported row is stamped ``NOT_ADMITTED`` with
``certified = FALSE``, and the source database is opened read-only.

Integrity controls:
- the source DuckDB file SHA-256 is verified against the handover pin before
  and after reading;
- the pinned upstream source SHA-256 (candidate source lineage) is recorded and
  cross-checked against the handover receipt;
- each row receives a deterministic ``candidate_id`` derived only from the
  source row values, so replays and duplicates are stable;
- writes happen inside one atomic transaction, rolled back on any failure;
- production reads can only select rows explicitly marked admitted.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Iterator, Mapping
from uuid import uuid4

import duckdb

try:  # POSIX advisory locking; absent on Windows, where DuckDB still locks writes.
    import fcntl
except ImportError:  # pragma: no cover - exercised only on non-POSIX hosts
    fcntl = None

EXPECTED_SOURCE_TABLE = "restricted_candidates"
EXPECTED_SOURCE_COLUMNS = (
    "symbol",
    "security_id",
    "trade_date",
    "original_candidate_turnover",
    "local_turnover",
    "reconstructed_turnover",
    "owner_turnover",
    "candidate_volume",
    "canonical_volume",
    "reconstructed_volume",
    "canonical_low",
    "canonical_high",
    "floorsheet_source_sha256",
    "consolidated_status",
    "ca_clearance",
    "admission_status",
)
ADMITTED_STATUS = "ADMITTED"
CERTIFIED_STATUS = "CERTIFIED"
NOT_ADMITTED_STATUS = "NOT_ADMITTED"
PRODUCTION_MODE = "HOLD"
AI_BUY = "DISABLED"
_ROW_SEPARATOR = "\x1f"
_NULL_SENTINEL = "\x00NULL"

REQUIRED_HANDOVER_KEYS = (
    "source_database",
    "source_sha256",
    "table",
    "records",
    "certified",
    "admitted",
    "production",
    "ai_buy",
    "integration_mode",
)


def sha256_file(path: str | Path) -> str:
    """Return the SHA-256 of a file's exact bytes."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _digest(value: Any, field: str) -> str:
    if not isinstance(value, str) or len(value) != 64:
        raise ValueError(f"invalid {field} digest")
    lowered = value.lower()
    if any(ch not in "0123456789abcdef" for ch in lowered):
        raise ValueError(f"invalid {field} digest")
    return lowered


def load_handover(path: str | Path, *, expected_repository: str | None = None) -> dict:
    """Load and validate a verified Agent 9 handover manifest, failing closed."""
    manifest = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("handover manifest must be a JSON object")
    missing = [key for key in REQUIRED_HANDOVER_KEYS if key not in manifest]
    if missing:
        raise ValueError(f"handover manifest missing keys: {', '.join(missing)}")
    if manifest["integration_mode"] != "RESTRICTED_STAGING_ONLY":
        raise ValueError("handover is not restricted-staging-only")
    if manifest["certified"] != 0 or manifest["admitted"] != 0:
        raise ValueError("handover governs no certified or admitted records")
    if manifest["production"] != PRODUCTION_MODE:
        raise ValueError("handover production mode is not HOLD")
    if manifest["ai_buy"] != AI_BUY:
        raise ValueError("handover AI/BUY mode is not DISABLED")
    records = manifest["records"]
    if isinstance(records, bool) or not isinstance(records, int) or records < 0:
        raise ValueError("handover record count is invalid")
    _digest(manifest["source_sha256"], "source_sha256")
    if expected_repository is not None and manifest.get("target_repository") != expected_repository:
        raise ValueError("handover target repository mismatch")
    return manifest


def load_receipt(path: str | Path, handover: Mapping[str, Any]) -> dict:
    """Validate the restricted staging receipt against the handover pins.

    The upstream source artifact is not present, so its digest is only the
    receipt-recorded lineage value; it is not re-hashed here.
    """
    receipt = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(receipt, dict):
        raise ValueError("receipt must be a JSON object")
    database_digest = _digest(receipt.get("database_sha256"), "database_sha256")
    _digest(receipt.get("source_sha256"), "source_sha256")
    if database_digest != handover["source_sha256"].lower():
        raise ValueError("receipt database digest does not match the handover pin")
    if receipt.get("rows") != handover["records"]:
        raise ValueError("receipt row count does not match the handover pin")
    for field in ("rows", "distinct", "certified", "admitted"):
        value = receipt.get(field)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"receipt {field} is invalid")
    if receipt["distinct"] > receipt["rows"]:
        raise ValueError("receipt distinct count exceeds row count")
    if receipt["certified"] != 0 or receipt["admitted"] != 0:
        raise ValueError("receipt governs no certified or admitted records")
    if receipt.get("production") != PRODUCTION_MODE:
        raise ValueError("receipt production mode is not HOLD")
    if receipt.get("ai_buy") != AI_BUY:
        raise ValueError("receipt AI/BUY mode is not DISABLED")
    return receipt


def candidate_id(row: Mapping[str, Any]) -> str:
    """Deterministic identity over the exact source fields (no coercion)."""
    values = []
    for column in EXPECTED_SOURCE_COLUMNS:
        value = row.get(column)
        if value is None:
            values.append(_NULL_SENTINEL)
        elif isinstance(value, str):
            values.append(value)
        else:
            raise ValueError(f"source field {column} must be a string or NULL")
    return hashlib.sha256(_ROW_SEPARATOR.join(values).encode("utf-8")).hexdigest()


def _validate_source_schema(con: duckdb.DuckDBPyConnection, table: str) -> None:
    rows = con.execute(f'DESCRIBE "{table}"').fetchall()
    columns = tuple(row[0] for row in rows)
    if columns != EXPECTED_SOURCE_COLUMNS:
        raise ValueError(
            "source candidate columns do not match the pinned restricted schema"
        )


def _validate_positive_decimal(
    row: Mapping[str, Any], field: str, *, row_number: int, integral: bool = False
) -> None:
    raw = row.get(field)
    if raw is None:
        return
    if not isinstance(raw, str) or not raw.strip():
        raise ValueError(f"source row {row_number} has invalid finite positive decimal in {field}")
    try:
        value = Decimal(raw.strip())
    except InvalidOperation:
        raise ValueError(f"source row {row_number} has invalid finite positive decimal in {field}") from None
    if not value.is_finite() or value <= 0:
        raise ValueError(f"source row {row_number} has invalid finite positive decimal in {field}")
    if integral and value != value.to_integral_value():
        raise ValueError(f"source row {row_number} has non-integral positive volume in {field}")


def _validate_source_row(row: Mapping[str, Any], *, row_number: int) -> None:
    symbol = row.get("symbol")
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError(f"source row {row_number} has an empty symbol")
    trade_date = row.get("trade_date")
    if not isinstance(trade_date, str) or len(trade_date) != 10:
        raise ValueError(f"source row {row_number} has a noncanonical trade date")
    try:
        parsed = datetime.strptime(trade_date, "%Y-%m-%d").date()
    except ValueError:
        raise ValueError(f"source row {row_number} has a noncanonical trade date") from None
    if parsed.isoformat() != trade_date:
        raise ValueError(f"source row {row_number} has a noncanonical trade date")
    for field in (
        "original_candidate_turnover", "local_turnover",
        "reconstructed_turnover", "owner_turnover",
        "canonical_low", "canonical_high",
    ):
        _validate_positive_decimal(row, field, row_number=row_number)
    for field in ("candidate_volume", "canonical_volume", "reconstructed_volume"):
        _validate_positive_decimal(row, field, row_number=row_number, integral=True)
    status = str(row.get("admission_status") or "").strip().upper()
    if status in {ADMITTED_STATUS, CERTIFIED_STATUS}:
        raise ValueError(
            f"source row {row_number} claims admission that the handover does not grant"
        )


@contextmanager
def _exclusive_lock(database_path: str | Path) -> Iterator[None]:
    """Serialize importers of one target database across threads and processes.

    DuckDB allows a single writer per database file; without this lock two
    concurrent ingestions would race on table creation or fail mid-transaction.
    The lock file lives beside the staging database and is never treated as
    evidence.
    """
    lock_path = Path(str(database_path) + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a")
    try:
        if fcntl is not None:
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        if fcntl is not None:
            fcntl.flock(handle, fcntl.LOCK_UN)
        handle.close()


def _connect_target(database_path: str | Path) -> duckdb.DuckDBPyConnection:
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path))
    con.execute("""
        CREATE TABLE IF NOT EXISTS restricted_import_batches (
            batch_id VARCHAR PRIMARY KEY,
            source_database_sha256 VARCHAR NOT NULL,
            source_sha256 VARCHAR NOT NULL,
            source_table VARCHAR NOT NULL,
            received_at TIMESTAMPTZ NOT NULL,
            rows_in_source BIGINT NOT NULL,
            rows_inserted BIGINT NOT NULL,
            rows_duplicate BIGINT NOT NULL,
            certified BIGINT NOT NULL,
            admitted BIGINT NOT NULL,
            production_mode VARCHAR NOT NULL,
            ai_buy VARCHAR NOT NULL
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS restricted_candidates (
            candidate_id VARCHAR PRIMARY KEY,
            symbol VARCHAR NOT NULL,
            security_id VARCHAR,
            trade_date VARCHAR NOT NULL,
            original_candidate_turnover VARCHAR,
            local_turnover VARCHAR,
            reconstructed_turnover VARCHAR,
            owner_turnover VARCHAR,
            candidate_volume VARCHAR,
            canonical_volume VARCHAR,
            reconstructed_volume VARCHAR,
            canonical_low VARCHAR,
            canonical_high VARCHAR,
            floorsheet_source_sha256 VARCHAR,
            source_consolidated_status VARCHAR,
            source_ca_clearance VARCHAR,
            source_admission_status VARCHAR NOT NULL,
            admission_status VARCHAR NOT NULL DEFAULT 'NOT_ADMITTED'
                CHECK (admission_status IN ('NOT_ADMITTED', 'REJECTED', 'QUARANTINED')),
            certified BOOLEAN NOT NULL DEFAULT FALSE CHECK (certified = FALSE),
            import_batch_id VARCHAR NOT NULL
        )
    """)
    return con


TARGET_COLUMNS = (
    "candidate_id", "symbol", "security_id", "trade_date",
    "original_candidate_turnover", "local_turnover", "reconstructed_turnover",
    "owner_turnover", "candidate_volume", "canonical_volume",
    "reconstructed_volume", "canonical_low", "canonical_high",
    "floorsheet_source_sha256", "source_consolidated_status",
    "source_ca_clearance", "source_admission_status", "admission_status",
    "import_batch_id",
)


def _insert_rows(con: duckdb.DuckDBPyConnection, rows: list[tuple]) -> int:
    """Bulk insert staged rows through newline-delimited JSON.

    ``executemany`` is row-at-a-time and far too slow for candidate volumes.
    The temporary text file is deleted after the load and never leaves the
    restricted staging area. ``ON CONFLICT DO NOTHING`` plus ``RETURNING``
    yields the exact inserted count without a second scan.
    """
    handle = tempfile.NamedTemporaryFile(
        "w", suffix=".jsonl", delete=False, encoding="utf-8"
    )
    path = handle.name
    try:
        with handle:
            for row in rows:
                handle.write(
                    json.dumps(dict(zip(TARGET_COLUMNS, row)), separators=(",", ":"))
                    + "\n"
                )
        column_types = ", ".join(f"'{column}': 'VARCHAR'" for column in TARGET_COLUMNS)
        selected = ", ".join(TARGET_COLUMNS)
        inserted = con.execute(
            f"""
            INSERT INTO restricted_candidates (
                {selected}, certified
            )
            SELECT {selected}, FALSE FROM read_json(?, format='newline_delimited',
                columns={{{column_types}}})
            ON CONFLICT (candidate_id) DO NOTHING
            RETURNING candidate_id
            """,
            [path],
        ).fetchall()
        return len(inserted)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def import_restricted_candidates(
    source_database: str | Path,
    target_database: str | Path,
    *,
    expected_source_database_sha256: str,
    expected_source_sha256: str,
    expected_rows: int | None = None,
    table: str = EXPECTED_SOURCE_TABLE,
) -> dict:
    """Import candidates into restricted staging with atomic, idempotent writes."""
    expected_db_digest = _digest(
        expected_source_database_sha256, "expected_source_database_sha256"
    )
    expected_lineage_digest = _digest(expected_source_sha256, "expected_source_sha256")
    if table != EXPECTED_SOURCE_TABLE:
        raise ValueError("unexpected source candidate table")
    if isinstance(expected_rows, bool) or (
        expected_rows is not None
        and (not isinstance(expected_rows, int) or expected_rows < 0)
    ):
        raise ValueError("expected row count is invalid")

    source_path = Path(source_database)
    if sha256_file(source_path) != expected_db_digest:
        raise ValueError("source candidate database SHA-256 mismatch")

    con = duckdb.connect(str(source_path), read_only=True)
    try:
        _validate_source_schema(con, table)
        total = con.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        if expected_rows is not None and total != expected_rows:
            raise ValueError("source candidate row count does not match the handover pin")
        records = [
            dict(zip(EXPECTED_SOURCE_COLUMNS, values))
            for values in con.execute(
                f'SELECT {", ".join(EXPECTED_SOURCE_COLUMNS)} FROM "{table}" '
                "ORDER BY symbol, trade_date, security_id, floorsheet_source_sha256, "
                "consolidated_status, candidate_volume, original_candidate_turnover"
            ).fetchall()
        ]
    finally:
        con.close()

    ids: list[str] = []
    seen: set[str] = set()
    rows_to_insert: list[tuple] = []
    batch_id = str(uuid4())
    for index, record in enumerate(records, start=1):
        _validate_source_row(record, row_number=index)
        identity = candidate_id(record)
        if identity in seen:
            raise ValueError("source candidate records are not unique")
        seen.add(identity)
        ids.append(identity)
        rows_to_insert.append(
            (
                identity,
                record["symbol"],
                record["security_id"],
                record["trade_date"],
                record["original_candidate_turnover"],
                record["local_turnover"],
                record["reconstructed_turnover"],
                record["owner_turnover"],
                record["candidate_volume"],
                record["canonical_volume"],
                record["reconstructed_volume"],
                record["canonical_low"],
                record["canonical_high"],
                record["floorsheet_source_sha256"],
                record["consolidated_status"],
                record["ca_clearance"],
                record["admission_status"],
                NOT_ADMITTED_STATUS,
                batch_id,
            )
        )

    # Re-verify the pinned source bytes after the read to detect mutation.
    if sha256_file(source_path) != expected_db_digest:
        raise ValueError("source candidate database changed during ingestion")

    received_at = datetime.now(timezone.utc)
    with _exclusive_lock(target_database):
        target = _connect_target(target_database)
        try:
            target.execute("BEGIN TRANSACTION")
            try:
                inserted_count = _insert_rows(target, rows_to_insert)
                duplicate_count = len(rows_to_insert) - inserted_count
                target.execute(
                    """
                    INSERT INTO restricted_import_batches VALUES
                    (?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)
                    """,
                    [
                        batch_id,
                        expected_db_digest,
                        expected_lineage_digest,
                        table,
                        received_at,
                        total,
                        inserted_count,
                        duplicate_count,
                        PRODUCTION_MODE,
                        AI_BUY,
                    ],
                )
                certified = target.execute(
                    "SELECT COUNT(*) FROM restricted_candidates WHERE certified"
                ).fetchone()[0]
                admitted = target.execute(
                    "SELECT COUNT(*) FROM restricted_candidates WHERE admission_status = ?",
                    [ADMITTED_STATUS],
                ).fetchone()[0]
                if certified or admitted:
                    raise ValueError("certified or admitted records are not permitted")
                target.execute("COMMIT")
            except Exception:
                target.execute("ROLLBACK")
                raise
        finally:
            target.close()

    return {
        "status": "IMPORTED_RESTRICTED_STAGING_ONLY",
        "batch_id": batch_id,
        "source_database": str(source_path),
        "source_database_sha256": expected_db_digest,
        "source_sha256": expected_lineage_digest,
        "source_table": table,
        "rows_in_source": total,
        "distinct_candidate_ids": len(ids),
        "rows_inserted": inserted_count,
        "rows_duplicate": duplicate_count,
        "certified": 0,
        "admitted": 0,
        "production": PRODUCTION_MODE,
        "ai_buy": AI_BUY,
        "imported_at": received_at.isoformat(),
    }


def admitted_candidates(database_path: str | Path) -> list[dict]:
    """Return only explicitly admitted and certified rows (currently none).

    Production API code must call this function instead of querying
    ``restricted_candidates`` directly. Rows default to NOT_ADMITTED and the
    table enforces ``certified = FALSE``, so restricted candidates cannot reach
    production surfaces through this path.
    """
    path = Path(database_path)
    if not path.exists():
        return []
    con = duckdb.connect(str(path), read_only=True)
    try:
        rows = con.execute(
            """
            SELECT candidate_id, symbol, security_id, trade_date,
                   source_consolidated_status, admission_status
            FROM restricted_candidates
            WHERE admission_status = ? AND certified
            ORDER BY symbol, trade_date, candidate_id
            """,
            [ADMITTED_STATUS],
        ).fetchall()
    finally:
        con.close()
    return [
        {
            "candidate_id": row[0],
            "symbol": row[1],
            "security_id": row[2],
            "trade_date": row[3],
            "consolidated_status": row[4],
            "admission_status": row[5],
        }
        for row in rows
    ]


def integrity_report(
    database_path: str | Path,
    *,
    expected_source_database_sha256: str | None = None,
    expected_source_sha256: str | None = None,
    expected_rows: int | None = None,
    table: str = EXPECTED_SOURCE_TABLE,
) -> dict:
    """Recompute staging integrity from the persisted restricted database."""
    path = Path(database_path)
    if not path.exists():
        raise ValueError("restricted candidate database does not exist")
    if expected_source_database_sha256 is not None:
        _digest(expected_source_database_sha256, "expected_source_database_sha256")
    if expected_source_sha256 is not None:
        _digest(expected_source_sha256, "expected_source_sha256")
    con = duckdb.connect(str(path), read_only=True)
    try:
        batch_count = con.execute(
            "SELECT COUNT(*) FROM restricted_import_batches"
        ).fetchone()[0]
        total = con.execute("SELECT COUNT(*) FROM restricted_candidates").fetchone()[0]
        distinct = con.execute(
            "SELECT COUNT(DISTINCT candidate_id) FROM restricted_candidates"
        ).fetchone()[0]
        certified = con.execute(
            "SELECT COUNT(*) FROM restricted_candidates WHERE certified"
        ).fetchone()[0]
        admitted = con.execute(
            "SELECT COUNT(*) FROM restricted_candidates WHERE admission_status = ?",
            [ADMITTED_STATUS],
        ).fetchone()[0]
        admitted_without_certification = con.execute(
            "SELECT COUNT(*) FROM restricted_candidates WHERE admission_status = ? AND NOT certified",
            [ADMITTED_STATUS],
        ).fetchone()[0]
        batches = con.execute(
            """
            SELECT batch_id, source_database_sha256, source_sha256,
                   rows_in_source, rows_inserted, rows_duplicate
            FROM restricted_import_batches ORDER BY received_at
            """
        ).fetchall()
        last_batch = con.execute(
            """
            SELECT source_database_sha256, source_sha256
            FROM restricted_import_batches ORDER BY received_at DESC LIMIT 1
            """
        ).fetchone()
        by_symbol = con.execute(
            "SELECT COUNT(DISTINCT symbol), MIN(trade_date), MAX(trade_date) "
            "FROM restricted_candidates"
        ).fetchone()
    finally:
        con.close()

    checks: dict[str, bool] = {
        "duplicate_free": total == distinct,
        "no_certified_records": certified == 0,
        "no_admitted_records": admitted == 0,
        "no_admitted_without_certification": admitted_without_certification == 0,
        "production_blocked": certified == 0 and admitted == 0,
    }
    if expected_source_database_sha256 is not None:
        checks["source_database_sha256_pinned"] = (
            last_batch is not None
            and last_batch[0] == expected_source_database_sha256.lower()
        )
    if expected_source_sha256 is not None:
        checks["source_sha256_pinned"] = (
            last_batch is not None
            and last_batch[1] == expected_source_sha256.lower()
        )
    if expected_rows is not None:
        checks["row_count_matches_pin"] = total == expected_rows
    return {
        "database": str(path),
        "table": table,
        "batch_count": batch_count,
        "rows_on_disk": total,
        "distinct_candidate_ids": distinct,
        "distinct_symbols": by_symbol[0],
        "min_trade_date": by_symbol[1],
        "max_trade_date": by_symbol[2],
        "certified": certified,
        "admitted": admitted,
        "production": PRODUCTION_MODE,
        "ai_buy": AI_BUY,
        "source_database_sha256": last_batch[0] if last_batch else None,
        "source_sha256": last_batch[1] if last_batch else None,
        "checks": checks,
        "ok": all(checks.values()),
        "batches": [
            {
                "batch_id": row[0],
                "source_database_sha256": row[1],
                "source_sha256": row[2],
                "rows_in_source": row[3],
                "rows_inserted": row[4],
                "rows_duplicate": row[5],
            }
            for row in batches
        ],
    }
