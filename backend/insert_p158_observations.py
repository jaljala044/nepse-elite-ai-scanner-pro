#!/usr/bin/env python3
"""Insert authenticated P158 financial-statement observations into the
evidence store (T04).

Each content-confirmed financial PDF is persisted as an immutable
capture; the normalized ``fundamental_observation`` row carries only
metrics that survived conservative extraction (reported values,
provenance page refs, quarantined metrics listed separately). PDFs
whose text layer is garbled or absent produce no row — they remain
classified in the document ledger only.

Duplicate (symbol, reporting_period) observations are rejected:
re-running is idempotent via deterministic fetch_id, and conflicting
periods are reported, never overwritten.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from app.evidence_store import persist_evidence_batch
from app.raw_capture import build_capture_manifest
from app.valuation_producer import normalize_reporting_period

SOURCE_ID = "nepse-p158-official-filings"
PARSER_VERSION = "p158-pdf-extract-v1"
QWORDS = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}


def observation_item(rec: dict, prior: dict | None,
                     fetched_at: str) -> dict | None:
    """Shape an extracted P158 record into the fundamentals contract."""
    if rec.get("status") != "extracted":
        return None
    cm = dict(rec.get("canonical_metrics") or {})
    if prior is None:
        return None
    prov = rec.get("metric_provenance") or {}
    metrics = {k: v for k, v in cm.items()
               if isinstance(v, (int, float)) and not isinstance(v, bool)
               and not (prov.get(k) or {}).get("ambiguous")}
    if not metrics:
        return None
    period = normalize_reporting_period(prior.get("reporting_period"))
    return {
        "status": "verified",
        "symbol": rec.get("symbol"),
        "source_ids": [SOURCE_ID,
                       f"sha256:{rec.get('sha256')}"],
        "coverage": "partial_pdf_extraction",
        "reporting_period": period,
        "reporting_period_label": prior.get("reporting_period"),
        "available_at": fetched_at,
        "published_dates": prior.get("publication_dates"),
        "metrics": metrics,
        "unit": prior.get("unit"),
        "statement_basis": prior.get("statement_basis"),
        "figures_basis": prior.get("figures_basis"),
        "sector": None,
        "company_name": None,
        "source_sha256": {"p158_pdf_sha256": rec.get("sha256")},
        "source_payload_sha256": rec.get("sha256"),
        "source_class": "official_regulatory_filing",
        "fetched_at": fetched_at,
        "classification": rec.get("classification"),
        "isin": rec.get("isin"),
        "metric_provenance": rec.get("metric_provenance"),
        "quarantined_metrics": rec.get("quarantined_metrics"),
        "verification_quarantined_metrics":
            rec.get("verification_quarantined_metrics"),
        "verification_coverage": rec.get("verification_coverage"),
        "unit_hint": rec.get("unit_hint"),
        "unit_normalization_factor":
            prior.get("unit_normalization_factor"),
    }


def _manifest(payload: bytes, *, symbol: str, capture_id: str,
              url: str, retrieved: str) -> dict:
    return build_capture_manifest(
        payload, source_id=SOURCE_ID, source_url=url,
        request_method="GET",
        request_metadata={"symbol": symbol,
                          "capture_id": capture_id,
                          "acquisition": "agent4-p158-archive-reuse"},
        requested_at=retrieved, received_at=retrieved,
        fetch_id=f"p158-{symbol.lower()}-{capture_id}",
        parser_version=PARSER_VERSION,
        rights_status="unknown",
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--extractions", required=True)
    ap.add_argument("--priors", required=True)
    ap.add_argument("--storage-root", required=True)
    ap.add_argument("--database", required=True)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--capture-dates", default=None,
                    help="JSON map capture_id -> {retrieved_at, "
                         "effective_date} fallback when extraction "
                         "records lack retrieval timestamps")
    args = ap.parse_args()

    priors = {}
    for line in Path(args.priors).read_text().splitlines():
        if line.strip():
            p = json.loads(line)
            priors[p.get("capture_id")] = p

    cap_dates = {}
    if args.capture_dates:
        cap_dates = json.loads(Path(args.capture_dates).read_text())

    stored = skipped = errors = 0
    err_list = []
    seen_periods = set()
    for line in Path(args.extractions).read_text().splitlines():
        if not line.strip():
            continue
        if args.limit and stored >= args.limit:
            break
        rec = json.loads(line)
        prior = priors.get(rec.get("capture_id"))
        cd = cap_dates.get(rec.get("capture_id")) or {}
        fetched_at = (rec.get("retrieved_at")
                      or (prior or {}).get("fetched_at")
                      or cd.get("retrieved_at"))
        if not fetched_at:
            skipped += 1
            continue
        item = observation_item(rec, prior, fetched_at)
        if item is None:
            skipped += 1
            continue
        period_key = (rec.get("symbol"), item.get("reporting_period"))
        if period_key in seen_periods:
            err_list.append({"symbol": rec.get("symbol"),
                             "error": "duplicate_period_rejected",
                             "period": item.get("reporting_period")})
            errors += 1
            continue
        seen_periods.add(period_key)
        path = Path(rec["payload_path"])
        try:
            payload = path.read_bytes()
            if hashlib.sha256(payload).hexdigest() != rec.get("sha256"):
                err_list.append({"symbol": rec.get("symbol"),
                                 "error": "payload_hash_mismatch"})
                errors += 1
                continue
            cap = _manifest(payload, symbol=rec["symbol"],
                            capture_id=rec["capture_id"],
                            url=rec.get("request_url") or SOURCE_ID,
                            retrieved=fetched_at)
            rows = [{
                "source_row_number": 1,
                "record_type": "fundamental_observation",
                "symbol": rec["symbol"],
                "sector": None,
                "reporting_period": item["reporting_period"],
                "payload": item,
                "session_date": None,
            }]
            persist_evidence_batch(
                payload, cap, rows,
                storage_root=args.storage_root,
                database_path=args.database)
            stored += 1
            if stored % 20 == 0:
                print(f"[{stored}] {rec['symbol']}", flush=True)
        except Exception as exc:  # noqa: BLE001
            errors += 1
            err_list.append({"symbol": rec.get("symbol"),
                             "error": f"{type(exc).__name__}: {exc}"})

    summary = {"p158_observations_stored": stored,
               "skipped_no_metrics_or_period": skipped,
               "errors": err_list[:50], "error_count": errors,
               "database": args.database,
               "status": "stored_review_required",
               "admitted_records": 0}
    Path(args.database).parent.joinpath(
        "p158_store_summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
