"""Configuration-independent diagnostics for portfolio evidence runtime.

Reports the health of every fail-closed dependency the portfolio evidence
boundary relies on — without exposing secrets, paths contents or record
data. Used by startup diagnostics, the authenticated status endpoint and
ops CLIs (``python -m app.evidence_runtime_config``).

Statuses: ``configured`` (usable), ``unconfigured`` (feature unavailable,
fail-closed), ``invalid`` (configured but failed validation — also
fail-closed), ``error`` (unexpected failure while probing).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from . import evidence_store
from . import portfolio_evidence
from . import runtime_generation
from . import quarantine_guard


def _status(ok: bool, configured: bool, detail: str) -> dict:
    if not configured:
        state = "unconfigured"
    elif ok:
        state = "configured"
    else:
        state = "invalid"
    return {"status": state, "detail": detail}


def check_evidence_database(database_path=None) -> dict:
    """Probe the DuckDB evidence store connectivity and schema."""
    try:
        con = evidence_store._connect(database_path)
        try:
            con.execute("SELECT 1 FROM normalized_evidence_records LIMIT 1").fetchone()
            con.execute("SELECT 1 FROM source_captures LIMIT 1").fetchone()
        finally:
            con.close()
        return _status(True, True, "schema reachable")
    except Exception as exc:
        return {"status": "error", "detail": f"{type(exc).__name__}"}


def check_evidence_coverage(database_path=None) -> dict:
    """Count admitted evidence records by type so ops can see which
    optional dependencies (sector membership, broker identities,
    corporate actions) actually have data — zero counts are reported
    as unavailable, never as healthy (T04/AC-03)."""
    wanted = ("sector_membership", "broker_observation", "broker",
              "corporate_action")
    try:
        con = evidence_store._connect(database_path)
        try:
            rows = con.execute(
                "SELECT record_type, COUNT(*) FROM normalized_evidence_records "
                "WHERE record_type IN ('sector_membership',"
                " 'broker_observation','broker','corporate_action') "
                "GROUP BY record_type").fetchall()
        finally:
            con.close()
    except Exception as exc:
        return {"status": "error", "detail": f"{type(exc).__name__}"}
    counts = {str(rt): int(n) for rt, n in rows}
    return {
        "status": "configured",
        "detail": "admitted record counts by type",
        "counts": {rt: counts.get(rt, 0) for rt in wanted},
        "unavailable_types": [rt for rt in wanted
                              if counts.get(rt, 0) == 0],
    }


def check_quarantine_ledger() -> dict:
    """Validate the pinned quarantine overlay without loading record data."""
    path = os.getenv("NEPSE_QUARANTINE_LEDGER", "").strip()
    digest = os.getenv("NEPSE_QUARANTINE_LEDGER_SHA256", "").strip()
    if not path and not digest:
        return _status(False, False,
                       "no pinned ledger; verified valuations unavailable")
    if not path or not digest:
        return _status(False, True, "incomplete pin (path and sha256 required)")
    try:
        keys = quarantine_guard.runtime_quarantine_keys()
        if keys is None:
            return _status(False, True, "ledger resolved to empty configuration")
        return _status(True, True, f"{len(keys)} pinned exception keys")
    except Exception as exc:
        return _status(False, True, f"invalid: {type(exc).__name__}")


def _count_json_records(env_name: str, factory) -> tuple[bool, int]:
    records = portfolio_evidence._load_json_records(env_name, factory)
    if records is None:
        return False, -1
    return True, len(records)


def check_security_master() -> dict:
    # Route through the runtime loader so lifecycle snapshot validation
    # (duplicate/conflicting identities, overlapping intervals) applies
    # to diagnostics exactly as it does to valuation resolution.
    records = portfolio_evidence._load_security_master()
    if records is None:
        return _status(False, False,
                       "no master file; verified valuations unavailable")
    raw = portfolio_evidence._load_json_records(
        "NEPSE_SECURITY_MASTER_JSON",
        portfolio_evidence._security_master_factory)
    raw_flagged = sum(1 for r in (raw or [])
                      if getattr(r, "stable_id_verified", False)
                      or getattr(r, "effective_date_verified", False))
    prov_env = os.getenv(
        "NEPSE_SECURITY_MASTER_PROVENANCE_JSON", "").strip()
    if not records:
        # The loader rejected the artifact. When flagged records were
        # present, surface the precise authorization rejection reason
        # instead of a generic "invalid" (AC-03).
        result = _status(False, True, "configured but invalid or empty")
        if raw_flagged:
            prov_ok, reason = portfolio_evidence \
                ._security_master_provenance_check(raw or [])
            if not prov_ok:
                tier = (reason or "").split(":", 1)[0]
                result["authorization"] = (
                    "authorization_unavailable" if tier ==
                    "authorization_unavailable" else "authorization_rejected")
                result["authorization_reason"] = reason or "unknown"
                result["verified_flag_count"] = raw_flagged
        return result
    flagged = sum(1 for r in records
                  if r.stable_id_verified or r.effective_date_verified)
    if flagged == 0:
        authorization = "review_only"
    elif prov_env:
        # The loader only returns flagged records when the pinned
        # provenance sidecar validated — independently_authorized is
        # therefore an actual authorization result, not a flag echo.
        authorization = "independently_authorized"
    else:
        authorization = "flags_without_provenance_pin"
    result = _status(True, True,
                     f"{len(records)} effective-dated identities")
    result["verified_flag_count"] = flagged
    result["authorization"] = authorization
    result["admission_binding"] = (
        "not_required" if flagged == 0 else
        "bound" if authorization == "independently_authorized"
        else "absent")
    return result


def check_corporate_actions() -> dict:
    configured, count = _count_json_records(
        "NEPSE_CORPORATE_ACTIONS_JSON", portfolio_evidence._corporate_action_factory)
    if not configured:
        return _status(True, False, "optional; corporate-action status unavailable")
    if count < 0:
        return _status(False, True, "configured but invalid")
    return _status(True, True, f"{count} action records")


def check_notification_transports() -> dict:
    """Report adapter configuration presence only — never credential values."""
    from . import portfolio_notifications as notifications
    out = {}
    for channel in sorted(notifications.CHANNELS):
        adapter = notifications._ADAPTERS.get(channel)
        try:
            configured = bool(adapter and adapter.configured())
        except Exception:
            configured = False
        env_name = {"email": "NEPSE_SMTP_CONFIG", "sms": "NEPSE_SMS_CONFIG",
                    "push": "NEPSE_PUSH_CONFIG"}[channel]
        transport = "unconfigured"
        if configured:
            cfg = notifications._env_json(env_name)
            transport = str(cfg.get("transport", "webhook" if channel != "email" else "smtp"))
        out[channel] = {"configured": configured, "transport": transport}
    return out


def diagnose(database_path=None) -> dict:
    """Full runtime evidence diagnostic; safe to expose to authenticated ops."""
    db = check_evidence_database(database_path)
    quarantine = check_quarantine_ledger()
    master = check_security_master()
    return {
        "evidence_database": db,
        "quarantine_ledger": quarantine,
        "security_master": master,
        "corporate_actions": check_corporate_actions(),
        "evidence_coverage": check_evidence_coverage(database_path),
        "notification_transports": check_notification_transports(),
        "runtime_generation": runtime_generation.generation_status(),
        "valuation_ready": all(
            check["status"] == "configured"
            for check in (db, quarantine, master)),
        "policy": "fail_closed_no_verified_valuation_without_all_dependencies",
    }


def main() -> int:
    print(json.dumps(diagnose(), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
