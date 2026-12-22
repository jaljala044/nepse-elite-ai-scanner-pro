#!/usr/bin/env python3
"""Validate the immutable NEPSE OHLCV exception ledger; never repairs source data."""
from __future__ import annotations
import argparse, csv, json, re
from collections import Counter
from pathlib import Path

PROFILES = {
    "historical": {
        "expected": {"invalid_ohlc": 1331, "cross_source_ohlcv_conflict": 8},
        "total": 1339, "unresolved": 1331, "user_resolved": 5, "nepse_resolved": 2, "owner_resolved": 1,
        "user_keys": {("BGWT","2025-07-28"),("MEHL","2025-07-28"),("RAWA","2025-07-28"),("RHGCL","2025-07-28"),("ULHC","2025-07-28")},
        "nepse_keys": {("API","2026-11-19"),("RHGCL","2026-11-19")},
        "nepse_fields": {
            ("API","2026-11-19"): {"high","low","close","volume"},
            ("RHGCL","2026-11-19"): {"high","low","close","volume","trades"},
                },
    },
    "snapshot-2026-12-18": {
        "expected": {"invalid_ohlc": 1331, "cross_source_ohlcv_conflict": 1},
        "total": 1332, "unresolved": 1331, "user_resolved": 0, "nepse_resolved": 1, "owner_resolved": 0,
        "user_keys": set(),
        "nepse_keys": {("RHGCL","2026-11-19")},
        "nepse_fields": {("RHGCL","2026-11-19"): {"high","low","close","volume","trades"}},
    },
}
USER_FINAL_KEYS = {
    ("BGWT","2025-07-28"),("MEHL","2025-07-28"),("RAWA","2025-07-28"),
    ("RHGCL","2025-07-28"),("ULHC","2025-07-28"),
}
NEPSE_FIELD_KEYS = {("API","2026-11-19"),("RHGCL","2026-11-19")}
NEPSE_REQUIRED_FIELDS = {
    ("API","2026-11-19"): {"high","low","close","volume"},
    ("RHGCL","2026-11-19"): {"high","low","close","volume","trades"},
    ("HRL","2026-11-19"): {"high","low","close","volume","trades"},
}
HRL_CONFLICT_KEY = ("HRL","2026-11-19")
HRL_PROJECT_CONTEXT = {
    "historical_project_assertion": {"open": "483.00", "low": "483.90"},
    "current_archive_values": {"open": "483.00", "high": "488.00", "low": "480.00", "close": "483.90", "volume": "49184"},
    "primary_nepse_values": {"high": "488.00", "low": "480.00", "close": "483.90", "volume": "49184", "trades": "420"},
    "nepse_response_sha256": "5ceaa80c64abeffb80dc249764fac8a39313c9f820cbc1fd8054f67e92adff8d",
    "archive_sources": {
        "jaljala044/nepse-history-starter": {
            "commit_sha": "6b8042e6602efad678743fd585c9b1f960dd0d4a",
            "file_sha256": "2aaac3df4b8bf236d1d1864fc5af96e6548eac95dc20c23f97cec82d0c972db3",
            "csv_line": 935,
        },
        "jaljala044/nepse-smc-data": {
            "commit_sha": "ef9e217cd143f840ab22521b51293284d8e7a063",
            "file_sha256": "371f9c06df7fb81309db7d86b529818fc796621799f6f68d1c994eed68b82662",
            "csv_line": 654,
        },
    },
    "nepse_response_path": "data/evidence/raw/nepse/conflict-ohlcv/2026-11-25-main-preserved-82b898d82b96/responses/HRL.response-body.bin",
    "nepse_parsed_response_path": "data/evidence/raw/nepse/conflict-ohlcv/2026-11-25-main-preserved-82b898d82b96/responses/HRL.parsed-response.json",
    "nepse_omitted_fields": ["open"],
    "finding": "483.90 is the Close field, not the Low field",
    "owner_decision": {"option": "A", "action": "adopt raw Low 480.00; retain 483.90 as Close", "authority": "explicit project-owner authorization in ChatGPT conversation on 2026-12-20", "independent_review": "approved", "reviewer": "yagya18124-cyber", "pull_request": 778, "reviewed_commit_sha": "edfded303f6c7f5d7d5aed772a000aa50439b344", "historical_project_assertion_preserved": True},
    "disposition": "resolved_with_owner_authorized_field_mapping",
    "canonical_promotion_allowed": False,
    "raw_source_rows_modified": False,
}
SHA256 = re.compile(r"^[0-9a-f]{64}$")
COMMON = {"exception_id","exception_type","symbol","trade_date","source_repository","disposition","reviewer_rationale","evidence_pointer"}

