"""Read-only, manifest-bound financial evidence query service.

Serves point-in-time-filtered fundamental_observation and valuation
records from the NEPSE evidence DuckDB store for the research dashboard
(Agent 9 contract: docs/AGENT2_FINANCIAL_DASHBOARD_CONTRACT_2026-12-04.md).

Guarantees:
- Read-only: opens DuckDB with read_only=True; no writes, no promotion.
- Manifest-bound: the store file's SHA-256 is re-verified against
  ``artifact_sha256`` in the manifest on EVERY query — a changed store
  is detected immediately. The manifest key must resolve exactly to the
  database path (exact filename key or manifest-relative path); suffix
  matching is not accepted.
- Fail-closed: malformed manifest JSON, wrong schema, missing entries,
  hash mismatch, missing store or invalid inputs all raise
  FinancialDataServiceError — nothing is served.
- Point-in-time: records are only returned when their authoritative
  ``available_at`` column is <= the requested ``as_of`` timestamp.
- Quarantine-preserving: payloads are returned verbatim, including
  ``quarantined_metrics`` and ``unavailable`` reason maps. Quarantined
  values are never merged into ``metrics``.

Honesty note: a matching store/manifest digest demonstrates INTEGRITY
against the committed manifest — it is not independent authentication
of the underlying evidence. Authenticated admission remains a separate,
human-gated process (admitted=0).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SUPPORTED_TYPES = {"fundamental_observation", "valuation"}

_MANIFEST_NAME = "artifact_manifest_f01.json"
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _parse_ts(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


class FinancialDataServiceError(RuntimeError):
    pass


# Committed fundamentals evidence store — the ONLY database this
# service may ever serve. Kept separate from NEPSE_EVIDENCE_DATABASE,
# which selects the runtime trading-evidence catalog.
_COMMITTED_STORE = (Path(__file__).resolve().parents[1] / "evidence" /
                    "sharesansar_fundamentals_2026-12-02" /
                    "fundamentals_store.duckdb")
_STORE_ENV = "NEPSE_FINANCIAL_EVIDENCE_DATABASE"


def resolve_store_path() -> Path:
    """Explicit financial-store dependency.

    ``NEPSE_FINANCIAL_EVIDENCE_DATABASE`` wins when set; otherwise the
    committed manifest-bound fundamentals store is used. This never
    falls back to the trading evidence catalog
    (``NEPSE_EVIDENCE_DATABASE``) — financial and market data stores
    are isolated by construction.
    """
    override = os.getenv(_STORE_ENV)
    if override and override.strip():
        return Path(override).expanduser()
    return _COMMITTED_STORE


def _resolve_manifest_path(manifest_path: str | Path | None,
                           database_path: Path) -> Path:
    if manifest_path is not None:
        p = Path(manifest_path)
        if not p.exists():
            raise FinancialDataServiceError("manifest_not_found")
        return p
    for candidate in (database_path.parent / "extracted" / _MANIFEST_NAME,
                      database_path.parent / _MANIFEST_NAME):
        if candidate.exists():
            return candidate
    raise FinancialDataServiceError("manifest_not_found")


def _load_and_validate_manifest(path: Path) -> dict:
    """Parse + strictly validate the manifest schema. Fail-closed."""
    try:
        raw = path.read_text()
    except OSError as exc:
        raise FinancialDataServiceError("manifest_unreadable") from exc
    try:
        manifest = json.loads(raw)
    except ValueError as exc:
        raise FinancialDataServiceError("manifest_malformed_json") from exc
    if not isinstance(manifest, dict):
        raise FinancialDataServiceError("manifest_schema_invalid")
    digests = manifest.get("artifact_sha256")
    if not isinstance(digests, dict) or not digests:
        raise FinancialDataServiceError("manifest_schema_invalid")
    for key, digest in digests.items():
        if not isinstance(key, str) or not key.strip():
            raise FinancialDataServiceError("manifest_schema_invalid")
        if not isinstance(digest, str) or not _HEX64.match(digest):
            raise FinancialDataServiceError("manifest_schema_invalid")
    return manifest


def _manifest_key_for(digests: dict, database_path: Path,
                      manifest_dir: Path) -> str:
    """Resolve the exact manifest key bound to this store.

    Accepts only: (a) a key exactly equal to the database filename, or
    (b) a key that resolves — relative to the manifest directory — to
    the same absolute path as the database. Suffix matching rejected.
    """
    name = database_path.name
    exact = [k for k in digests if k == name]
    if len(exact) == 1:
        return exact[0]
    resolved = []
    for k in digests:
        if k == name:
            continue
        try:
            cand = (manifest_dir / k).resolve()
        except (OSError, ValueError):
            continue
        if cand == database_path.resolve():
            resolved.append(k)
    if len(resolved) == 1:
        return resolved[0]
    raise FinancialDataServiceError("store_not_in_manifest")


class FinancialDataService:
    """Read-only PIT query service over the fundamentals evidence store."""

    def __init__(self, database_path: str | Path,
                 manifest_path: str | Path | None = None):
        self.database_path = Path(database_path).expanduser().resolve()
        if not self.database_path.exists():
            raise FinancialDataServiceError("store_not_found")
        self._manifest_file = _resolve_manifest_path(manifest_path,
                                                     self.database_path)
        self._last_verification: dict | None = None

    def _verified_store_bytes(self) -> tuple[bytes, dict]:
        """Read the store once, verify its digest, return the bytes.

        The returned bytes are the EXACT bytes that were hashed —
        callers must query a snapshot of these bytes, never re-open
        the store path, so a file replaced between verification and
        query cannot be served.
        """
        manifest = _load_and_validate_manifest(self._manifest_file)
        digests = manifest["artifact_sha256"]
        key = _manifest_key_for(digests, self.database_path,
                                self._manifest_file.parent)
        try:
            data = self.database_path.read_bytes()
        except OSError as exc:
            raise FinancialDataServiceError("store_unreadable") from exc
        actual = hashlib.sha256(data).hexdigest()
        if actual != digests[key]:
            raise FinancialDataServiceError("store_hash_mismatch")
        info = {"manifest": str(self._manifest_file), "store_key": key,
                "store_sha256": actual,
                "integrity_only_not_authentication": True}
        self._last_verification = info
        return data, info

    def verify_manifest(self) -> dict:
        """Verify store bytes against the manifest digest. Fail-closed.

        Re-hashes the store on every call — callers must not assume a
        previously verified state persists across store mutations.
        """
        return self._verified_store_bytes()[1]

    @property
    def manifest_verified(self) -> bool:
        return self._last_verification is not None

    def query(self, *, as_of: str,
              record_type: str | None = None,
              symbol: str | None = None) -> dict:
        """Return PIT-filtered records. Read-only; fail-closed.

        ``as_of`` is an ISO-8601 timestamp; only records whose
        authoritative ``available_at`` <= as_of are returned. The store
        digest is re-verified on every call.
        """
        cutoff = _parse_ts(as_of)
        if cutoff is None:
            raise FinancialDataServiceError("invalid_as_of")
        if record_type is not None and record_type not in SUPPORTED_TYPES:
            raise FinancialDataServiceError("unsupported_record_type")
        store_bytes, verification = self._verified_store_bytes()

        # TOCTOU guard: query a private snapshot of the exact verified
        # bytes. If the store file is replaced after verification, the
        # replacement is never opened — results always reflect the
        # manifest-verified content.
        import duckdb  # local import: service is optional dependency
        fd, tmp_name = tempfile.mkstemp(prefix="finsvc_", suffix=".duckdb")
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(store_bytes)
            con = duckdb.connect(tmp_name, read_only=True)
            try:
                clauses = ["record_type IN (?, ?)",
                           "available_at <= ?"]
                params: list[Any] = [*sorted(SUPPORTED_TYPES), cutoff]
                if record_type:
                    clauses.append("record_type = ?")
                    params.append(record_type)
                rows = con.execute(
                    "SELECT record_id, record_type, record_json,"
                    " available_at, source_validation_status,"
                    " finality_status FROM normalized_evidence_records"
                    " WHERE " + " AND ".join(clauses) +
                    " ORDER BY available_at, record_id",
                    params).fetchall()
            finally:
                con.close()
        finally:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass

        out = []
        for (record_id, rtype, record_json, available_at,
             validation_status, finality_status) in rows:
            try:
                rec = json.loads(record_json)
            except (TypeError, ValueError):
                continue  # corrupt row: skip, never serve partial JSON
            if not isinstance(rec, dict):
                continue  # malformed record root: never serve
            payload = rec.get("payload")
            if payload is not None and not isinstance(payload, dict):
                continue  # malformed payload schema: never serve
            payload = payload or {}
            sym = payload.get("symbol") or rec.get("symbol")
            if symbol and sym != symbol:
                continue
            out.append({
                "record_id": record_id,
                "record_type": rtype,
                "symbol": sym,
                "reporting_period": (payload or {}).get("reporting_period"),
                "available_at": str(available_at),
                "source_validation_status": validation_status,
                "finality_status": finality_status,
                "payload": payload,
                "record": rec,
            })
        return {
            "as_of": as_of,
            "record_count": len(out),
            "record_types": sorted({r["record_type"] for r in out}),
            "records": out,
            "manifest_verified": True,
            "manifest_verification": verification,
            "production_eligible": False,
            "research_only": True,
        }
