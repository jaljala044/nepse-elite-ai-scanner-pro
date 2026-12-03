"""Release-status read model for the PWA dashboard (T10).

Aggregates ACTUAL API-backed values only:

- ``NEPSE_RELEASE_STATUS_DB`` — the DuckDB written by
  ``scripts/staging_release_refresh.py --import-db``. When unset or
  unreadable, every release field reports ``not_connected``/UNKNOWN —
  nothing is hardcoded.
- App-side freshness from ``app.storage.IMPORTS`` (latest ingested
  session) — reported separately from certified-session freshness.

The staging DB exposes generation views named by sanitized CSV stem.
The certification ledger view is discovered by name pattern
(``canonical_record_certification_*`` excluding ``summary``); the
turnover sidecar by ``*turnover*``; held/quarantine counts come from
``held_records``/``duplicate_groups`` when present.
"""
from __future__ import annotations

import os
from pathlib import Path

UNKNOWN = "UNKNOWN"


def _q(con, sql, params=None):
    try:
        return con.execute(sql, params or []).fetchall()
    except Exception:
        return []


def _scalar(con, sql):
    rows = _q(con, sql)
    return rows[0][0] if rows else None


def _find_view(con, needle: str, exclude: str = "") -> str | None:
    for (v,) in _q(con, "SELECT view_name FROM duckdb_views()"):
        if needle in v and (not exclude or exclude not in v):
            return v
    return None


def build_release_status() -> dict:
    out = {
        "schema": "nepse-release-status/1",
        "research_only": True,
        "production_recommendations_enabled": False,
        "staging_db": "not_connected",
        "active_generation": UNKNOWN,
        "previous_generation": UNKNOWN,
        "generation_updated_at": UNKNOWN,
        "imported_generations": 0,
        "latest_certified_session": UNKNOWN,
        "certification_coverage": UNKNOWN,
        "eligible_records": UNKNOWN,
        "authorized_records": UNKNOWN,
        "admitted_records": UNKNOWN,
        "blocked_records": UNKNOWN,
        "restricted_records": UNKNOWN,
        "quarantined_records": UNKNOWN,
        "turnover_coverage": UNKNOWN,
        "pending_human_decisions": UNKNOWN,
        "ca_restrictions": UNKNOWN,
        "suspension_restrictions": UNKNOWN,
        "app_latest_ingest_session": UNKNOWN,
        "notes": [],
    }
    try:
        from .storage import IMPORTS
        sessions = [i.get("latest_session") for i in IMPORTS
                    if i.get("latest_session")]
        if sessions:
            out["app_latest_ingest_session"] = max(sessions)
    except Exception:
        pass

    db = os.getenv("NEPSE_RELEASE_STATUS_DB", "").strip()
    if not db:
        out["notes"].append("NEPSE_RELEASE_STATUS_DB unset — release "
                            "generation fields are not connected")
        return out
    path = Path(db).expanduser()
    if not path.is_file():
        out["staging_db"] = "missing"
        out["notes"].append(f"release status DB not found: {db}")
        return out
    try:
        import duckdb
        con = duckdb.connect(str(path), read_only=True)
    except Exception as e:
        out["staging_db"] = "unreadable"
        out["notes"].append(f"release status DB unreadable: {e}")
        return out
    try:
        out["staging_db"] = "connected"
        state = _q(con, "SELECT active_bundle, previous_bundle, "
                        "updated_at FROM staging_release_state WHERE id=1")
        if state:
            out["active_generation"] = state[0][0] or UNKNOWN
            out["previous_generation"] = state[0][1] or UNKNOWN
            out["generation_updated_at"] = state[0][2] or UNKNOWN
        out["imported_generations"] = int(_scalar(
            con, "SELECT count(*) FROM staging_release_generations") or 0)

        led = _find_view(con, "canonical_record_certification_",
                         exclude="summary")
        if led:
            elig = _q(con, f'SELECT eligible, count(*) FROM "{led}" '
                            "GROUP BY eligible")
            counts = {str(e): int(c) for e, c in elig}
            total = sum(counts.values())
            out["certification_coverage"] = (
                f"{total} certified rows" if total else "0")
            out["eligible_records"] = counts.get("ELIGIBLE", 0)
            out["blocked_records"] = counts.get("BLOCKED", 0)
            out["latest_certified_session"] = str(_scalar(
                con, f'SELECT max(trade_date) FROM "{led}"') or UNKNOWN)
            # dimension-level restriction counts (CA / suspension-adjacent)
            cols = {r[0] for r in _q(con, f'DESCRIBE "{led}"')}
            if "ca_clearance" in cols:
                out["ca_restrictions"] = int(_scalar(
                    con, f'SELECT count(*) FROM "{led}" WHERE '
                    "ca_clearance='UNVERIFIED'") or 0)
            # suspended/inactive lifecycle is a restriction signal
            if "lifecycle" in cols:
                out["suspension_restrictions"] = int(_scalar(
                    con, f'SELECT count(*) FROM "{led}" WHERE '
                    "lifecycle<>'VERIFIED'") or 0)
        held = _find_view(con, "held_records")
        if held:
            out["restricted_records"] = int(_scalar(
                con, f'SELECT count(*) FROM "{held}"') or 0)
        dup = _find_view(con, "duplicate_groups")
        if dup:
            qn = int(_scalar(con, f'SELECT count(*) FROM "{dup}"') or 0)
            out["quarantined_records"] = qn
        to = _find_view(con, "turnover")
        if to:
            out["turnover_coverage"] = int(_scalar(
                con, f'SELECT count(*) FROM "{to}"') or 0)
        # pending human decisions: held records awaiting review are the
        # only in-bundle decision queue; review-queue artifacts are not
        # part of the bundle contract -> report held count, UNKNOWN else
        if out["restricted_records"] == UNKNOWN:
            out["pending_human_decisions"] = UNKNOWN
        else:
            out["pending_human_decisions"] = out["restricted_records"]
        out["notes"].append(
            "admitted_records/authorized_records are bundle-manifest "
            "fields not stored in the staging DB; reported UNKNOWN "
            "rather than assumed")
    finally:
        con.close()
    return out