def validate(json_path: Path, csv_path: Path, profile: str = "historical") -> list[str]:
    if profile not in PROFILES:
        return [f"unknown validation profile: {profile}"]
    policy = PROFILES[profile]
    expected = policy["expected"]
    user_final_keys = policy["user_keys"]
    nepse_field_keys = policy["nepse_keys"]
    nepse_required_fields = policy["nepse_fields"]
    errors=[]
    data=json.loads(json_path.read_text(encoding="utf-8"))
    with csv_path.open(encoding="utf-8",newline="") as stream: rows=list(csv.DictReader(stream))
    records=data.get("exceptions",[])
    if not isinstance(records,list): return ["JSON exceptions must be a list"]
    if len(records)!=len(rows): errors.append(f"JSON/CSV row count differs: {len(records)} != {len(rows)}")
    counts=Counter(r.get("exception_type") for r in records)
    if counts!=Counter(expected): errors.append(f"exception type counts differ for {profile}: {dict(counts)}")
    summary=data.get("counts",{})
    for key,value in (("total_exception_records",policy["total"]),("invalid_ohlc_rows",expected["invalid_ohlc"]),("cross_source_conflict_keys",expected["cross_source_ohlcv_conflict"])):
        if summary.get(key)!=value: errors.append(f"summary {key} must equal {value}")
    ids=[r.get("exception_id") for r in records]
    if len(ids)!=len(set(ids)): errors.append("duplicate exception_id values")
    user_resolved=set(); nepse_resolved=set(); owner_resolved=set()
    for i,r in enumerate(records,1):
        missing=sorted(k for k in COMMON if r.get(k) in (None,""))
        if missing: errors.append(f"record {i} missing common fields: {missing}")
        key=(r.get("symbol"),r.get("trade_date")); disposition=r.get("disposition")
        resolution=r.get("resolution_evidence") or {}
        if disposition=="resolved_with_user_authoritative_evidence":
            if r.get("exception_type")!="cross_source_ohlcv_conflict" or key not in user_final_keys:
                errors.append(f"record {i} uses user-authoritative disposition outside the five approved July keys")
            if resolution.get("authority")!="explicit_user_designation_as_final_and_authoritative":
                errors.append(f"record {i} lacks explicit user-authority resolution evidence")
            if not isinstance(resolution.get("authoritative_values"),dict) or not resolution["authoritative_values"]:
                errors.append(f"record {i} lacks authoritative numeric values")
            if resolution.get("canonical_promotion_allowed") is not False: errors.append(f"record {i} incorrectly permits canonical promotion")
            if resolution.get("raw_source_rows_modified") is not False: errors.append(f"record {i} does not affirm source immutability")
            user_resolved.add(key)
        elif disposition=="resolved_with_nepse_field_evidence":
            if r.get("exception_type")!="cross_source_ohlcv_conflict" or key not in nepse_field_keys:
                errors.append(f"record {i} uses field-scoped NEPSE disposition outside approved keys")
            if resolution.get("authority")!="captured_nepse_source_field_scoped":
                errors.append(f"record {i} lacks field-scoped NEPSE authority")
            fields=resolution.get("supported_fields")
            if not isinstance(fields,dict) or set(fields)!=nepse_required_fields.get(key,set()):
                errors.append(f"record {i} has incorrect supported NEPSE fields for {key}")
            if "open" not in resolution.get("omitted_fields",[]):
                errors.append(f"record {i} must explicitly record that NEPSE response omits open")
            if resolution.get("canonical_promotion_allowed") is not False: errors.append(f"record {i} incorrectly permits canonical promotion")
            if resolution.get("raw_source_rows_modified") is not False: errors.append(f"record {i} does not affirm source immutability")
            nepse_resolved.add(key)
        elif disposition=="resolved_with_owner_authorized_field_mapping":
            if r.get("exception_type")!="cross_source_ohlcv_conflict" or key!=HRL_CONFLICT_KEY:
                errors.append(f"record {i} uses owner-authorized field mapping outside HRL 2026-11-19")
            if resolution.get("authority")!="explicit_project_owner_option_a" or resolution.get("owner_decision")!="A":
                errors.append(f"record {i} lacks explicit HRL Option A owner authorization")
            if resolution.get("selected_fields")!={"low":"480.00","close":"483.90"}:
                errors.append(f"record {i} has incorrect HRL Option A field mapping")
            if resolution.get("source_response_sha256")!="5ceaa80c64abeffb80dc249764fac8a39313c9f820cbc1fd8054f67e92adff8d":
                errors.append(f"record {i} lacks pinned HRL NEPSE response hash")
            if resolution.get("independent_review")!="approved":
                errors.append(f"record {i} must retain the submitted independent approval")
            if resolution.get("reviewer")!="yagya18124-cyber" or resolution.get("pull_request")!=778 or resolution.get("reviewed_commit_sha")!="edfded303f6c7f5d7d5aed772a000aa50439b344":
                errors.append(f"record {i} lacks exact-head HRL independent approval provenance")
            if resolution.get("canonical_promotion_allowed") is not False:
                errors.append(f"record {i} incorrectly permits canonical promotion")
            if resolution.get("raw_source_rows_modified") is not False:
                errors.append(f"record {i} does not affirm source immutability")
            owner_resolved.add(key)
        elif disposition!="quarantined_unresolved":
            errors.append(f"record {i} has unsupported disposition {disposition!r}")
        if r.get("exception_type")=="invalid_ohlc":
            for field in ("source_commit_sha","source_path","source_file_sha256","source_csv_line","raw_source_row","validation_rule_violated"):
                if r.get(field) in (None,""): errors.append(f"record {i} missing {field}")
            if not SHA256.fullmatch(str(r.get("source_file_sha256",""))): errors.append(f"record {i} has invalid source file SHA-256")
            if disposition!="quarantined_unresolved": errors.append(f"invalid OHLC record {i} cannot be resolved by source disagreement")
        elif r.get("exception_type")=="cross_source_ohlcv_conflict":
            evidence=r.get("source_evidence") or {}
            if len(evidence)!=2: errors.append(f"conflict record {i} must retain both source evidence entries")
            for repository,item in evidence.items():
                for field in ("commit_sha","path","file_sha256","source_csv_line","row"):
                    if item.get(field) in (None,""): errors.append(f"conflict record {i} evidence {repository} missing {field}")
                if not SHA256.fullmatch(str(item.get("file_sha256",""))): errors.append(f"conflict record {i} evidence {repository} has invalid SHA-256")
                if not isinstance(item.get("source_csv_line"),int) or item["source_csv_line"]<2:
                    errors.append(f"conflict record {i} evidence {repository} has invalid source CSV line")
            if key==HRL_CONFLICT_KEY:
                if disposition!="resolved_with_owner_authorized_field_mapping":
                    errors.append(f"record {i} HRL must use the explicitly authorized Option A field-mapping disposition")
                if r.get("project_owner_context")!=HRL_PROJECT_CONTEXT:
                    errors.append(f"record {i} HRL source evidence and owner Option A decision must be preserved")
                if resolution.get("selected_fields")!={"low":"480.00","close":"483.90"}:
                    errors.append(f"record {i} HRL Option A field mapping must be preserved")
            elif r.get("project_owner_context") is not None:
                errors.append(f"record {i} has project-owner context outside the approved HRL key")
    expected_owner_keys={HRL_CONFLICT_KEY} if profile=="historical" else set()
    if owner_resolved!=expected_owner_keys: errors.append(f"owner-authorized HRL keys differ: {sorted(owner_resolved)}")
    if user_resolved!=user_final_keys: errors.append(f"user-authoritative conflict keys differ: {sorted(user_resolved)}")
    if nepse_resolved!=nepse_field_keys: errors.append(f"field-scoped NEPSE conflict keys differ: {sorted(nepse_resolved)}")
    expected_unresolved=policy["unresolved"]
    if summary.get("unresolved")!=expected_unresolved: errors.append(f"summary unresolved count must equal {expected_unresolved}")
    if summary.get("resolved_with_user_authoritative_evidence")!=policy['user_resolved']: errors.append(f"summary user-authoritative resolution count must equal {policy['user_resolved']}")
    if summary.get("resolved_with_nepse_field_evidence")!=policy['nepse_resolved']: errors.append(f"summary field-scoped NEPSE resolution count must equal {policy['nepse_resolved']}")
    if summary.get("resolved_with_owner_authorized_field_mapping")!=policy["owner_resolved"]: errors.append(f"summary owner-authorized HRL resolution count must equal {policy['owner_resolved']}")
    actual_unresolved=sum(r.get("disposition")=="quarantined_unresolved" for r in records)
    actual_user=sum(r.get("disposition")=="resolved_with_user_authoritative_evidence" for r in records)
    actual_nepse=sum(r.get("disposition")=="resolved_with_nepse_field_evidence" for r in records)
    actual_owner=sum(r.get("disposition")=="resolved_with_owner_authorized_field_mapping" for r in records)
    if actual_unresolved!=expected_unresolved: errors.append(f"actual unresolved count must equal {expected_unresolved}, got {actual_unresolved}")
    if actual_user!=policy['user_resolved']: errors.append(f"actual user-authoritative resolution count must equal {policy['user_resolved']}, got {actual_user}")
    if actual_nepse!=policy['nepse_resolved']: errors.append(f"actual field-scoped NEPSE resolution count must equal {policy['nepse_resolved']}, got {actual_nepse}")
    if actual_owner!=policy["owner_resolved"]: errors.append(f"actual owner-authorized HRL resolution count must equal {policy['owner_resolved']}, got {actual_owner}")
    csv_ids=[r.get("exception_id") for r in rows]
    if len(csv_ids)!=len(set(csv_ids)): errors.append("duplicate CSV exception_id values")
    csv_by_id={r.get("exception_id"):r for r in rows}
    if set(csv_by_id)!=set(ids): errors.append("JSON and CSV exception_id sets differ")
    else:
        for record in records:
            exception_id=record["exception_id"]; csv_record=csv_by_id[exception_id]
            for field in set(record)|set(csv_record):
                value=record.get(field)
                expected="" if value is None else json.dumps(value,ensure_ascii=False,sort_keys=True) if isinstance(value,(dict,list)) else str(value)
                if csv_record.get(field,"")!=expected: errors.append(f"JSON/CSV field mismatch for {exception_id}.{field}")
    return errors

def main()->int:
    parser=argparse.ArgumentParser()
    parser.add_argument("--json",required=True,type=Path); parser.add_argument("--csv",required=True,type=Path)
    parser.add_argument("--profile",choices=sorted(PROFILES),default="historical")
    args=parser.parse_args(); errors=validate(args.json,args.csv,args.profile)
    policy = PROFILES[args.profile]
    if errors:
        print("FAIL")
        for error in errors: print(f"- {error}")
        return 1
    print(f"PASS: {args.profile} profile; {policy['total']} unique exceptions; {policy['unresolved']} unresolved.")
    return 0

if __name__=="__main__": raise SystemExit(main())
