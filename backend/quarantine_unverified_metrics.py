#!/usr/bin/env python3
"""T02 — quarantine metrics that failed source verification.

Reads ``verify_p158_extractions.py`` output and the extraction JSONL,
and emits an *actionable* extraction file in which every metric whose
verification record lacks ``literal_present`` evidence is removed
from ``canonical_metrics`` and preserved verbatim under
``verification_quarantined_metrics`` (reported value, verification
pages, reason). The original extraction file is never modified —
immutable research evidence retains every extracted value.

Only records present in the verification output are filtered; OCR
records (not covered by the PDF text verifier) pass through with a
``verification_coverage`` marker so consumers can distinguish
verified-text from unverified-OCR provenance.
"""
from __future__ import annotations

import argparse
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--extractions", required=True)
    ap.add_argument("--verification", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--summary", required=True)
    args = ap.parse_args()

    verdicts = {}
    for line in Path(args.verification).read_text().splitlines():
        if line.strip():
            v = json.loads(line)
            key = (v.get("capture_id"), v.get("sha256"))
            verdicts.setdefault(key, []).append(v)

    kept = dropped = records_touched = 0
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as fh:
        for line in Path(args.extractions).read_text().splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            cid = rec.get("capture_id")
            source_sha = rec.get("sha256")
            matches = verdicts.get((cid, source_sha), [])
            is_ocr = bool(rec.get("ocr_engine")) or rec.get("source") == "p158-ocr"
            rec["verification_coverage"] = (
                "not_text_verified" if is_ocr else "verification_missing")
            if rec.get("status") != "extracted":
                fh.write(json.dumps(rec) + "\\n")
                continue

            cm = dict(rec.get("canonical_metrics") or {})
            quarantined = dict(rec.get("verification_quarantined_metrics") or {})
            if not matches:
                if not is_ocr:
                    for name, value in cm.items():
                        quarantined[name] = {
                            "reported": value,
                            "reason": "verification_artifact_missing_or_hash_mismatch",
                        }
                        dropped += 1
                    rec["canonical_metrics"] = {}
                    rec["verification_quarantined_metrics"] = quarantined
                    rec["verification_coverage"] = "verification_missing"
                    records_touched += 1
                fh.write(json.dumps(rec) + "\\n")
                continue

            verdict = matches[0] if len(matches) == 1 else None
            valid_verdict = (
                verdict is not None
                and verdict.get("hash_ok") is True
                and verdict.get("sha256") == source_sha)
            checks = (verdict.get("metric_checks") or {}) if valid_verdict else {}
            prov = dict(rec.get("metric_provenance") or {})
            touched = False
            kept_this_record = 0
            original_count = len(cm)
            for name in list(cm):
                chk = checks.get(name) or {}
                reported = chk.get("reported")
                try:
                    same_value = (
                        not isinstance(reported, bool)
                        and Decimal(str(reported)) == Decimal(str(cm[name])))
                except (InvalidOperation, TypeError, ValueError):
                    same_value = False
                verified = (
                    valid_verdict
                    and chk.get("literal_present") is True
                    and same_value
                    and chk.get("page_evidence") != "page_mismatch")
                if verified:
                    kept += 1
                    kept_this_record += 1
                    continue
                reason = (
                    "verification_artifact_hash_mismatch" if not valid_verdict
                    else "verified_value_mismatch" if not same_value
                    else "claimed_page_mismatch" if
                        chk.get("page_evidence") == "page_mismatch"
                    else chk.get("error") or "source_value_not_verified")
                quarantined[name] = {
                    "reported": cm.pop(name),
                    "reason": reason,
                    "literal_present": chk.get("literal_present"),
                    "literal_pages": chk.get("literal_pages"),
                    "near_label_pages": chk.get("near_label_pages"),
                    "claimed_pages": chk.get("claimed_pages"),
                    "page_evidence": chk.get("page_evidence"),
                }
                if name in prov:
                    prov[name] = dict(prov[name])
                    prov[name]["verification_status"] = "quarantined"
                    prov[name]["verification_reason"] = reason
                dropped += 1
                touched = True
            rec["canonical_metrics"] = cm
            rec["metric_provenance"] = prov
            rec["verification_coverage"] = (
                "text_pdf_verified" if original_count > 0
                and kept_this_record == original_count
                else "text_pdf_partial_or_quarantined")
            if touched or quarantined:
                rec["verification_quarantined_metrics"] = quarantined
                records_touched += 1
            fh.write(json.dumps(rec) + "\\n")
    summary = {"records": sum(1 for _ in out.open()),
               "metrics_kept_verified": kept,
               "metrics_quarantined": dropped,
               "records_touched": records_touched,
               "output": str(out)}
    Path(args.summary).write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
