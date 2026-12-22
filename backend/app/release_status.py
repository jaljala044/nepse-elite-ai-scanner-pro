"""Unified canonical release-status read model (Agent 9 F03).

Single authoritative implementation consolidating the Agent-9 T10
flat read model and the Agent-8 L4 nested provider. Every field is
derived from actual artifacts — nothing is hardcoded to a successful
state. Missing inputs produce explicit ``UNKNOWN``/``UNAVAILABLE``
values with reasons, never fabricated numbers.

Sources (all optional, env-configured):

- ``NEPSE_STAGING_DB`` or ``NEPSE_RELEASE_STATUS_DB`` — DuckDB written
  by ``scripts/staging_release_refresh.py``: active/previous
  generation, per-generation manifest (views -> typed tables with
  digests), certification ledger eligibility, turnover sidecar and
  corroboration coverage. The two env names are aliases for the same
  file; ``NEPSE_STAGING_DB`` wins when both are set.
- ``NEPSE_RELEASE_EVIDENCE_DIR`` — directory containing producer
  evidence JSONs (owner decision package, P349/P350 crosswalk).
  Recognised filenames only.

App-side freshness comes from ``app.storage.IMPORTS`` (latest ingested
session) — reported separately from certified-session freshness.

Policy constants (``research_only``, ``production_recommendations``)
are statements of system policy, not data claims.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

UNKNOWN = "UNKNOWN"
UNAVAILABLE = "UNAVAILABLE"


def _unavailable(reason: str) -> dict[str, Any]:
    return {"status": UNAVAILABLE, "reason": reason}


def _q(con, sql, params=None):
    try:
        return con.execute(sql, params or []).fetchall()
    except Exception:
        return []


def _scalar(con, sql, params=None):
    rows = _q(con, sql, params)
    return rows[0][0] if rows else None


def _count(con, sql, params=None):
    v = _scalar(con, sql, params)
    try:
        return int(v)
    except (TypeError, ValueError):
        return UNKNOWN


def _find_view(con, needle: str, exclude: str = "") -> str | None:
    for (v,) in _q(con, "SELECT view_name FROM duckdb_views()"):
        if needle in v and (not exclude or exclude not in v):
            return v
    return None


def _manifest_views(con, bundle_id: str | None) -> dict:
    """views map {view_name: {table, columns, digest}} for a generation."""
    if not bundle_id:
        return {}
    row = _q(con, "SELECT manifest_json FROM staging_release_generations "
                  "WHERE bundle_id=?", [bundle_id])
    if not row or not row[0][0]:
        return {}
    try:
        return (json.loads(row[0][0]) or {}).get("views") or {}
    except (json.JSONDecodeError, TypeError):
        return {}


def _table_exists(con, name: str) -> bool:
    return _scalar(con, "SELECT count(*) FROM information_schema.tables "
                         "WHERE table_name=?", [name]) == 1 or \
        _scalar(con, "SELECT count(*) FROM duckdb_views() "
                     "WHERE view_name=?", [name]) == 1


def _db_status(db_path: str | None) -> dict[str, Any]:
    """All staging-DB-derived fields. Fail-closed: any failure leaves
    the affected fields UNAVAILABLE/UNKNOWN with a reason."""
    out: dict[str, Any] = {
        "staging_db": "not_connected",
        "active_generation": UNKNOWN,
        "previous_generation": UNKNOWN,
        "generation_updated_at": UNKNOWN,
        "imported_generations": 0,
        "generations": None,
        "latest_certified_session": UNKNOWN,
        "latest_eligible_session": UNKNOWN,
        "certification_coverage": UNKNOWN,
        "certification": _unavailable("no_db"),
        "eligible_records": UNKNOWN,
        "blocked_records": UNKNOWN,
        "authorized_records": UNKNOWN,
        "admitted_records": 0,
        "restricted_records": UNKNOWN,
        "quarantined_records": UNKNOWN,
        "turnover_coverage": _unavailable("no_db"),
        "pending_human_decisions": UNKNOWN,
        "ca_restrictions": UNKNOWN,
        "suspension_restrictions": UNKNOWN,
        "notes": [],
    }
    if not db_path:
        out["notes"].append("staging DB env unset — release generation "
                            "fields are not connected")
        return out
    path = Path(db_path).expanduser()
    if not path.is_file():
        out["staging_db"] = "missing"
        out["notes"].append(f"release status DB not found: {db_path}")
        return out
    try:
        import duckdb
        con = duckdb.connect(str(path), read_only=True)
    except Exception as exc:
        out["staging_db"] = "unreadable"
        out["notes"].append(f"release status DB unreadable: {exc}")
        return out
    try:
        out["staging_db"] = "connected"
        state = _q(con, "SELECT active_bundle, previous_bundle, "
                        "updated_at FROM staging_release_state WHERE id=1")
        if state:
            out["active_generation"] = state[0][0] or UNKNOWN
            out["previous_generation"] = state[0][1] or UNKNOWN
            out["generation_updated_at"] = state[0][2] or UNKNOWN
        generation_count = _count(
            con, "SELECT count(*) FROM staging_release_generations")
        out["imported_generations"] = generation_count
        if generation_count == UNKNOWN:
            out["notes"].append("generation_count_query_failed")

        # per-generation detail from stored manifests
        gens = {}
        for bid, manifest in _q(
                con, "SELECT bundle_id, manifest_json "
                     "FROM staging_release_generations"):
            try:
                views = (json.loads(manifest) or {}).get("views") or {}
                gens[bid] = {
                    "tables": len(views),
                    "rows": sum(
                        int((v.get("digest") or {}).get("count", 0))
                        for v in views.values())}
            except (json.JSONDecodeError, TypeError):
                gens[bid] = {"tables": None, "rows": None}
        if gens:
            out["generations"] = gens

        active = out["active_generation"]
        active_views = _manifest_views(con, active) \
            if active != UNKNOWN else {}

        # certification ledger: manifest view with an 'eligible' column,
        # else name-pattern discovery over live views
        ledger = None
        for name, info in active_views.items():
            cols = info.get("columns") or {}
            if "eligible" in cols and info.get("table"):
                ledger = info["table"]
                break
        if ledger is None:
            lv = _find_view(con, "canonical_record_certification_",
                            exclude="summary")
            if lv:
                ledger = lv
        if ledger and _table_exists(con, ledger):
            expected_ledger_rows = _count(
                con, f'SELECT count(*) FROM "{ledger}"')
            elig_rows = _q(con, f'SELECT eligible, count(*) FROM "{ledger}" '
                                "GROUP BY eligible")
            counts = {str(e): int(c) for e, c in elig_rows}
            total = sum(counts.values())
            if expected_ledger_rows == UNKNOWN or total != expected_ledger_rows:
                out["certification"] = _unavailable(
                    "certification_ledger_query_failed_or_incomplete")
                out["eligible_records"] = UNKNOWN
                out["blocked_records"] = UNKNOWN
            else:
                elig_rows = _q(con, f'SELECT eligible, count(*) FROM "{ledger}" '
                                    "GROUP BY eligible")
                counts = {str(e): int(c) for e, c in elig_rows}
                total = sum(counts.values())
                elig = counts.get("ELIGIBLE", 0)
                out["eligible_records"] = elig
                out["blocked_records"] = total - elig
                out["certification_coverage"] = f"{total} certification ledger rows"
                out["certification"] = {
                    "status": "OK", "ledger": ledger,
                    "ledger_rows": total,
                    "eligible_records": elig,
                    "blocked_or_unverified": total - elig}
                cols = {r[0] for r in _q(con, f'DESCRIBE "{ledger}"')}
                # Exact overlapping blocker counts across ALL ledger rows:
                # group certified records by their non-VERIFIED certification
                # dimensions so consumers see precise co-occurrence, never
                # assumed totals.
                blocker_dims = [d for d in (
                    "ca_clearance", "point_in_time",
                    "adjusted_series_eligible", "turnover_evidence",
                    "identity", "lifecycle", "session", "source_bytes",
                    "source_provenance", "admission_authority",
                    "raw_price_eligible", "raw_price_authenticated")
                    if d in cols]
                if blocker_dims:
                    dim_sql = ", ".join(f'"{d}"' for d in blocker_dims)
                    combos = _q(con, f'SELECT {dim_sql}, count(*) FROM '
                                   f'"{ledger}" GROUP BY {dim_sql} '
                                   "ORDER BY count(*) DESC")
                    out["certification"]["blocker_dimensions"] = blocker_dims
                    out["certification"]["blocker_overlap"] = [
                        {**{d: str(v) for d, v in zip(blocker_dims, row[:-1])},
                         "records": int(row[-1])}
                        for row in combos[:50]]
                    out["certification"]["blocker_overlap_total_combos"] = \
                        len(combos)
                if "trade_date" in cols:
                    td = _scalar(con, f'SELECT max(trade_date) FROM "{ledger}"')
                    if td is not None:
                        out["latest_certified_session"] = str(td)
                    latest_eligible = _scalar(
                        con, f'SELECT max(trade_date) FROM "{ledger}" '
                             "WHERE eligible='ELIGIBLE'")
                    if latest_eligible is not None:
                        out["latest_eligible_session"] = str(latest_eligible)
                if "ca_clearance" in cols:
                    out["ca_restrictions"] = _count(
                        con, f'SELECT count(*) FROM "{ledger}" WHERE '
                             "ca_clearance='UNVERIFIED'")
                if "lifecycle" in cols:
                    out["suspension_restrictions"] = _count(
                        con, f'SELECT count(*) FROM "{ledger}" WHERE '
                             "lifecycle<>'VERIFIED'")
    
        else:
            out["certification"] = _unavailable(
                "no_certification_ledger_view")

        # latest certified session from active ohlcv views when the
        # ledger carries no trade_date
        if out["latest_certified_session"] == UNKNOWN:
            best = None
            for name, info in active_views.items():
                if not name.startswith("ohlcv_") or not info.get("table"):
                    continue
                t = info["table"]
                if not _table_exists(con, t):
                    continue
                cols = {r[0] for r in _q(
                    con, "SELECT column_name FROM information_schema.columns"
                         " WHERE table_name=?", [t])}
                dc = "trade_date" if "trade_date" in cols else None
                if not dc:
                    continue
                v = _scalar(con, f'SELECT MAX("{dc}") FROM "{t}"')
                if v is not None and (best is None or str(v) > str(best)):
                    best = v
            if best is not None:
                out["latest_certified_session"] = str(best)

        # turnover: sidecar + corroboration views of the active generation
        tview = next((i.get("table") for n, i in active_views.items()
                      if "turnover" in n and i.get("table")), None)
        cview = next((i.get("table") for n, i in active_views.items()
                      if "corroboration" in n and i.get("table")), None)
        if tview is None:
            tv = _find_view(con, "turnover")
            tview = tv
        if cview is None:
            cv = _find_view(con, "corroboration")
            cview = cv
        to: dict[str, Any] = {"status": "OK"}
        if tview and _table_exists(con, tview):
            to["sidecar_rows"] = _count(con, f'SELECT count(*) FROM "{tview}"')
            to["sidecar_table"] = tview
            sidecar_info = next((info for name, info in active_views.items()
                                 if "turnover" in name
                                 and info.get("table") == tview), {})
            # This must be the original source-file digest, not the typed
            # table digest in the manifest.
            to["sidecar_source_sha256"] = (
                sidecar_info.get("source_sha256")
                if isinstance(sidecar_info, dict) else None)
        else:
            to["sidecar_rows"] = None
            to["sidecar_status"] = "absent_from_generation"
        if cview and _table_exists(con, cview):
            to["corroboration_rows"] = _count(
                con, f'SELECT count(*) FROM "{cview}"')
            to["corroboration_exact_agree"] = _count(
                con, f'SELECT count(*) FROM "{cview}" '
                     "WHERE verdict='EXACT_AGREE'")
        else:
            to["corroboration_status"] = "absent_from_generation"
        out["turnover_coverage"] = to

        held = _find_view(con, "held_records")
        if held and _table_exists(con, held):
            out["restricted_records"] = _count(
                con, f'SELECT count(*) FROM "{held}"')
            out["restricted_records_unit"] = "held_record_rows"
        dup = _find_view(con, "duplicate_groups")
        if dup and _table_exists(con, dup):
            out["quarantined_records"] = _count(
                con, f'SELECT count(*) FROM "{dup}"')
            out["quarantined_records_unit"] = "duplicate_groups"
        # pending human decisions: in-bundle held queue; owner decision
        # package counts are merged in by _evidence_status below
        if out["restricted_records"] != UNKNOWN:
            out["pending_human_decisions"] = {
                "held_records": out["restricted_records"],
                "status": "OK"}
    except Exception as exc:  # noqa: BLE001
        out["notes"].append(f"staging DB query failed: {exc}")
    finally:
        try:
            con.close()
        except Exception:  # noqa: BLE001
            pass
    return out


def _evidence_status(evd: str | None) -> dict[str, Any]:
    """Producer evidence: pending human decisions, certification layers,
    CA/suspension blockers. Fail-closed UNAVAILABLE when absent."""
    if not evd:
        return _unavailable("NEPSE_RELEASE_EVIDENCE_DIR_not_configured")
    root = Path(evd)
    if not root.is_dir():
        return _unavailable("evidence_dir_missing")
    out: dict[str, Any] = {"status": "OK", "sources": {}}
    cands = sorted(root.glob("*owner_decision_package*.json"))
    if cands:
        try:
            d = json.loads(cands[-1].read_text())
            if not isinstance(d, dict):
                raise ValueError("owner_decision_package_shape_invalid")
            dec = d.get("decisions")
            if (not isinstance(dec, list)
                    or any(not isinstance(item, dict) for item in dec)):
                raise ValueError("owner_decision_package_shape_invalid")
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
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            out["sources"]["owner_decisions"] = _unavailable(
                f"unreadable:{exc}")
    else:
        out["sources"]["owner_decisions"] = _unavailable(
            "decision_package_absent")
    cands = sorted(root.glob("*crosswalk*.json"))
    if cands:
        try:
            d = json.loads(cands[-1].read_text())
            layers = d.get("layer_counts") if isinstance(d, dict) else None
            if not isinstance(layers, dict):
                raise ValueError("crosswalk_layer_counts_shape_invalid")
            out["sources"]["certification_layers"] = {
                "file": cands[-1].name,
                "factual_completeness":
                    layers.get("factual_completeness") or {},
                "mandatory_certification":
                    layers.get("mandatory_certification") or {},
                "authorization":
                    layers.get("authorization") or {},
                "admission":
                    layers.get("admission") or {},
            }
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            out["sources"]["certification_layers"] = _unavailable(
                f"unreadable:{exc}")
    else:
        out["sources"]["certification_layers"] = _unavailable(
            "crosswalk_absent")
    cands = sorted(root.glob("*turnover_corroboration*verify*.json"))
    if cands:
        try:
            d = json.loads(cands[-1].read_text())
            sidecar = d.get("sidecar") if isinstance(d, dict) else None
            cov = d.get("coverage") if isinstance(d, dict) else None
            errors = d.get("errors") if isinstance(d, dict) else None
            if (not isinstance(sidecar, dict) or not isinstance(cov, dict)
                    or not isinstance(errors, list)):
                raise ValueError("turnover_corroboration_shape_invalid")
            out["sources"]["turnover_corroboration"] = {
                "file": cands[-1].name,
                "ok": d.get("ok"),
                "errors": errors,
                "sidecar_rows": sidecar.get("rows"),
                "sidecar_sha256": sidecar.get("sha256"),
                "corroborated_rows": cov.get("corroborated_rows"),
                "uncorroborated_sidecar_rows":
                    cov.get("uncorroborated_sidecar_rows"),
                "joined_exact": d.get("joined_exact"),
                "mismatched": d.get("mismatched"),
                "admitted_records": d.get("admitted_records"),
            }
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            out["sources"]["turnover_corroboration"] = _unavailable(
                f"unreadable:{exc}")
    else:
        out["sources"]["turnover_corroboration"] = _unavailable(
            "corroboration_verify_absent")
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


def build_release_status() -> dict[str, Any]:
    """Full unified release-status payload (canonical schema
    ``nepse-release-status/1``)."""
    db_path = (os.environ.get("NEPSE_STAGING_DB") or "").strip() or \
        (os.environ.get("NEPSE_RELEASE_STATUS_DB") or "").strip()
    staging = _db_status(db_path or None)
    evidence = _evidence_status(
        os.environ.get("NEPSE_RELEASE_EVIDENCE_DIR"))

    app_session = UNKNOWN
    try:
        from .storage import IMPORTS
        sessions = [i.get("latest_session") for i in IMPORTS
                    if i.get("latest_session")]
        if sessions:
            app_session = max(sessions)
    except Exception:
        pass

    # merge owner-decision pending counts into pending_human_decisions
    phd = staging.get("pending_human_decisions")
    ev_sources = evidence.get("sources", {}) or {}
    od = ev_sources.get("owner_decisions") \
        if evidence.get("status") == "OK" else None
    # reconcile turnover corroboration: external verify evidence vs the
    # active generation's sidecar (row count + declared sha256 binding)
    tc = ev_sources.get("turnover_corroboration") \
        if evidence.get("status") == "OK" else None
    tov = staging.get("turnover_coverage")
    if isinstance(tov, dict) and isinstance(tc, dict) \
            and tc.get("status") != UNAVAILABLE:
        tov = dict(tov)
        tov["corroboration_evidence"] = tc
        side_rows = tov.get("sidecar_rows")
        active_source_sha = tov.get("sidecar_source_sha256")
        evidence_source_sha = tc.get("sidecar_sha256")
        if not active_source_sha or not evidence_source_sha:
            tov["corroboration_status"] = (
                "evidence_unbound_active_sidecar_source_sha_missing")
        elif active_source_sha != evidence_source_sha:
            tov["corroboration_status"] = (
                "verified_external_evidence_source_sha256_mismatch")
        elif tc.get("ok") is True and side_rows is not None \
                and tc.get("sidecar_rows") == side_rows:
            tov["corroboration_status"] = (
                "verified_external_evidence_source_and_rows_match")
        elif tc.get("ok") is True:
            tov["corroboration_status"] = (
                "verified_external_evidence_row_count_mismatch")
        else:
            tov["corroboration_status"] = "corroboration_verify_failed"
        staging["turnover_coverage"] = tov
    if isinstance(phd, dict):
        phd = dict(phd)
        if isinstance(od, dict):
            phd["owner_decisions_pending"] = od.get("pending_defer")
            phd["owner_decisions_unresolved"] = od.get("unresolved")
        staging["pending_human_decisions"] = phd
    elif isinstance(od, dict) and od.get("status") != UNAVAILABLE:
        staging["pending_human_decisions"] = {
            "status": "OK",
            "held_records": staging.get("restricted_records"),
            "owner_decisions_pending": od.get("pending_defer"),
            "owner_decisions_unresolved": od.get("unresolved")}
    elif staging.get("restricted_records") == UNKNOWN:
        staging["pending_human_decisions"] = _unavailable(
            "owner_decision_evidence_unavailable")

    return {
        "schema": "nepse-release-status/1",
        "generated_by": "release_status.py (unified F03)",
        "research_only": True,
        "production_recommendations_enabled": False,
        "production_recommendations": "DISABLED",
        **staging,
        "authorized_reason": "no authenticated owner approvals exist "
                             "(NEPSE_OPERATOR_KEYRING absent by design)",
        "admitted_reason": "staging consumer contract rejects nonzero "
                           "admissions; real admission requires "
                           "owner-signed release gate",
        "certification_layers": (
            evidence.get("sources", {}).get("certification_layers")
            if evidence.get("status") == "OK"
            else _unavailable("no_evidence_dir")),
        "turnover_corroboration": (
            evidence.get("sources", {}).get("turnover_corroboration")
            if evidence.get("status") == "OK"
            else _unavailable("no_evidence_dir")),
        "blockers": evidence.get("blockers"),
        "owner_decisions": (
            evidence.get("sources", {}).get("owner_decisions")
            if evidence.get("status") == "OK"
            else _unavailable("no_evidence_dir")),
        "app_latest_ingest_session": app_session,
    }


def release_status() -> dict[str, Any]:
    """Alias kept for the legacy ``/v1/research/release-status`` mount —
    returns the identical unified payload (single service)."""
    return build_release_status()
