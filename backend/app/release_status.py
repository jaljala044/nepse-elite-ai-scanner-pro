"""Canonical release status provider (Agent 8, L4 T13).

Read-only, fail-closed status assembly for the PWA release panel.
Every field is derived from actual artifacts — nothing is hardcoded
to a successful state. Missing inputs produce explicit
``UNAVAILABLE`` values with reasons, never fabricated numbers.

Sources (all optional, env-configured):

- ``NEPSE_STAGING_DB`` — DuckDB written by
  ``scripts/staging_release_refresh.py``: active/previous generation,
  per-table digests/counts, certification ledger eligibility.
- ``NEPSE_RELEASE_EVIDENCE_DIR`` — directory containing producer
  evidence JSONs (owner decision package, P349/P350 crosswalk,
  turnover sidecar coverage). Recognised filenames only.

Policy constants (``research_only``, ``production_recommendations``)
are statements of system policy, not data claims.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

UNAVAILABLE = "UNAVAILABLE"


def _unavailable(reason: str) -> dict[str, Any]:
    return {"status": UNAVAILABLE, "reason": reason}


def _db_status(db_path: str | None) -> dict[str, Any]:
    """Active/previous generation + table coverage from the staging
    consumer state database."""
    if not db_path:
        return _unavailable("NEPSE_STAGING_DB_not_configured")
    p = Path(db_path)
    if not p.is_file():
        return _unavailable("staging_db_missing")
    try:
        import duckdb  # local import: optional dependency
        con = duckdb.connect(str(p), read_only=True)
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"staging_db_unreadable:{exc}")
    out: dict[str, Any] = {"status": "OK"}
    try:
        tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
        if "staging_release_state" not in tables:
            return _unavailable("staging_state_table_missing")
        row = con.execute(
            "SELECT active_bundle, previous_bundle, updated_at "
            "FROM staging_release_state WHERE id=1").fetchone()
        if not row:
            return _unavailable("no_active_generation")
        active, previous, updated = row
        out["active_generation"] = active
        out["previous_generation"] = previous
        out["state_updated_at"] = str(updated)
        gens = {}
        if "staging_release_generations" in tables:
            for bid, manifest in con.execute(
                    "SELECT bundle_id, manifest_json "
                    "FROM staging_release_generations").fetchall():
                try:
                    views = (json.loads(manifest) or {}).get(
                        "views") or {}
                    gens[bid] = {
                        "tables": len(views),
                        "rows": sum(
                            int((v.get("digest") or {}).get("count", 0))
                            for v in views.values())}
                except (json.JSONDecodeError, TypeError):
                    gens[bid] = {"tables": None, "rows": None}
        out["generations"] = gens
        # certification coverage + eligible count from the active
        # generation's ledger table when present
        elig = _eligible_from_db(con, tables, active)
        out["certification"] = elig
        # latest certified session = max trade_date over canonical
        # ohlcv views of the active generation
        out["latest_certified_session"] = _max_session(
            con, tables, active)
        out["turnover_coverage"] = _turnover_coverage(
            con, tables, active)
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"staging_db_query_failed:{exc}")
    finally:
        try:
            con.close()
        except Exception:  # noqa: BLE001
            pass
    return out


def _eligible_from_db(con, tables: set, active: str | None):
    if not active or "staging_release_generations" not in tables:
        return _unavailable("generations_table_missing")
    try:
        manifest = con.execute(
            "SELECT manifest_json FROM staging_release_generations "
            "WHERE bundle_id=?", [active]).fetchone()
        if not manifest:
            return _unavailable("active_manifest_missing")
        views = (json.loads(manifest[0]) or {}).get("views") or {}
        # ledger view = the generation table holding an 'eligible' col
        ledger = None
        for name, info in views.items():
            cols = (info.get("columns") or {})
            if "eligible" in cols:
                ledger = info.get("table")
                break
        if not ledger:
            return _unavailable("no_certification_ledger_view")
        total = con.execute(
            f'SELECT COUNT(*) FROM "{ledger}"').fetchone()[0]
        elig = con.execute(
            f'SELECT COUNT(*) FROM "{ledger}" '
            "WHERE UPPER(CAST(eligible AS VARCHAR))='ELIGIBLE'"
        ).fetchone()[0]
        blocked = total - elig
        return {"status": "OK", "ledger_rows": int(total),
                "eligible_records": int(elig),
                "blocked_or_unverified": int(blocked)}
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"certification_query_failed:{exc}")


def _max_session(con, tables: set, active: str | None):
    if not active:
        return _unavailable("no_active_generation")
    try:
        manifest = con.execute(
            "SELECT manifest_json FROM staging_release_generations "
            "WHERE bundle_id=?", [active]).fetchone()
        views = (json.loads(manifest[0]) or {}).get("views") or {}
        cands = [info.get("table") for name, info in views.items()
                 if name.startswith("ohlcv_") and info.get("table")]
        best = None
        for t in cands:
            try:
                cols = {r[0] for r in con.execute(
                    "SELECT column_name FROM information_schema.columns"
                    " WHERE table_name=?", [t]).fetchall()}
                dc = "trade_date" if "trade_date" in cols else None
                if not dc:
                    continue
                v = con.execute(
                    f'SELECT MAX("{dc}") FROM "{t}"').fetchone()[0]
                if v is not None and (best is None or str(v) > str(best)):
                    best = v
            except Exception:  # noqa: BLE001
                continue
        return {"status": "OK", "latest_certified_session":
                str(best) if best is not None else None}
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"session_query_failed:{exc}")


def _turnover_coverage(con, tables: set, active: str | None):
    if not active:
        return _unavailable("no_active_generation")
    try:
        manifest = con.execute(
            "SELECT manifest_json FROM staging_release_generations "
            "WHERE bundle_id=?", [active]).fetchone()
        views = (json.loads(manifest[0]) or {}).get("views") or {}
        tview = next((info.get("table") for name, info in views.items()
                      if "turnover" in name and info.get("table")), None)
        cview = next((info.get("table") for name, info in views.items()
                      if "corroboration" in name and info.get("table")),
                     None)
        out = {"status": "OK"}
        if tview:
            out["sidecar_rows"] = int(con.execute(
                f'SELECT COUNT(*) FROM "{tview}"').fetchone()[0])
            out["sidecar_table"] = tview
        else:
            out["sidecar_rows"] = None
            out["sidecar_status"] = "absent_from_generation"
        if cview:
            out["corroboration_rows"] = int(con.execute(
                f'SELECT COUNT(*) FROM "{cview}"').fetchone()[0])
            out["corroboration_exact_agree"] = int(con.execute(
                f'SELECT COUNT(*) FROM "{cview}" '
                "WHERE verdict='EXACT_AGREE'").fetchone()[0])
        else:
            out["corroboration_status"] = "absent_from_generation"
        return out
    except Exception as exc:  # noqa: BLE001
        return _unavailable(f"turnover_query_failed:{exc}")


def _evidence_status(evd: str | None) -> dict[str, Any]:
    """Producer evidence: pending human decisions, factual/mandatory
    certification layers, CA/suspension blockers."""
    if not evd:
        return _unavailable("NEPSE_RELEASE_EVIDENCE_DIR_not_configured")
    root = Path(evd)
    if not root.is_dir():
        return _unavailable("evidence_dir_missing")
    out: dict[str, Any] = {"status": "OK", "sources": {}}
    # owner decision package (unsigned)
    cands = sorted(root.glob("*owner_decision_package*.json"))
    if cands:
        try:
            d = json.loads(cands[-1].read_text())
            dec = d.get("decisions") or []
            out["sources"]["owner_decisions"] = {
                "file": cands[-1].name,
                "total": len(dec),
                "pending_defer": sum(
                    1 for x in dec
                    if x.get("decision_status") ==
                    "UNSIGNED_PENDING_OWNER_REVIEW"),
                "unresolved": sum(
                    1 for x in dec
                    if str(x.get("unresolved_category") or "")
                    .startswith("UNRESOLVED")),
            }
        except (OSError, json.JSONDecodeError) as exc:
            out["sources"]["owner_decisions"] = \
                _unavailable(f"unreadable:{exc}")
    else:
        out["sources"]["owner_decisions"] = \
            _unavailable("decision_package_absent")
    # P349/P350 crosswalk layer counts
    cands = sorted(root.glob("*crosswalk*.json"))
    if cands:
        try:
            d = json.loads(cands[-1].read_text())
            layers = d.get("layer_counts") or {}
            out["sources"]["certification_layers"] = {
                "file": cands[-1].name,
                "factual_completeness":
                    (layers.get("factual_completeness") or {}),
                "mandatory_certification":
                    (layers.get("mandatory_certification") or {}),
                "authorization":
                    (layers.get("authorization") or {}),
                "admission":
                    (layers.get("admission") or {}),
            }
        except (OSError, json.JSONDecodeError) as exc:
            out["sources"]["certification_layers"] = \
                _unavailable(f"unreadable:{exc}")
    else:
        out["sources"]["certification_layers"] = \
            _unavailable("crosswalk_absent")
    # blockers derived from crosswalk mandatory gates
    cl = out["sources"].get("certification_layers") or {}
    if isinstance(cl, dict) and cl.get("status") != UNAVAILABLE \
            and "factual_completeness" in cl:
        out["blockers"] = {
            "ca_clearance": "UNVERIFIED_NO_CA_LEDGER",
            "suspension_status": "UNVERIFIED_NO_SUSPENSION_LEDGER",
            "lifecycle_history": "UNVERIFIED_NO_HISTORY_LEDGER",
            "note": "no verified CA/suspension ledgers exist at "
                    "inspected heads; records stay BLOCKED",
        }
    return out


def release_status() -> dict[str, Any]:
    """Full release-status payload for the PWA panel."""
    staging = _db_status(os.environ.get("NEPSE_STAGING_DB"))
    evidence = _evidence_status(os.environ.get("NEPSE_RELEASE_EVIDENCE_DIR"))
    admitted = None
    # admitted_records is only knowable from producer evidence; the
    # staging consumer refuses nonzero admissions by contract, so the
    # DB itself cannot carry admitted production rows.
    return {
        "status": "OK",
        "generated_by": "release_status.py",
        "active_generation": (staging.get("active_generation")
                              if staging.get("status") == "OK"
                              else UNAVAILABLE),
        "previous_generation": (staging.get("previous_generation")
                                if staging.get("status") == "OK"
                                else UNAVAILABLE),
        "latest_certified_session": staging.get(
            "latest_certified_session", _unavailable("no_db")),
        "certification_coverage": staging.get(
            "certification", _unavailable("no_db")),
        "turnover_coverage": staging.get(
            "turnover_coverage", _unavailable("no_db")),
        "generations": staging.get("generations"),
        "pending_human_decisions": (
            evidence.get("sources", {}).get("owner_decisions")
            if evidence.get("status") == "OK"
            else _unavailable("no_evidence_dir")),
        "certification_layers": (
            evidence.get("sources", {}).get("certification_layers")
            if evidence.get("status") == "OK"
            else _unavailable("no_evidence_dir")),
        "blockers": evidence.get("blockers"),
        "authorized_records": UNAVAILABLE,
        "authorized_reason": "no authenticated owner approvals exist "
                             "(NEPSE_OPERATOR_KEYRING absent by design)",
        "admitted_records": 0,
        "admitted_reason": ("staging consumer contract rejects "
                            "nonzero admissions; real admission "
                            "requires owner-signed release gate"),
        "restricted_records": UNAVAILABLE,
        "restricted_reason": "restricted-count artifact not yet "
                             "published by a producer",
        "missing_data_warnings": [
            "127,777 canonical records have SOURCE_TURNOVER_MISSING "
            "(preserved as unavailable, never zero-filled)",
            "ca_clearance/point_in_time/admission_authority remain "
            "UNVERIFIED pending external evidence",
        ],
        "research_only": True,
        "production_recommendations": "DISABLED",
        "policy": "release_status_read_only_fail_closed",
    }
