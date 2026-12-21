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
import re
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


class FinancialDashboardIntegrityError(Exception):
    pass


def _read_verified_auxiliary(path: Path, relative_path: str) -> bytes:
    """Return the exact auxiliary bytes only when the root manifest pins them."""
    try:
        manifest_bytes = MANIFEST_JSON.read_bytes()
        manifest = json.loads(manifest_bytes.decode("utf-8"))
        expected = (manifest.get("artifact_sha256") or {}).get(relative_path)
        if not isinstance(expected, str) or len(expected) != 64:
            raise FinancialDashboardIntegrityError(
                f"manifest_digest_missing:{relative_path}")
        raw = path.read_bytes()
    except FinancialDashboardIntegrityError:
        raise
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, AttributeError) as exc:
        raise FinancialDashboardIntegrityError(
            f"auxiliary_unavailable:{relative_path}:{type(exc).__name__}") from None
    if hashlib.sha256(raw).hexdigest() != expected.lower():
        raise FinancialDashboardIntegrityError(
            f"auxiliary_digest_mismatch:{relative_path}")
    return raw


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
            yield rec


def _rec_symbol(rec: dict) -> str:
    p = rec.get("payload") or {}
    return str(p.get("symbol") or rec.get("symbol") or "").upper()


def _period_order(value: Any) -> tuple[int, int, int]:
    """Parse fiscal year before quarter; never lexically rank Q4 over Q1."""
    text = str(value or "").upper().strip()
    match = re.search(r"Q([1-4])\\s*(20\\d{2})\\s*/\\s*(\\d{2,4})", text)
    if match:
        return (1, int(match.group(2)), int(match.group(1)))
    match = re.search(r"(20\\d{2})\\s*/\\s*(\\d{2,4})\\s*Q([1-4])", text)
    if match:
        return (1, int(match.group(1)), int(match.group(3)))
    match = re.search(r"(20\\d{2})\\s*[-/]\\s*Q([1-4])", text)
    if match:
        return (1, int(match.group(1)), int(match.group(2)))
    match = re.search(r"(20\\d{2})\\s*/\\s*(\\d{2,4})", text)
    if match:
        return (1, int(match.group(1)), 0)
    return (0, 0, 0)


def _latest(records) -> dict | None:
    best = None
    for record in records:
        period = _period_order(record.get("reporting_period"))
        available = str(record.get("available_at") or "")
        key = (period, available)
        if best is None or key > best[0]:
            best = (key, record)
    return best[1] if best else None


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
            "acquired_at": rec.get("available_at")
                or p.get("available_at"),
            "decision_at": ts.get("decision_at"),
        },
        "authentication": p.get("authentication") or {},
        "trust_tier": p.get("trust_tier"),
        "valuation_status": p.get("status"),
        "fetch_id": rec.get("fetch_id"),
        "finality_status": rec.get("finality_status"),
        "parser_version": rec.get("parser_version"),
    }


