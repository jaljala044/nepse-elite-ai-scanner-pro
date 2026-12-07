#!/usr/bin/env python3
"""Populate the evidence store with acquired financial observations.

Each preserved raw artifact (quarterly report HTML, dividend history,
announcement listing) is persisted as an immutable capture via
``persist_evidence_batch``; normalized rows carry record_type
``fundamental_observation`` or ``valuation``. The store assigns
``available_at`` from server receipt time and marks rows
``review_required``/``provisional`` — nothing is admitted or promoted.

Idempotent: re-running with the same fetch_id replays as a read-only
confirmation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from app.evidence_store import persist_evidence_batch
from app.raw_capture import build_capture_manifest
from app.valuation_producer import (
    reproduce_valuation_metrics, to_valuation_evidence_item,
    verify_selected_price, verify_valuation_binding)

EXPECTED_METHODOLOGY = "v31_valuation_producer_v2"

SOURCE_ID = "sharesansar-financial-disclosures"
SOURCE_URL = "https://www.sharesansar.com/company-quarterly-report"
PARSER_VERSION = "sharesansar-fundamentals-v1"

_QUARTER_WORDS = {"1st": "Q1", "2nd": "Q2", "3rd": "Q3", "4th": "Q4"}
_PERIOD_RE = __import__("re").compile(
    r"(\d+(?:st|nd|rd|th)) Quarter (\d{4})/(\d{4})")


def normalize_reporting_period(label: str | None) -> str | None:
    """'1st Quarter 2083/2084' -> 'Q1 2083/84' (consumer-contract form)."""
    if not label:
        return None
    m = _PERIOD_RE.search(str(label))
    if not m:
        return None
    q = _QUARTER_WORDS.get(m.group(1))
    if not q:
        return None
    start, end = m.group(2), m.group(3)
    return f"{q} {start}/{end[-2:]}"


def fundamentals_item(obs: dict, entry: dict, fetched_at: str) -> dict:
    """Shape an extracted observation into the fundamentals contract."""
    period = normalize_reporting_period(obs.get("reporting_period"))
    metrics = {k: v for k, v in
               (obs.get("canonical_metrics") or {}).items()
               if isinstance(v, (int, float)) and not isinstance(v, bool)}
    return {
        "status": "verified",
        "symbol": obs.get("symbol"),
        "source_ids": [SOURCE_ID,
                       f"sha256:{(obs.get('source_sha256') or {}).get('quarterly_report_sha256', '')}"],
        "coverage": "1.0",
        "reporting_period": period,
        "reporting_period_label": obs.get("reporting_period"),
        "available_at": fetched_at,
        "published_dates": obs.get("publication_dates"),
        "fiscal_years_in_announcements":
            obs.get("fiscal_years_in_announcements"),
        "metrics": metrics,
        "dividends": obs.get("dividends"),
        "unit": obs.get("unit"),
        "sector": obs.get("sector"),
        "company_name": entry.get("company_name"),
        "source_sha256": obs.get("source_sha256"),
        "source_payload_sha256":
            (obs.get("source_sha256") or {}).get(
                "quarterly_report_sha256"),
        "source_class": "third_party_republisher",
        "fetched_at": fetched_at,
    }


def _manifest_for(payload: bytes, *, symbol: str, kind: str,
                  fetched_at: str, url: str) -> dict:
    return build_capture_manifest(
        payload,
        source_id=SOURCE_ID,
        source_url=url,
        request_method="POST",
        request_metadata={"symbol": symbol, "endpoint_kind": kind,
                          "acquisition": "agent2-historical-fundamental"},
        requested_at=fetched_at,
        received_at=fetched_at,
        fetch_id=f"ssfund-{symbol.lower()}-{kind}-"
                 f"{hashlib.sha256(payload).hexdigest()[:12]}",
        parser_version=PARSER_VERSION,
        rights_status="unknown",
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--evidence-dir", required=True,
                    help="acquisition dir containing manifest.json + raw/")
    ap.add_argument("--observations", required=True,
                    help="fundamental_observations.jsonl")
    ap.add_argument("--valuations", default=None,
                    help="valuation_observations.jsonl (optional)")
    ap.add_argument("--ohlcv-dir", default=None,
                    help="directory of <SYM>_OHLCV.csv price evidence; "
                         "required to authenticate valuation records")
    ap.add_argument("--storage-root", required=True)
    ap.add_argument("--database", required=True)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    ev = Path(args.evidence_dir)
    manifest = json.loads((ev / "manifest.json").read_text())
    obs_by_symbol = {}
    for line in Path(args.observations).read_text().splitlines():
        if line.strip():
            rec = json.loads(line)
            obs_by_symbol[rec["symbol"]] = rec

    val_by_symbol = {}
    if args.valuations:
        for line in Path(args.valuations).read_text().splitlines():
            if line.strip():
                rec = json.loads(line)
                val_by_symbol[rec["symbol"]] = rec

    stored = 0
    errors = []
    for entry in manifest.get("artifacts", []):
        if args.limit and stored >= args.limit:
            break
        sym = entry.get("symbol")
        if not sym or sym in getattr(main, "_seen", set()):
            continue
        main._seen = getattr(main, "_seen", set()) | {sym}
        obs = obs_by_symbol.get(sym)
        if not obs:
            continue
        fetched_at = entry.get("fetched_at") or obs.get("fetched_at")
        if not fetched_at:
            errors.append({"symbol": sym, "error": "fetched_at_missing"})
            continue
        # CASE H: independently reproduce the observation from preserved
        # source bytes BEFORE ingestion — a tampered observation is
        # rejected/quarantined, never verified into the store.
        try:
            from extract_sharesansar_fundamentals import (
                authenticate_observation)
            auth = authenticate_observation(
                obs, ev / "raw" / sym, entry)
        except Exception as exc:  # noqa: BLE001
            auth = {"authenticated": False,
                    "mismatches": [f"auth_error:{exc}"]}
        if not auth.get("authenticated"):
            errors.append({"symbol": sym,
                           "error": "observation_authentication_failed",
                           "mismatches": auth.get("mismatches")})
            continue
        try:
            qpath = ev / "raw" / sym / "quarterly_report.html"
            payload = qpath.read_bytes()
            payload_sha = hashlib.sha256(payload).hexdigest()
            cap = _manifest_for(payload, symbol=sym, kind="quarterly_report",
                                fetched_at=fetched_at, url=SOURCE_URL)
            f_item = fundamentals_item(obs, entry, fetched_at)
            rows = [{
                "source_row_number": 1,
                "record_type": "fundamental_observation",
                "symbol": sym,
                "sector": entry.get("sector"),
                "reporting_period": f_item.get("reporting_period"),
                "payload": f_item,
                "session_date": None,
            }]
            vrec = val_by_symbol.get(sym)
            if vrec and vrec.get("status") == "computed":
                # Reject incompatible producer versions before any
                # authentication work (source-version binding).
                methodology = (vrec.get("inputs") or {}).get(
                    "methodology")
                if methodology != EXPECTED_METHODOLOGY:
                    errors.append({
                        "symbol": sym,
                        "error": "incompatible_source_version",
                        "methodology": methodology})
                else:
                    # Authenticate the valuation package: evidence-file
                    # hashes, independent price reproduction from OHLCV
                    # bytes, and independent metric recomputation.
                    ohlcv_path = None
                    if args.ohlcv_dir:
                        cand = Path(args.ohlcv_dir) / f"{sym}_OHLCV.csv"
                        ohlcv_path = cand if cand.exists() else None
                    binding = verify_valuation_binding(
                        vrec,
                        fundamentals_path=qpath,
                        ohlcv_path=ohlcv_path)
                    price_rep = (verify_selected_price(
                        vrec, ohlcv_path,
                        as_of=vrec.get("as_of"))
                        if ohlcv_path else
                        {"price_reproduced": False,
                         "mismatches": ["ohlcv_file_missing"]})
                    metric_rep = reproduce_valuation_metrics(vrec)
                    v_authenticated = bool(
                        binding.get("authenticated")
                        and price_rep.get("price_reproduced")
                        and metric_rep.get("metrics_reproduced"))
                    v_item = to_valuation_evidence_item(
                        vrec, source_payload_sha256=payload_sha,
                        available_at=fetched_at,
                        authenticated=v_authenticated)
                    v_item["authentication"] = {
                        "binding": binding,
                        "price_reproduction": price_rep,
                        "metric_reproduction": metric_rep,
                    }
                    rows.append({
                        "source_row_number": 2,
                        "record_type": "valuation",
                        "symbol": sym,
                        "sector": entry.get("sector"),
                        "reporting_period": v_item.get("reporting_period"),
                        "payload": v_item,
                        "session_date": None,
                    })
            result = persist_evidence_batch(
                payload, cap, rows,
                storage_root=args.storage_root,
                database_path=args.database)
            stored += 1
            if stored % 50 == 0:
                print(f"[{stored}] {sym} -> {result['fetch_id'][:24]}",
                      flush=True)
        except Exception as exc:  # noqa: BLE001
            errors.append({"symbol": sym,
                           "error": f"{type(exc).__name__}: {exc}"})
            print(f"ERR {sym}: {exc}", flush=True)

    summary = {"fundamental_records_stored": stored,
               "errors": errors[:50], "error_count": len(errors),
               "database": args.database,
               "status": "stored_review_required",
               "admitted_records": 0}
    out = Path(args.evidence_dir) / "evidence_store_summary.json"
    out.write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
