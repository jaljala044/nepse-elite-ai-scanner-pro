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
            verdicts[v.get("capture_id")] = v

    kept = dropped = records_touched = 0
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w") as fh:
        for line in Path(args.extractions).read_text().splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            cid = rec.get("capture_id")
            v = verdicts.get(cid)
            rec["verification_coverage"] = (
                "text_pdf_verified" if v is not None else
                "not_text_verified")
            if v is None or rec.get("status") != "extracted":
                fh.write(json.dumps(rec) + "\n")
                continue
            checks = v.get("metric_checks") or {}
            cm = dict(rec.get("canonical_metrics") or {})
            quarantined = dict(rec.get("verification_quarantined_metrics")
                               or {})
            touched = False
            for name in list(cm):
                chk = checks.get(name) or {}
                if chk.get("literal_present"):
                    kept += 1
                    continue
                quarantined[name] = {
                    "reported": cm.pop(name),
                    "reason": (chk.get("error")
                               or "source_value_not_verified"),
                    "literal_pages": chk.get("literal_pages"),
                    "near_label_pages": chk.get("near_label_pages"),
                    "claimed_pages": chk.get("claimed_pages"),
                    "page_evidence": chk.get("page_evidence"),
                }
                dropped += 1
                touched = True
            if touched:
                rec["canonical_metrics"] = cm
                prov = dict(rec.get("metric_provenance") or {})
                for name in quarantined:
                    if name in prov:
                        prov[name] = dict(prov[name])
                        prov[name]["verification_status"] = "quarantined"
                rec["metric_provenance"] = prov
                records_touched += 1
                rec["verification_quarantined_metrics"] = quarantined
            fh.write(json.dumps(rec) + "\n")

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