def _load_reviews(as_of: str | None = None) -> dict[str, dict]:
    raw = _read_verified_auxiliary(REVIEWS_JSON, "reviews.jsonl")
    doc = json.loads(raw.decode("utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("results"), list):
        raise FinancialDashboardIntegrityError("reviews_schema_invalid")
    if as_of:
        try:
            cutoff = datetime.fromisoformat(str(as_of).replace("Z", "+00:00"))
            generated = datetime.fromisoformat(
                str(doc.get("generated_at") or "").replace("Z", "+00:00"))
        except (TypeError, ValueError):
            return {}
        if cutoff.tzinfo is None or cutoff.utcoffset() is None \\
                or generated.tzinfo is None or generated.utcoffset() is None:
            return {}
        if generated > cutoff:
            return {}
    out = {}
    for record in doc["results"]:
        if not isinstance(record, dict):
            continue
        sym = str(record.get("symbol") or "").upper()
        if sym:
            out[sym] = {
                "status": record.get("status"),
                "action": record.get("action"),
                "reasons": record.get("reasons") or [],
                "research_only": record.get("research_only"),
                "production_eligible": record.get("production_eligible"),
                "policy": record.get("policy"),
                "generated_at": doc.get("generated_at"),
            }
    return out


def _quarantine_counts() -> tuple[dict[str, int], dict[str, int], dict]:
    """Count distinct quarantined metric identifiers across both stages.

    A metric present in both extraction and verification quarantine maps is
    counted once; distinct rejected metrics are counted independently.
    """
    q: dict[str, int] = {}
    raw = _read_verified_auxiliary(
        ACTIONABLE_JSONL,
        "extracted/p158_financial_extractions_actionable.jsonl")
    for line in raw.decode("utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise FinancialDashboardIntegrityError(
                "actionable_jsonl_malformed") from exc
        if not isinstance(record, dict):
            raise FinancialDashboardIntegrityError("actionable_row_malformed")
        names = set()
        for field in ("quarantined_metrics", "verification_quarantined_metrics"):
            value = record.get(field)
            if isinstance(value, dict):
                names.update(str(key) for key in value)
            elif isinstance(value, list):
                names.update(str(item.get("metric") or item.get("field") or item)
                             if isinstance(item, dict) else str(item)
                             for item in value)
        if names:
            symbol = str(record.get("symbol") or "").upper()
            q[symbol] = q.get(symbol, 0) + len(names)
    c: dict[str, int] = {}
    raw_conflicts = _read_verified_auxiliary(
        PRIOR_CONFLICTS_JSONL,
        "extracted/prior_conflicts_quarantine.jsonl")
    for line in raw_conflicts.decode("utf-8").splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise FinancialDashboardIntegrityError(
                "prior_conflicts_jsonl_malformed") from exc
        if not isinstance(record, dict):
            raise FinancialDashboardIntegrityError("prior_conflict_row_malformed")
        symbol = str(record.get("symbol") or "").upper()
        c[symbol] = c.get(symbol, 0) + 1
    summary = {
        "quarantined_metric_symbols": len(q),
        "quarantined_metrics_total": sum(q.values()),
        "prior_conflict_symbols": len(c),
        "prior_conflicts_total": sum(c.values()),
        "counting_rule": "union_of_distinct_metric_keys_across_extraction_and_verification_quarantine_maps",
        "note": "quarantined/conflicted evidence is counted and labelled; never presented as verified",
    }
    return q, c, summary


def financial_symbols() -> dict[str, Any]:
    """List symbols with fundamentals/valuation records + review status."""
    if not _store_available():
        return {"schema": "nepse-financial-symbols/1",
                "research_only": True, "production_eligible": False,
                "symbols": _unavailable("fundamentals_store_missing")}
    try:
        reviews = _load_reviews()
        q, c, _ = _quarantine_counts()
    except FinancialDashboardIntegrityError as exc:
        return {"schema": "nepse-financial-symbols/1",
                "research_only": True, "production_eligible": False,
                "symbols": _unavailable(f"auxiliary_integrity_{exc}"),
                "manifest_verification": _manifest_verification()}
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
    try:
        fund_rec = _latest(r for r in _records("fundamental_observation",
                                               as_of)
                           if _rec_symbol(r) == sym)
        val_rec = _latest(r for r in _records("valuation", as_of)
                          if _rec_symbol(r) == sym)
    except FinancialDataServiceError as exc:
        base["fundamentals"] = _unavailable(f"evidence_integrity_{exc}")
        base["valuation"] = _unavailable(f"evidence_integrity_{exc}")
        base["review"] = _unavailable("not_evaluated")
        base["manifest_verification"] = _manifest_verification()
        return base
    auxiliary_error = None
    try:
        reviews = _load_reviews(as_of)
        q, c, qsummary = _quarantine_counts()
    except FinancialDashboardIntegrityError as exc:
        reviews, q, c, qsummary = {}, {}, {}, {}
        auxiliary_error = f"auxiliary_integrity_{exc}"
    base.update({
        "manifest_verification": _manifest_verification(),
        "fundamentals": _fundamentals_view(fund_rec),
        "valuation": _valuation_view(val_rec),
        "review": (_unavailable(auxiliary_error) if auxiliary_error
                   else reviews.get(sym) or _unavailable(
                       "review_not_available_as_of" if as_of and not reviews
                       else "no_review_record")),
        "quarantine": (_unavailable(auxiliary_error) if auxiliary_error else {
            "status": "OK",
            "quarantined_metrics": q.get(sym, 0),
            "prior_conflicts": c.get(sym, 0),
            "dataset": qsummary,
        }),
    })
    return base
