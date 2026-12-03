"""Read-only, manifest-bound financial evidence query service.

Serves point-in-time-filtered fundamental_observation and valuation
records from the NEPSE evidence DuckDB store for the research dashboard
(Agent 9 contract: docs/AGENT2_FINANCIAL_DASHBOARD_CONTRACT_2026-12-04.md).

Guarantees:
- Read-only: opens DuckDB with read_only=True; no writes, no promotion.
- Manifest-bound: when a manifest path is supplied, the store file's
  SHA-256 must match the recorded digest before any record is served.
  Mismatch or missing manifest entry fails closed.
- Point-in-time: records are only returned when their authoritative
  ``available_at`` column is <= the requested ``as_of`` timestamp.
- Quarantine-preserving: payloads are returned verbatim, including
  ``quarantined_metrics`` and ``unavailable`` reason maps. Quarantined
  values are never merged into ``metrics``.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SUPPORTED_TYPES = {"fundamental_observation", "valuation"}

_MANIFEST_NAME = "artifact_manifest_f01.json"


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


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


class FinancialDataService:
    """Read-only PIT query service over the fundamentals evidence store."""

    def __init__(self, database_path: str | Path,
                 manifest_path: str | Path | None = None):
        self.database_path = Path(database_path)
        if not self.database_path.exists():
            raise FinancialDataServiceError("store_not_found")
        self.manifest_path = (Path(manifest_path) if manifest_path
                              else self._default_manifest())
        self._manifest: dict | None = None

    @staticmethod
    def _default_manifest() -> Path | None:
        # backend/app/financial_data_service.py -> evidence dir is a
        # sibling of backend/, i.e. repo_root/backend/../? The store
        # lives under backend/evidence/<dir>/; locate the manifest next
        # to the database file instead — handled in verify_manifest.
        return None

    def verify_manifest(self) -> dict:
        """Verify the store file digest against the artifact manifest.

        Returns the manifest entry; raises FinancialDataServiceError on
        any mismatch, missing file or absent entry (fail-closed).
        """
        manifest_file = self.manifest_path
        if manifest_file is None:
            # Default: manifest lives in <evidence_dir>/extracted/ next to
            # the database file's parent directory.
            for candidate in (self.database_path.parent / "extracted" / _MANIFEST_NAME,
                              self.database_path.parent / _MANIFEST_NAME):
                if candidate.exists():
                    manifest_file = candidate
                    break
            else:
                manifest_file = None
        if manifest_file is None or not Path(manifest_file).exists():
            raise FinancialDataServiceError("manifest_not_found")
        manifest = json.loads(Path(manifest_file).read_text())
        digests = manifest.get("artifact_sha256") or {}
        # Manifest keys are repo-relative; match by basename fallback.
        key = next((k for k in digests
                    if k.endswith(self.database_path.name)), None)
        if key is None:
            raise FinancialDataServiceError("store_not_in_manifest")
        actual = _sha256_file(self.database_path)
        if actual != digests[key]:
            raise FinancialDataServiceError("store_hash_mismatch")
        self._manifest = manifest
        return {"manifest": str(manifest_file), "store_key": key,
                "store_sha256": actual}

    @property
    def manifest_verified(self) -> bool:
        return self._manifest is not None

    def query(self, *, as_of: str,
              record_type: str | None = None,
              symbol: str | None = None,
              require_manifest: bool = True) -> dict:
        """Return PIT-filtered records. Read-only; fail-closed.

        ``as_of`` is an ISO-8601 timestamp; only records whose
        authoritative ``available_at`` <= as_of are returned.
        """
        cutoff = _parse_ts(as_of)
        if cutoff is None:
            raise FinancialDataServiceError("invalid_as_of")
        if record_type is not None and record_type not in SUPPORTED_TYPES:
            raise FinancialDataServiceError("unsupported_record_type")
        if require_manifest and not self.manifest_verified:
            self.verify_manifest()

        import duckdb  # local import: service is optional dependency
        con = duckdb.connect(str(self.database_path), read_only=True)
        try:
            clauses = ["available_at <= ?"]
            params: list[Any] = [cutoff]
            if record_type:
                clauses.append("record_type = ?")
                params.append(record_type)
            rows = con.execute(
                "SELECT record_id, record_type, record_json, available_at,"
                " source_validation_status, finality_status "
                "FROM normalized_evidence_records WHERE " +
                " AND ".join(clauses) +
                " ORDER BY available_at, record_id", params).fetchall()
        finally:
            con.close()

        out = []
        for (record_id, rtype, record_json, available_at,
             validation_status, finality_status) in rows:
            try:
                rec = json.loads(record_json)
            except (TypeError, ValueError):
                continue  # corrupt row: skip, never serve partial JSON
            payload = rec.get("payload") if isinstance(rec, dict) else None
            sym = (payload or {}).get("symbol") or rec.get("symbol")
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
            })
        return {
            "as_of": as_of,
            "record_count": len(out),
            "record_types": sorted({r["record_type"] for r in out}),
            "records": out,
            "manifest_verified": self.manifest_verified,
            "production_eligible": False,
            "research_only": True,
        }
