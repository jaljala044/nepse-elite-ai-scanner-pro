"""Read-only financial dashboard provider (Agent 9 P03).

Implements the Agent-2 committed contract
``docs/AGENT2_FINANCIAL_DASHBOARD_CONTRACT_2026-12-04.md`` against the
committed evidence artifacts under
``backend/evidence/sharesansar_fundamentals_2026-12-02/``:

- ``fundamentals_store.duckdb`` → ``normalized_evidence_records``
  (``fundamental_observation`` / ``valuation``), opened READ-ONLY.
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

import json
from pathlib import Path
from typing import Any

EVIDENCE_DIR = (Path(__file__).resolve().parent.parent
                / "evidence" / "sharesansar_fundamentals_2026-12-02")
STORE_DB = EVIDENCE_DIR / "fundamentals_store.duckdb"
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


def _records(con, record_type: str):
    """Yield parsed record_json dicts for a record_type. The store has no
    symbol column — symbol lives inside record_json, so filtering is
    done by the caller."""
    sql = ("SELECT record_json FROM normalized_evidence_records "
           "WHERE record_type=?")
    for (rj,) in con.execute(sql, [record_type]).fetchall():
        try:
            yield json.loads(rj)
        except json.JSONDecodeError:
            continue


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


def _load_reviews() -> dict[str, dict]:
    if not REVIEWS_JSON.is_file():
        return {}
    try:
        doc = json.loads(REVIEWS_JSON.read_text())
    except (OSError, json.JSONDecodeError):
        return {}
    out = {}
    for r in doc.get("results") or []:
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
    import duckdb
    reviews = _load_reviews()
    q, c, _ = _quarantine_counts()
    con = duckdb.connect(str(STORE_DB), read_only=True)
    try:
        syms = set()
        for rt in ("fundamental_observation", "valuation"):
            for rec in _records(con, rt):
                s = _rec_symbol(rec)
                if s:
                    syms.add(s)
    finally:
        con.close()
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
        "generated_from": "fundamentals_store.duckdb + reviews.jsonl "
                          "+ quarantine artifacts (read-only)",
        "research_only": True,
        "production_eligible": False,
        "symbol_count": len(out),
        "symbols": out,
    }


def financial_overview(symbol: str) -> dict[str, Any]:
    """Per-symbol financial dashboard payload per Agent-2 contract."""
    sym = (symbol or "").strip().upper()
    base = {
        "schema": "nepse-financial-overview/1",
        "symbol": sym or None,
        "research_only": True,
        "production_eligible": False,
        "action": "RESEARCH_REVIEW_ONLY",
        "generated_from": "fundamentals_store.duckdb (read-only) + "
                          "reviews.jsonl + quarantine artifacts",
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
    import duckdb
    con = duckdb.connect(str(STORE_DB), read_only=True)
    try:
        fund_rec = _latest(r for r in _records(con, "fundamental_observation")
                           if _rec_symbol(r) == sym)
        val_rec = _latest(r for r in _records(con, "valuation")
                          if _rec_symbol(r) == sym)
    finally:
        con.close()
    reviews = _load_reviews()
    q, c, qsummary = _quarantine_counts()
    base.update({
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
