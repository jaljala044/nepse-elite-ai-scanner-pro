#!/usr/bin/env python3
"""Validate lifecycle event semantics, provenance labels and current snapshot identity."""
from __future__ import annotations
import argparse, csv, hashlib, json, re
from collections import Counter
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

FIELDS = ("event_id","security_id","symbol","event_type","event_date","evidence_tier","source_url","source_label","review_status","notes")
EVENT_TYPES = {"merger_joint_operations_start","post_merger_shares_listed_and_trading_released","post_merger_shares_listed","original_listing_date","trading_suspension_start","trading_resumption","delisting","exchange_reported_trading_start_reference","first_executed_trade"}
EVIDENCE_TIERS = {"primary_nepse_notice","secondary_notice","secondary_nepse_listing_report","secondary_company_metadata","secondary_market_data_archive"}
REVIEW_STATUSES = {"primary_notice_verified","primary_exchange_reference_verified","corroborated_not_exchange_primary","secondary_metadata_only"}

def _read(path, fields):
    raw=Path(path).read_bytes()
    with Path(path).open(encoding="utf-8-sig",newline="") as stream:
        reader=csv.DictReader(stream)
        missing=set(fields)-set(reader.fieldnames or [])
        if missing: raise ValueError("event ledger missing columns: "+", ".join(sorted(missing)))
        rows=[{k:(v or "").strip() for k,v in row.items()} for row in reader]
    return rows,hashlib.sha256(raw).hexdigest()

def validate_security_lifecycle_event_ledger(ledger_path,crosswalk_path,expected_count=None):
    rows,ledger_sha=_read(ledger_path,FIELDS)
    crosswalk,crosswalk_sha=_read(crosswalk_path,("security_id","symbol","crosswalk_status"))
    active={r["symbol"]:r["security_id"] for r in crosswalk if r.get("crosswalk_status")=="snapshot_id_match_active_status_A"}
    errors=[]; seen=set()
    for line,row in enumerate(rows,2):
        symbol=row["symbol"].upper(); event_id=row["event_id"]
        if not event_id: errors.append(f"row_{line}:missing_event_id")
        elif event_id in seen: errors.append(f"row_{line}:duplicate_event_id:{event_id}")
        seen.add(event_id)
        if not symbol or not row["security_id"]: errors.append(f"row_{line}:missing_symbol_or_security_id")
        elif active.get(symbol)!=row["security_id"]: errors.append(f"{symbol}:security_id_does_not_match_current_crosswalk")
        if row["event_type"] not in EVENT_TYPES: errors.append(f"{symbol}:unsupported_event_type:{row['event_type']}")
        try: date.fromisoformat(row["event_date"])
        except ValueError: errors.append(f"{symbol}:invalid_event_date")
        if row["evidence_tier"] not in EVIDENCE_TIERS: errors.append(f"{symbol}:unsupported_evidence_tier:{row['evidence_tier']}")
        if row["review_status"] not in REVIEW_STATUSES: errors.append(f"{symbol}:unsupported_review_status:{row['review_status']}")
        parsed=urlparse(row["source_url"])
        if parsed.scheme not in {"http","https"} or not parsed.netloc: errors.append(f"{symbol}:invalid_source_url")
        if not row["source_label"] or not row["notes"]: errors.append(f"{symbol}:source_label_and_notes_required")
        if row["evidence_tier"]=="primary_nepse_notice" and parsed.hostname not in {"www.nepalstock.com","nepalstock.com.np","www.nepalstock.com.np"}:
            errors.append(f"{symbol}:primary_event_source_is_not_official_nepse")
        if row["evidence_tier"]!="primary_nepse_notice" and row["review_status"]=="primary_notice_verified":
            errors.append(f"{symbol}:secondary_source_cannot_claim_primary_notice_verified")
        if row["event_type"]=="exchange_reported_trading_start_reference":
            if row["evidence_tier"]!="primary_nepse_notice" or row["review_status"]!="primary_exchange_reference_verified":
                errors.append(f"{symbol}:exchange_reference_requires_primary_reference_evidence")
        if row["event_type"]=="first_executed_trade" and row["evidence_tier"]=="primary_nepse_notice":
            errors.append(f"{symbol}:primary_trading_start_reference_cannot_certify_first_execution")
        if row["evidence_tier"]=="secondary_market_data_archive":
            if row["event_type"]!="first_executed_trade": errors.append(f"{symbol}:secondary_market_archive_must_support_first_trade_event")
            if row["review_status"]!="corroborated_not_exchange_primary": errors.append(f"{symbol}:secondary_market_archive_requires_corroborated_status")
            if parsed.hostname not in {"chukul.com","www.chukul.com"}: errors.append(f"{symbol}:secondary_market_archive_url_must_be_chukul")
            if not re.search(r"SHA-256 [a-f0-9]{64}",row["notes"]): errors.append(f"{symbol}:secondary_market_archive_requires_raw_sha256")
            if f"symbols/{symbol}.json" not in row["notes"]: errors.append(f"{symbol}:secondary_market_archive_requires_symbol_raw_path")
        if row["evidence_tier"]=="primary_nepse_notice" and row["review_status"] not in {"primary_notice_verified","primary_exchange_reference_verified"}:
            errors.append(f"{symbol}:primary_notice_requires_primary_review_status")
    if expected_count is not None and len(rows)!=expected_count: errors.append(f"event_count:{len(rows)}:expected:{expected_count}")
    return {
        "status":"valid_event_ledger_with_uncaptured_raw_sources" if not errors else "invalid",
        "promotion_allowed":False,"event_count":len(rows),"unique_event_ids":len(seen),
        "event_type_counts":dict(sorted(Counter(r["event_type"] for r in rows).items())),
        "evidence_tier_counts":dict(sorted(Counter(r["evidence_tier"] for r in rows).items())),
        "ledger_sha256":ledger_sha,"crosswalk_sha256":crosswalk_sha,"errors":errors,
        "limitations":[
            "Validation checks schema, current-snapshot identity, dates, URLs and evidence labels only.",
            "An exchange tradingStartDate is a trading-start reference, not a contract-level first-execution attestation.",
            "Secondary archive first-positive-volume evidence remains subject to archive coverage and historical security-lineage review.",
            "Source URLs are not authenticated by this validator; raw hashes and archived bytes must be independently verified.",
            "This validator does not approve canonical promotion or scanner eligibility."
        ]
    }

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--ledger",required=True); parser.add_argument("--crosswalk",required=True)
    parser.add_argument("--expected-count",type=int); args=parser.parse_args()
    report=validate_security_lifecycle_event_ledger(args.ledger,args.crosswalk,args.expected_count)
    print(json.dumps(report,indent=2,sort_keys=True))
    return 0 if report["status"]!="invalid" else 1

if __name__=="__main__": raise SystemExit(main())
