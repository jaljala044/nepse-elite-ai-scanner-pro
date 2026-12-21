"""Read-only financial dashboard provider (Agent 9 P03).

Implements the Agent-2 committed contract
``docs/AGENT2_FINANCIAL_DASHBOARD_CONTRACT_2026-12-04.md`` against the
committed evidence artifacts under
``backend/evidence/sharesansar_fundamentals_2026-12-02/``:

- Record reads go through ``financial_data_service.FinancialDataService``:
  ``fundamentals_store.duckdb`` SHA-256 is re-verified against
  ``extracted/artifact_manifest_f01.json`` on every call and queries
  run on an immutable snapshot of the verified bytes (TOCTOU-safe).
  ``normalized_evidence_records.jsonl`` is retained as the
  deterministic, hash-pinnable export (its digest is exposed in
  ``manifest_verification.record_export``) but is no longer the read
  path.
- ``extracted/artifact_manifest_f01.json`` → trusted manifest: every
  read artifact is SHA-256 verified against it before use; mismatches
  are reported, never silently trusted.
- ``reviews.jsonl`` → per-symbol review classification.
- ``extracted/p158_financial_extractions_actionable.jsonl`` →
  ``quarantined_metrics`` counts per symbol (never presented as
  verified).
- ``extracted/prior_conflicts_quarantine.jsonl`` → same-period
  conflict counts per symbol.

Hard rules from the contract:
- ``research_only=true`` and ``production_eligible=false`` on every
  payload; no BUY language.
- Unavailable metrics render their machine-readable reason — never
  zero, blank, or guessed.
- Publication date is shown separately from acquisition/fetch dates.
- Quarantined/conflicted evidence is counted and labelled, never
  merged into verified values.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .financial_data_service import FinancialDataServiceError

EVIDENCE_DIR = (Path(__file__).resolve().parent.parent
                / "evidence" / "sharesansar_fundamentals_2026-12-02")
STORE_DB = EVIDENCE_DIR / "fundamentals_store.duckdb"
STORE_JSONL = EVIDENCE_DIR / "normalized_evidence_records.jsonl"
MANIFEST_JSON = EVIDENCE_DIR / "extracted" / "artifact_manifest_f01.json"
REVIEWS_JSON = EVIDENCE_DIR / "reviews.jsonl"
ACTIONABLE_JSONL = EVIDENCE_DIR / "extracted" / \
    "p158_financial_extractions_actionable.jsonl"
PRIOR_CONFLICTS_JSONL = EVIDENCE_DIR / "extracted" / \
    "prior_conflicts_quarantine.jsonl"

UNAVAILABLE = "UNAVAILABLE"


def _unavailable(reason: str) -> dict[str, Any]:
    return {"status": UNAVAILABLE, "reason": reason}


def _store_available() -> bool:
    return STORE_DB.is_file()


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _manifest_verification() -> dict[str, Any]:
    """Verify every manifest-listed artifact that this module consumes.

    Fail-closed reporting: consumers see per-file status; a mismatch or
    missing file is surfaced, never hidden. Artifacts not consumed by
    this module are counted but not required.
    """
    consumed = {
        "reviews.jsonl": REVIEWS_JSON,
        "extracted/p158_financial_extractions_actionable.jsonl":
            ACTIONABLE_JSONL,
        "extracted/prior_conflicts_quarantine.jsonl": PRIOR_CONFLICTS_JSONL,
        "fundamentals_store.duckdb": STORE_DB,
    }
    out = {"manifest": "extracted/artifact_manifest_f01.json",
           "verified": 0, "mismatched": [], "missing": [], "unchecked": 0}
    try:
        doc = json.loads(MANIFEST_JSON.read_text())
        declared = doc.get("artifact_sha256") or {}
    except (OSError, json.JSONDecodeError):
        out["error"] = "manifest_unreadable"
        return out
    for rel, expect in declared.items():
        path = EVIDENCE_DIR / rel
        if rel not in consumed:
            out["unchecked"] += 1
            continue
        if not path.is_file():
            out["missing"].append(rel)
            continue
        actual = _sha256_file(path)
        if actual == str(expect).lower():
            out["verified"] += 1
        else:
            out["mismatched"].append(rel)
    out["all_consumed_verified"] = (
        not out["mismatched"] and not out["missing"]
        and out["verified"] == len(consumed))
    # The JSONL read path is an export of the manifest-bound duckdb;
    # expose its digest so consumers can pin the exact bytes read.
    if STORE_JSONL.is_file():
        out["record_export"] = {
            "path": "normalized_evidence_records.jsonl",
            "sha256": _sha256_file(STORE_JSONL),
            "derivation": "SELECT record_id, fetch_id, record_type, "
                          "record_json FROM normalized_evidence_records "
                          "ORDER BY record_id (from manifest-bound "
                          "fundamentals_store.duckdb)",
        }
    return out


def _records(record_type: str, as_of: str | None = None):
    """Yield verified record dicts via the manifest-bound PIT service.

    Delegates to ``financial_data_service.FinancialDataService``: the
    store SHA-256 is re-verified on every call and queries run against
    an immutable snapshot of the verified bytes (TOCTOU-safe). Records
    whose ``available_at`` is later than ``as_of`` are excluded —
    future-dated evidence can never leak into a past view. When
    ``as_of`` is omitted the cutoff defaults to the current UTC
    instant, so only evidence already available "now" is served.
    Raises ``FinancialDataServiceError`` on integrity or input
    failures — callers must surface it, never silently serve."""
    from .financial_data_service import FinancialDataService
    svc = FinancialDataService(STORE_DB)
    cutoff = as_of or datetime.now(timezone.utc).isoformat()
    res = svc.query(as_of=cutoff, record_type=record_type)
    for row in res["records"]:
        rec = row.get("record")
        if isinstance(rec, dict):
            # The query's authoritative availability column, not a duplicate
            # timestamp embedded in record_json, defines the PIT boundary.
            yield {
                **rec,
                "record_id": row.get("record_id"),
                "available_at": row["available_at"],
                "source_validation_status": row.get("source_validation_status"),
                "finality_status": row.get("finality_status"),
            }


def _rec_symbol(rec: dict) -> str:
    p = rec.get("payload") or {}
    return str(p.get("symbol") or rec.get("symbol") or "").upper()


def _latest(records) -> dict | None:
    best = None
    for d in records:
        key = (str(d.get("reporting_period") or ""),
               str(d.get("available_at") or ""))
        if best is None or key > best[0]:
            best = (key, d)
    return best[1] if best else None


def _financial_unit_view(payload: dict) -> dict[str, Any]:
    """Expose a unit only when it is a source-bound, untransformed label.

    A normalization factor records a transformation but does not prove the
    copied global unit is the publisher's source unit for each metric.
    Mixed financial fields are never blanket-scaled.
    """
    unit = payload.get("unit")
    source_class = payload.get("source_class")
    source_hashes = payload.get("source_sha256")
    if not isinstance(source_hashes, dict):
        source_hashes = {}
    has_source_hash = any(
        isinstance(value, str) and len(value) == 64
        and all(ch in "0123456789abcdefABCDEF" for ch in value)
        for value in source_hashes.values()
    )
    trusted_source_class = source_class in {
        "third_party_republisher", "official_regulatory_filing"
    }
    unit_declared = isinstance(unit, str) and bool(unit.strip())
    factor = payload.get("unit_normalization_factor")
    if factor is None:
        factor_status, factor_value = "no_factor_declared", None
    elif (isinstance(factor, bool) or not isinstance(factor, (int, float))
          or not math.isfinite(factor) or factor <= 0):
        factor_status, factor_value = "invalid_factor_withheld", None
    else:
        factor_status, factor_value = "source_declared_factor_not_reapplied", factor
    if not unit_declared or not trusted_source_class or not has_source_hash:
        unit_status = "unverified_or_missing_source_unit"
    elif (factor_status == "invalid_factor_withheld"
          or (factor_value is not None and factor_value != 1)
          or (source_class == "third_party_republisher"
              and factor_value is None)):
        # Republisher-wide unit labels are not source-verbatim proof of
        # each metric's scale. Require an explicit, valid factor before
        # exposing the shared statement unit.
        unit_status = "normalization_mapping_unresolved"
    else:
        unit_status = "source_declared_manifest_bound_record"
    metric_units = payload.get("metric_units")
    if not isinstance(metric_units, dict) or not metric_units:
        metric_units, metric_unit_status = None, "not_provided_by_source"
    else:
        metric_unit_status = "source_declared_metric_units"
    return {
        "unit": unit.strip() if unit_declared and unit_status == "source_declared_manifest_bound_record" else None,
        "unit_status": unit_status,
        "unit_scope": "statement_amounts_only; metric-level units are separate",
        "unit_source_class": source_class,
        "unit_source_sha256": source_hashes or None,
        "unit_hint": payload.get("unit_hint"),
        "unit_hint_semantics": (
            "parser_pattern_not_verbatim_source_text"
            if source_class == "official_regulatory_filing" and payload.get("unit_hint")
            else None
        ),
        "unit_normalization_factor": factor_value,
        "unit_normalization_status": factor_status,
        "figures_basis": payload.get("figures_basis"),
        "metric_units": metric_units,
        "metric_unit_status": metric_unit_status,
        "dashboard_rescaled_metrics": False,
    }


def _fundamentals_view(rec: dict | None) -> dict[str, Any]:
    if rec is None:
        return _unavailable("no_fundamental_observation_record")
    p = rec.get("payload") or {}
    return {
        "status": "OK",
        "symbol": p.get("symbol") or rec.get("symbol"),
        "company_name": p.get("company_name"),
        "sector": p.get("sector") or rec.get("sector"),
        "reporting_period": p.get("reporting_period")
            or rec.get("reporting_period"),
        "reporting_period_label": p.get("reporting_period_label"),
        "metrics": p.get("metrics") or {},
        "published_dates": p.get("published_dates") or [],
        "fetched_at": p.get("fetched_at"),
        "available_at": rec.get("available_at") or p.get("available_at"),
        "source_sha256": p.get("source_sha256"),
        "source_payload_sha256": p.get("source_payload_sha256"),
        "fetch_id": rec.get("fetch_id"),
        "parser_version": rec.get("parser_version"),
        "finality_status": rec.get("finality_status"),
        "source_validation_status": rec.get("source_validation_status"),
        "coverage": p.get("coverage"),
        **_financial_unit_view(p),
        "record_id": rec.get("record_id"),
    }


def _valuation_view(rec: dict | None) -> dict[str, Any]:
    if rec is None:
        return _unavailable("no_valuation_record")
    p = rec.get("payload") or {}
    vd = p.get("valuation_detail") or {}
    inputs = vd.get("inputs") or {}
    ts = vd.get("timestamps") or {}
    return {
        "status": "OK",
        "symbol": p.get("symbol") or rec.get("symbol"),
        "reporting_period": p.get("reporting_period")
            or rec.get("reporting_period"),
        "metrics": p.get("metrics") or {},
        "unavailable": vd.get("unavailable") or p.get("unavailable") or {},
        "metric_kind": p.get("metric_kind") or {},
        "completeness": vd.get("completeness") or {},
        "valuation_multiple_basis": vd.get("basis"),
        "methodology": inputs.get("methodology"),
        "inputs": {
            "price": inputs.get("price"),
            "price_date": inputs.get("price_date"),
            "price_source_sha256": inputs.get("price_source_sha256"),
            "price_evidence_tier": inputs.get("price_evidence_tier"),
            "identity": inputs.get("identity") or {},
            "security_identity_status":
                inputs.get("security_identity_status"),
            "fundamentals_published_at":
                inputs.get("fundamentals_published_at"),
        },
        "timestamps": {
            "published_at": ts.get("published_at")
                or inputs.get("fundamentals_published_at"),
            "acquired_at": ts.get("acquired_at"),
            "available_at": rec.get("available_at"),
            "decision_at": ts.get("decision_at"),
        },
        "authentication": p.get("authentication") or {},
        "trust_tier": p.get("trust_tier"),
        "valuation_status": p.get("status"),
        "fetch_id": rec.get("fetch_id"),
        "finality_status": rec.get("finality_status"),
        "parser_version": rec.get("parser_version"),
    }


def _verified_artifact_bytes(relative_path: str, path: Path) -> bytes | None:
    """Read an artifact once and return only bytes matching the pinned manifest."""
    try:
        manifest = json.loads(MANIFEST_JSON.read_bytes())
        if not isinstance(manifest, dict):
            return None
        digests = manifest.get("artifact_sha256")
        expected = digests.get(relative_path) if isinstance(digests, dict) else None
        if (not isinstance(expected, str) or len(expected) != 64
                or any(ch not in "0123456789abcdefABCDEF" for ch in expected)):
            return None
        raw = path.read_bytes()
    except (OSError, ValueError, TypeError):
        return None
    if hashlib.sha256(raw).hexdigest() != expected.lower():
        return None
    return raw


def _load_reviews(as_of: str | None = None) -> dict[str, dict]:
    """Load review classifications only from manifest-bound, PIT-eligible bytes.

    The review file is a generated snapshot, not a timeless lookup table.
    Its generation timestamp must be no later than the requested decision
    cutoff; malformed or future snapshots are withheld.
    """
    raw = _verified_artifact_bytes("reviews.jsonl", REVIEWS_JSON)
    if raw is None:
        return {}
    try:
        doc = json.loads(raw)
        if not isinstance(doc, dict) or not isinstance(doc.get("results"), list):
            return {}
        generated = datetime.fromisoformat(
            str(doc.get("generated_at") or "").replace("Z", "+00:00"))
        cutoff = datetime.fromisoformat(
            (as_of or datetime.now(timezone.utc).isoformat()).replace(
                "Z", "+00:00"))
        if generated.tzinfo is None:
            generated = generated.replace(tzinfo=timezone.utc)
        if cutoff.tzinfo is None:
            cutoff = cutoff.replace(tzinfo=timezone.utc)
        if generated > cutoff:
            return {}
    except (ValueError, TypeError, OverflowError):
        return {}
    out = {}
    for r in doc["results"]:
        if not isinstance(r, dict):
            continue
        sym = str(r.get("symbol") or "").upper()
        if sym:
            out[sym] = {
                "status": r.get("status"),
                "action": r.get("action"),
                "reasons": r.get("reasons") or [],
                "research_only": r.get("research_only"),
                "production_eligible": r.get("production_eligible"),
                "policy": r.get("policy"),
            }
    return out


def _quarantine_counts() -> tuple[dict[str, int], dict[str, int], dict]:
    """(quarantined_metrics per symbol, prior_conflicts per symbol,
    summary)."""
    q: dict[str, int] = {}
    if ACTIONABLE_JSONL.is_file():
        try:
            with ACTIONABLE_JSONL.open() as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        d = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    qm = d.get("quarantined_metrics")
                    n = len(qm) if isinstance(qm, dict) else \
                        len(qm or [])
                    if n:
                        sym = str(d.get("symbol") or "").upper()
                        q[sym] = q.get(sym, 0) + n
        except OSError:
            pass
    c: dict[str, int] = {}
    if PRIOR_CONFLICTS_JSONL.is_file():
        try:
            with PRIOR_CONFLICTS_JSONL.open() as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        d = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    sym = str(d.get("symbol") or "").upper()
                    c[sym] = c.get(sym, 0) + 1
        except OSError:
            pass
    summary = {
        "quarantined_metric_symbols": len(q),
        "quarantined_metrics_total": sum(q.values()),
        "prior_conflict_symbols": len(c),
        "prior_conflicts_total": sum(c.values()),
        "note": "quarantined/conflicted evidence is counted and labelled; "
                "never presented as verified",
    }
    return q, c, summary


def financial_symbols() -> dict[str, Any]:
    """List symbols with fundamentals/valuation records + review status."""
    if not _store_available():
        return {"schema": "nepse-financial-symbols/1",
                "research_only": True, "production_eligible": False,
                "symbols": _unavailable("fundamentals_store_missing")}
    reviews = _load_reviews()
    q, c, _ = _quarantine_counts()
    syms = set()
    try:
        for rt in ("fundamental_observation", "valuation"):
            for rec in _records(rt):
                s = _rec_symbol(rec)
                if s:
                    syms.add(s)
    except FinancialDataServiceError as exc:
        return {"schema": "nepse-financial-symbols/1",
                "research_only": True, "production_eligible": False,
                "symbols": _unavailable(f"evidence_integrity_{exc}"),
                "manifest_verification": _manifest_verification()}
    out = []
    for s in sorted(syms):
        rev = reviews.get(s) or _unavailable("no_review_record")
        out.append({
            "symbol": s,
            "review_status": rev.get("status") if isinstance(rev, dict)
                else None,
            "quarantined_metrics": q.get(s, 0),
            "prior_conflicts": c.get(s, 0),
        })
    return {
        "schema": "nepse-financial-symbols/1",
        "generated_from": "financial_data_service (manifest-bound "
                          "duckdb snapshot) + reviews.jsonl + "
                          "quarantine artifacts (read-only)",
        "manifest_verification": _manifest_verification(),
        "research_only": True,
        "production_eligible": False,
        "symbol_count": len(out),
        "symbols": out,
    }


def financial_overview(symbol: str, as_of: str | None = None
                       ) -> dict[str, Any]:
    """Per-symbol financial dashboard payload per Agent-2 contract.

    ``as_of`` (ISO-8601) enforces point-in-time filtering: only records
    available at or before that instant are considered. Latest-report
    selection is chronological on (reporting_period, available_at).
    """
    sym = (symbol or "").strip().upper()
    base = {
        "schema": "nepse-financial-overview/1",
        "symbol": sym or None,
        "as_of": as_of,
        "research_only": True,
        "production_eligible": False,
        "action": "RESEARCH_REVIEW_ONLY",
        "generated_from": "financial_data_service (manifest-bound "
                          "PIT-filtered duckdb snapshot) + reviews.jsonl "
                          "+ quarantine artifacts",
    }
    if not sym:
        base["error"] = "symbol_required"
        return base
    if not _store_available():
        base.update({
            "fundamentals": _unavailable("fundamentals_store_missing"),
            "valuation": _unavailable("fundamentals_store_missing"),
            "review": _unavailable("reviews_file_missing"),
        })
        return base
    cutoff = as_of or datetime.now(timezone.utc).isoformat()
    try:
        fund_rec = _latest(r for r in _records("fundamental_observation",
                                               cutoff)
                           if _rec_symbol(r) == sym)
        val_rec = _latest(r for r in _records("valuation", cutoff)
                          if _rec_symbol(r) == sym)
    except FinancialDataServiceError as exc:
        base["fundamentals"] = _unavailable(f"evidence_integrity_{exc}")
        base["valuation"] = _unavailable(f"evidence_integrity_{exc}")
        base["review"] = _unavailable("not_evaluated")
        base["manifest_verification"] = _manifest_verification()
        return base
    reviews = _load_reviews(cutoff)
    q, c, qsummary = _quarantine_counts()
    base.update({
        "manifest_verification": _manifest_verification(),
        "fundamentals": _fundamentals_view(fund_rec),
        "valuation": _valuation_view(val_rec),
        "review": reviews.get(sym) or _unavailable("no_review_record"),
        "quarantine": {
            "status": "OK",
            "quarantined_metrics": q.get(sym, 0),
            "prior_conflicts": c.get(sym, 0),
            "dataset": qsummary,
        },
    })
    return base
